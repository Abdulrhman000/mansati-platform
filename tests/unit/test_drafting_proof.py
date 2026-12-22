"""T-111: محرك درجة الإثبات ``claim.proof`` (CR-004 البند 3؛ DS-01.R004، DS-01.R005)."""

from __future__ import annotations

import json
import uuid

import pytest
from pydantic import ValidationError

from app.drafting.context import for_model
from app.drafting.ledger import REASON_AR
from app.drafting.output import messages
from app.drafting.proof import (
    DEGREES,
    ClaimProof,
    ProofInputs,
    drafting_hub,
    measured_improvement,
)
from app.shared.contracts import ContractError, validate
from tests.proposed_contracts import CLAIM_EXAMPLE, proposed_drafting  # noqa: F401

DOC, KPI = uuid.UUID(int=1), uuid.UUID(int=2)


def kpi(*values, direction="higher_is_better", baseline=True, target="80"):
    return {"evidence_item_id": KPI, "direction": direction, "has_baseline": baseline,
            "target": target,
            "values": [{"period": str(2023 + i), "value": v}
                       for i, v in enumerate(values)]}  # fmt: skip


def prove(*kpis, evidence=(DOC, KPI)):
    inputs = ProofInputs(claim_key="c", evidence_item_ids=list(evidence), kpis=list(kpis),
                         trend_periods=3)  # fmt: skip
    return ClaimProof().compute(inputs, None)


@pytest.mark.parametrize(
    ("kpis", "degree", "reason"),
    [
        ([], "exists", "no_measured_values"),
        ([kpi()], "exists", "no_measured_values"),
        ([kpi("70", "75")], "applied", "too_few_periods"),
        ([kpi("90", "85", "79")], "exists", "not_improving"),  # CJ-004 (Q-324)
        ([kpi("70", "72", "79")], "effective", "target_not_met"),
        ([kpi("70", "75", "85", baseline=False)], "effective", "no_baseline_or_target"),
        ([kpi("70", "75", "85", target=None)], "effective", "no_baseline_or_target"),
        ([kpi("70", "75", "85")], "results", "attribution_needs_human_method"),
        ([kpi("9", "7", "5", direction="lower_is_better", target="5")], "results",
         "attribution_needs_human_method"),
        # Q-297 البند 3: بلوغ المستهدف فاعلية بلا تحسن
        ([kpi("80", "80", "80")], "results", "attribution_needs_human_method"),
        ([kpi("90", "85", "80")], "results", "attribution_needs_human_method"),
        ([kpi("80")], "results", "attribution_needs_human_method"),
        ([kpi("80", "80", "80", baseline=False)], "effective", "no_baseline_or_target"),
        ([kpi("80", "80", "80", target="81")], "exists", "not_improving"),
        ([kpi("5", "5", "5", direction="lower_is_better", target="5")], "results",
         "attribution_needs_human_method"),
    ],
)  # fmt: skip
def test_the_ladder_stops_at_the_first_degree_not_proven(kpis, degree, reason):
    out = prove(*kpis).output
    assert out.degree == degree
    assert (out.steps[-1].met, out.steps[-1].reason) == (False, reason)
    assert [s.degree for s in out.steps] == list(DEGREES[: len(out.steps)])


UP, AT = ("70", "75", "85"), ("80", "80", "80")


@pytest.mark.parametrize(
    ("series", "reason", "improvement"),
    [((UP,), "improving", True), ((AT,), "target_reached", False),
     ((UP, AT), "some_improving", True)],
)  # fmt: skip
def test_the_effective_step_says_whether_it_improved_or_only_reached_its_target(
    series, reason, improvement
):
    ids = [uuid.UUID(int=10 + i) for i in range(len(series))]
    kpis = [{**kpi(*v), "evidence_item_id": i} for i, v in zip(ids, series, strict=True)]
    output = prove(*kpis, evidence=ids).output
    step = output.steps[2]
    assert (step.degree, step.reason) == ("effective", reason) and step.reason in REASON_AR
    assert step.evidence_item_ids == (ids if step.met else [])
    assert measured_improvement(output.model_dump(mode="json")) is improvement


def test_a_failing_kpi_proves_no_application_but_does_not_cancel_another_one():
    """CJ-004: لا يتحسن ولم يبلغ مستهدفه؛ ومؤشر ثانٍ بفترة واحدة ما زال يثبت التطبيق."""
    flat, short = ({**kpi(*v), "evidence_item_id": i} for v, i in
                   ((("70", "70", "68"), DOC), (("70",), KPI)))  # fmt: skip
    alone = prove(flat).output
    assert (alone.degree, alone.steps[-1].degree) == ("exists", "applied")
    assert not measured_improvement(alone.model_dump(mode="json"))
    both = prove(flat, short).output
    assert both.degree == "applied" and both.steps[1].evidence_item_ids == [KPI]
    assert both.steps[-1].reason == "not_improving"


def test_a_record_of_the_first_version_is_read_as_improvement():
    """1.0.0: ``effective`` المتحققة كانت تحسناً دائماً، وما دونها لا تحسن."""
    first = [{"degree": "exists", "met": True, "reason": "approved_evidence"},
             {"degree": "applied", "met": True, "reason": "measured_values"}]  # fmt: skip
    assert not measured_improvement({"steps": first})
    for met, reason in ((True, "improving"), (False, "not_improving")):
        step = {"degree": "effective", "met": met, "reason": reason}
        assert measured_improvement({"steps": [*first, step]}) is met


def test_the_model_is_told_which_evidence_improved():
    def item(*values):
        return {"title_ar": "ع", "description_ar": None, "departments": [],
                "kpi": {"name_ar": "م", **{k: v for k, v in kpi(*values).items()
                                           if k != "evidence_item_id"}}}  # fmt: skip

    context = {"node": {}, "gaps": [], "departments": []}
    sent = for_model(context, {DOC: item(*UP), KPI: item(*AT)}, 3)["approved_evidence"]
    assert [(e["max_degree"], e["measured_improvement"]) for e in sent] == [
        ("results", True), ("results", False)]  # fmt: skip
    assert "target" not in sent[1]["kpi"]
    assert "measured_improvement" in messages({}, {})[0]["content"]


def test_no_approved_evidence_gives_no_degree():
    result = prove(evidence=())
    assert result.output.degree is None and result.rationale_keys == ()


def test_attributed_impact_is_never_automatic():
    assert "attributed_impact" not in {
        prove(kpi(*v)).output.degree for v in (("1", "50", "99"), ("70", "80", "90"))
    }


def test_a_kpi_outside_the_claims_evidence_is_refused():
    with pytest.raises(ValidationError):
        prove(kpi("1"), evidence=(DOC,))


def test_the_hub_knows_the_engine_and_cites_its_evidence():
    assert "claim.proof" in {e["engine_id"] for e in drafting_hub().catalog()}
    assert prove(kpi("70", "75")).rationale_keys == (f"evidence:{DOC}", f"evidence:{KPI}")


def test_the_proposed_claim_contract(proposed_drafting):  # noqa: F811
    example = json.loads(CLAIM_EXAMPLE.read_text(encoding="utf-8"))
    validate("claim", example)
    for change in ({"proof_degree": "proven"}, {"extra": 1}, {"limits_ar": ""}):
        with pytest.raises(ContractError):
            validate("claim", {**example, **change})

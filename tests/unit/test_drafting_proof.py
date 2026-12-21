"""T-111: محرك درجة الإثبات ``claim.proof`` (CR-004 البند 3؛ DS-01.R004، DS-01.R005)."""

from __future__ import annotations

import json
import uuid

import pytest
from pydantic import ValidationError

from app.drafting.proof import DEGREES, ClaimProof, ProofInputs, drafting_hub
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
        ([kpi("90", "85", "80")], "applied", "not_improving"),
        ([kpi("70", "72", "79")], "effective", "target_not_met"),
        ([kpi("70", "75", "85", baseline=False)], "effective", "no_baseline_or_target"),
        ([kpi("70", "75", "85", target=None)], "effective", "no_baseline_or_target"),
        ([kpi("70", "75", "85")], "results", "attribution_needs_human_method"),
        ([kpi("9", "7", "5", direction="lower_is_better", target="5")], "results",
         "attribution_needs_human_method"),
    ],
)  # fmt: skip
def test_the_ladder_stops_at_the_first_degree_not_proven(kpis, degree, reason):
    out = prove(*kpis).output
    assert out.degree == degree
    assert (out.steps[-1].met, out.steps[-1].reason) == (False, reason)
    assert [s.degree for s in out.steps] == list(DEGREES[: len(out.steps)])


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

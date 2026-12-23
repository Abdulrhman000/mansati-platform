"""T-208 (C24): محرك ``maturity.score`` وسياسته وقرار ``promotion`` (DS-09.R005، DS-09.R013)."""

from __future__ import annotations

import copy
import json
import re
import uuid

import pytest

from app.engines.api import InvalidEngineInput, v1_hub
from app.engines.maturity import MaturityScore, ScoreInputs
from app.maturity.base import MaturityInvalid
from app.maturity.policy import PLATFORM, _parsed
from app.maturity.view import REFUSALS
from app.policy.api import Subject, promotion_check
from app.policy.promotion import REASONS
from app.shared.config import DEFAULTS_PATH
from app.shared.contracts import validate
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    maturity_block,
    maturity_contracts,
    spec_contracts,
    zb_contracts,
)

RAW = json.loads(PLATFORM.read_text(encoding="utf-8"))
ROOT = DEFAULTS_PATH.parents[1]
AGENT = str(uuid.UUID(int=1))


def policy(**weights):
    content = copy.deepcopy(RAW)
    for name, value in weights.items():
        content["weights"][name] |= {"value": value, "source_ar": "قرار الجهة: لا سجل يربطه بعد"}
    return content


def ids(start, count):
    return [str(uuid.UUID(int=start + i)) for i in range(count)]


def compute(accepted="", runs=(), level="L0", rules=None, **over):
    reviews = [
        {"proposal_id": i, "order": n + 1, "decision": "accepted" if a == "a" else "rejected"}
        for n, (i, a) in enumerate(zip(ids(1000, len(accepted)), accepted, strict=True))
    ]
    data = {"agent_id": AGENT, "current_level": level, "policy": rules or policy(),
            "runs": [{"id": i, "violations": v}
                     for i, v in zip(ids(5000, len(runs)), runs, strict=True)],
            "reviews": reviews, **over}  # fmt: skip
    out = MaturityScore().compute(ScoreInputs.model_validate(data), None)
    return out.output.model_dump(mode="json"), out.rationale_keys


MEASURED = policy(impact=0, efficiency=0)
CLEAN = [[]] * 40


def test_an_agent_without_records_is_not_measured_and_never_zero():
    out, keys = compute()
    assert {d: (v["value"], v["reason"]) for d, v in out["dimensions"].items()} == {
        "accuracy": (None, "too_few_reviews"), "compliance": (None, "too_few_runs"),
        "impact": (None, "not_linked"), "efficiency": (None, "not_linked"),
        "stability": (None, "too_few_reviews"),
    }  # fmt: skip
    assert (out["maturity_score"], out["eligible_level"], out["below_safety"]) == (
        None,
        None,
        False,
    )
    assert keys[0] == "missing:accuracy"


@pytest.mark.parametrize(("reviews", "runs", "missing"), [
    (19, 40, ["accuracy", "stability"]), (20, 40, ["stability"]), (39, 40, ["stability"]),
    (40, 19, ["compliance"]), (40, 20, []),
])  # fmt: skip
def test_too_little_data_gives_no_score(reviews, runs, missing):
    out, _ = compute("a" * reviews, [[]] * runs, rules=MEASURED)
    assert out["missing"] == missing and (out["maturity_score"] is None) == bool(missing)


def test_a_weighted_dimension_without_a_record_link_blocks_the_score():
    out, _ = compute("a" * 40, CLEAN)
    assert out["missing"] == ["impact", "efficiency"] and out["maturity_score"] is None


def test_the_score_by_hand():
    # القبول 36/40 = 90؛ النصف الأول 20/20 والثاني 16/20 ← استقرار 80؛ المخالفات 2/40 ← 95
    out, keys = compute(
        "a" * 36 + "r" * 4, [[]] * 38 + [["outside_agent_lens"]] * 2, rules=MEASURED
    )
    values = {d: v["value"] for d, v in out["dimensions"].items()}
    assert (values["accuracy"], values["stability"], values["compliance"]) == (
        "90.00", "80.00", "95.00")  # fmt: skip
    # (30×90 + 25×95 + 15×80) ÷ 70 = 89.642857
    assert (out["maturity_score"], out["eligible_level"]) == ("89.64", "L2")
    assert keys == ("eligible:L2",)
    assert out["dimensions"]["impact"] == {"value": None, "weight": "0.00", "reason": "not_linked"}


def test_a_drop_below_the_safety_of_the_current_level_is_flagged_not_applied():
    mixed = "ar" * 20
    assert compute(mixed, CLEAN, rules=MEASURED)[0]["maturity_score"] == "78.57"
    assert compute(mixed, CLEAN, "L2", MEASURED)[0]["below_safety"] is False
    out, keys = compute(mixed, CLEAN, "L3", MEASURED)
    assert out["below_safety"] is True and "below_safety" in keys


def test_order_of_inputs_does_not_change_the_result():
    data = {"agent_id": AGENT, "current_level": "L0", "policy": MEASURED,
            "runs": [{"id": i, "violations": []} for i in ids(5000, 30)],
            "reviews": [{"proposal_id": i, "order": n + 1, "decision": "accepted"}
                        for n, i in enumerate(ids(1000, 40))]}  # fmt: skip
    turned = {**data, "runs": data["runs"][::-1], "reviews": data["reviews"][::-1]}
    first, second = (ScoreInputs.model_validate(d).model_dump_json() for d in (data, turned))
    assert first == second
    assert v1_hub().engine("maturity.score").determinism == "exact"


# --- السياسة ---


def test_every_platform_number_is_marked_an_estimate():
    parsed = _parsed(RAW)
    settings = [
        *RAW["weights"].values(),
        *RAW["promote"].values(),
        *RAW["safety"].values(),
        *(RAW[k] for k in ("min_reviews", "min_runs", "window_days", "valid_days")),
    ]
    assert len(settings) == 18 and parsed["weights"]["accuracy"]["basis"] == "estimated"
    assert all(s["basis"] == "estimated" and s["source_ar"].startswith("[تقدير] ")
               for s in settings)  # fmt: skip


def changed(path, value):
    content = copy.deepcopy(RAW)
    node = content
    for key in path[:-1]:
        node = node[key]
    if value is None:
        node.pop(path[-1])
    else:
        node[path[-1]] = value
    return content


@pytest.mark.parametrize(("path", "value", "says"), [
    (("weights", "accuracy", "value"), 0, "لا يُستبعدان"),
    (("weights", "compliance", "value"), 0, "لا يُستبعدان"),
    (("weights", "impact"), None, "الأبعاد الخمسة"),
    (("promote", "L2", "value"), 70, "متصاعدة"),
    (("promote", "L4"), None, "لكل مستوى"),
    (("safety", "L1", "value"), 71, "عتبة الأمان"),
    (("weights", "impact", "source_ar"), "", "غير مقبولة"),
    (("window_days", "value"), 0, "غير مقبولة"),
    (("extra",), 1, "غير مقبولة"),
])  # fmt: skip
def test_an_incoherent_policy_is_refused(path, value, says):
    with pytest.raises(MaturityInvalid, match=says):
        _parsed(changed(path, value))
    with pytest.raises(InvalidEngineInput):
        v1_hub()._compute(MaturityScore(), {
            "agent_id": AGENT, "current_level": "L0", "policy": changed(path, value), "runs": [],
            "reviews": []}, None)  # fmt: skip


# --- قرار الترقية: مرآة Rego ---

FACTS = {
    "stage": "apply", "from": "L2", "to": "L3", "score": 95.0, "threshold": 90.0, "latest": True,
    "fresh": True, "dry_run": True, "open_notice": False, "delegation": True, "requester": "r",
    "approvals": {"supervisor": "s", "management": "m"},
}  # fmt: skip


@pytest.mark.parametrize(("change", "code"), [
    ({}, None), ({"score": None}, "score_not_measured"),
    ({"score": 89.99}, "score_below_threshold"),
    ({"approvals": {}}, "approval_missing"), ({"delegation": False}, "delegation_missing"),
    ({"requester": "m"}, "approvers_not_separate"), ({"fresh": False}, "score_not_current"),
    ({"dry_run": False}, "dry_run_missing"), ({"open_notice": True}, "notice_open"),
    ({"to": "L4"}, "not_one_step"),
])  # fmt: skip
def test_each_missing_condition_has_its_reason(change, code):
    subject = Subject(uuid.uuid4(), uuid.uuid4())
    assert promotion_check(subject, AGENT, {**FACTS, **change}) == code


def test_every_reason_of_the_policy_is_known_and_explained():
    rego = (ROOT / "app/policy/rego/mansati/promotion.rego").read_text(encoding="utf-8")
    codes = set(re.findall(r'"reason": "([a-z_0-9]+)"', rego)) - {"allowed"}
    assert codes == set(REASONS) == set(REFUSALS) | {"promotion_malformed"}


def test_the_proposed_card_sample_is_valid(maturity_contracts):  # noqa: F811
    validate("maturity-scorecard", maturity_block("scorecard-sample"))


# --- لا كتابة لـ Manifest ولا تعليمات ولا قاعدة وقت التشغيل ---


def test_no_agent_context_writes_a_file_at_run_time():
    writes = re.compile(
        r"write_text|write_bytes|\.unlink\(|\.replace\(PLATFORM|open\([^)]*['\"][wax]"
    )
    for context in ("maturity", "agents", "advisor", "studio", "engines"):
        for path in (ROOT / "app" / context).rglob("*.py"):
            assert not writes.search(path.read_text(encoding="utf-8")), path

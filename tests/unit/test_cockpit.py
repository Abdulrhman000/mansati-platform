"""T-211: قواعد عرض غرفة القيادة بلا قاعدة بيانات (C30؛ DS-08.R006، DS-08.R007)."""

from __future__ import annotations

import uuid
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from app.cockpit.base import NOT_READY, CockpitConflict, Ports, figure, section
from app.cockpit.cards import readiness
from app.cockpit.service import CockpitService
from app.cockpit.whatif import readiness as trial
from app.engines.api import EngineError, EngineHub, v1_hub
from app.framework.api import PublishedFramework
from app.gap_engine.api import GapConflict
from app.policy.api import PermissionDenied, Role, Subject
from tests.evidence_helpers import ACTIVE, person

ORG = SimpleNamespace(id=uuid.uuid4())
SYSTEM = Subject.for_system(ORG.id, ACTIVE)
CHAIN = {"nodes": [{"id": n, "kind": "unit"} for n in ("unit:a", "unit:b")],
         "edges": [{"source": "unit:a", "target": "unit:b", "kind": "parent"}]}  # fmt: skip


@pytest.mark.parametrize("value", ["5", None])
def test_a_figure_needs_a_source_or_a_reason(value):
    with pytest.raises(ValueError, match="بلا مصدر"):
        figure("x", "رقم", value, "", "count", "")


def test_a_section_that_cannot_be_read_says_why():
    def refuse():
        raise GapConflict("wait", "تنتظر عقدها")

    assert section(dict, None) == {"available": False, "reason_ar": NOT_READY}
    assert section(refuse) == {"available": False, "reason_ar": "تنتظر عقدها"}


def view(ratio="0.5000", **changes):
    node = {"code": "1.1", "evidence_item_ids": ["e1"], "subcriteria": []}
    coverage = {"decision_record_id": "r1", "computed_at": "t", "criteria": [node],
                "coverage": ratio}  # fmt: skip
    return {"coverage_summary": {"covered_criteria": 1, "measured_criteria": 2},
            "coverage": coverage, "computed_at": "t", "partial": False, "stale": False,
            "stale_scope_ar": None, "suspension": None, **changes}  # fmt: skip


def shown(found, kind="award"):
    gaps = SimpleNamespace(latest=lambda *a: found)
    fw = PublishedFramework(uuid.uuid4(), "F", kind, "إطار", 1)
    return {f["key"]: f for f in readiness(gaps, None, None, fw)["figures"]}


def test_iso_has_counts_and_never_a_ratio():
    found = shown(view(), "iso_standard")
    assert found["coverage"]["value"] is None and "أيزو" in found["coverage"]["reason_ar"]
    assert found["covered"]["value"] == "1"
    assert shown(view())["coverage"]["value"] == "0.5000"


@pytest.mark.parametrize(
    ("changes", "why"),
    [({"stale": True}, "أعد الحساب"),
     ({"suspension": {"outdated": True}}, "أعد الحساب"),
     ({"coverage_summary": {"covered_criteria": 0, "measured_criteria": 0}}, "لا متطلب أدلة"),
     ({"partial": True, "coverage": {**view()["coverage"], "criteria": []},
       "coverage_summary": {"covered_criteria": 0, "measured_criteria": 0,
                            "message_ar": "لا بند في نطاقك"}}, "لا بند في نطاقك")],
)  # fmt: skip
def test_a_run_that_does_not_describe_today_shows_no_number(changes, why):
    found = shown(view(**changes))
    assert {f["value"] for f in found.values()} == {None}
    assert all(why in f["reason_ar"] for f in found.values())


def test_an_unweighted_framework_has_no_overall_ratio():
    assert "أوزان" in shown(view(ratio=None))["coverage"]["reason_ar"]


def test_a_simulation_is_the_engine_itself_without_a_record():
    hub = v1_hub()
    inputs = {"graph": CHAIN, "focus": "unit:a"}
    first, second = (hub.simulate(SYSTEM, "graph.dependency", inputs) for _ in range(2))
    assert first == second and first.engine_version == hub.engine("graph.dependency").version
    assert [r["node"] for r in first.output["downstream"]] == ["unit:b"]
    assert not hasattr(first, "id")  # لا سجل يُستشهد به
    with pytest.raises(PermissionDenied):
        hub.simulate(person(ORG, None), "graph.dependency", inputs)


def test_only_an_exact_engine_is_simulated(monkeypatch):
    hub = v1_hub()
    seeded = SimpleNamespace(determinism="seeded")
    monkeypatch.setattr(EngineHub, "engine", lambda self, name: seeded)
    with pytest.raises(EngineError, match="حتمي تام"):
        hub.simulate(SYSTEM, "x.y", {})


def test_without_a_gap_service_the_simulation_is_refused(monkeypatch):
    fw = PublishedFramework(uuid.uuid4(), "F", "award", "إطار", 1)
    service = CockpitService(Ports())
    monkeypatch.setattr(CockpitService, "_frameworks", staticmethod(lambda conn, who: [fw]))
    monkeypatch.setattr("app.cockpit.service.tenant_scope", lambda conn, org: nullcontext())
    with pytest.raises(CockpitConflict, match="غير مهيأة"):
        service.what_if_readiness(None, person(ORG, Role.CRITERION_OWNER), fw.id, [uuid.uuid4()])


@pytest.mark.parametrize("changes", [{"stale": True}, {"suspension": {"outdated": True}}])
def test_the_card_and_the_trial_refuse_the_same_outdated_run(changes):
    found = view(**changes)
    assert {f["value"] for f in shown(found).values()} == {None}
    gaps = SimpleNamespace(latest=lambda *a: found)
    fw = PublishedFramework(uuid.uuid4(), "F", "award", "إطار", 1)
    with pytest.raises(CockpitConflict) as refused:
        trial(gaps, None, None, fw, [uuid.uuid4()])
    assert refused.value.code == "gaps_outdated"

"""T-108: بناء لقطة الفجوات بلا قاعدة: الممارسات من الرسم التنظيمي، والأدلة من الفهرس، ومنهجية
المؤشر، وسجل المشتركين الواحد (C5؛ DS-03.R026، DS-10.R032؛ Q-206)."""

from __future__ import annotations

from types import SimpleNamespace as NS

import polars as pl
import pytest

from app import subscribers
from app.audit.events import EventRegistry
from app.framework.api import PUBLISHED_EVENT, FrameworkPublished
from app.gap_engine import sources
from app.gap_engine.api import RUN_COMPLETED_EVENT, GapRunCompleted


def graph(**inactive):
    return NS(
        units={c: NS(status=inactive.get(c, "active")) for c in ("U1", "U2")},
        sops={"S1": NS(unit_code="U1"), "S2": NS(unit_code="U2")},
        steps={1: NS(sop_code="S1", mandate_code="M1"), 2: NS(sop_code="S2", mandate_code="M2")},
        mandates={"M1": NS(unit_code="U1"), "M2": NS(unit_code="U1"), "M3": NS(unit_code="U2")},
    )


def practices(g, links=()):
    return {p["practice"]: p["linked_node_codes"] for p in sources.practice_facts(g, links)}


def test_a_mandate_is_a_practice_only_when_no_procedure_implements_it():
    links = [("sop:S1", "2"), ("sop:S1", "1"), ("sop:GONE", "1")]
    assert practices(graph(), links) == {"mandate:M3": [], "sop:S1": ["1", "2"], "sop:S2": []}


def test_dissolved_units_have_no_practices_and_implement_nothing():
    assert practices(graph(U2="inactive")) == {"mandate:M2": [], "sop:S1": []}


@pytest.mark.parametrize(
    ("methodology", "expected"),
    [
        (None, False),
        ("نص", False),
        ({"formula_ar": "أ ÷ ب"}, False),
        ({"formula_ar": "أ ÷ ب", "source_ar": "  "}, False),
        ({"formula_ar": "أ ÷ ب", "source_ar": "النظام المالي"}, True),
    ],
)
def test_methodology_needs_a_formula_and_a_source(methodology, expected):
    assert sources.documented(methodology) is expected


def test_the_target_reaches_the_facts_and_may_be_absent():
    """Q-297 البند 3: المستهدف في اللقطة، فيُحكم ببلوغه."""
    doc = {"id": "s", "direction": "higher_is_better", "baseline": None, "values": []}
    facts = sources.kpi_facts({"a": {**doc, "target": "90"}, "b": doc})
    assert [f["target"] for f in facts] == ["90", None]


def test_evidence_status_comes_from_the_index_columns():
    rows = [("a", "approved", True, None, "file"), ("b", "approved", False, None, "file"),
            ("c", "rejected", False, None, "file"), ("d", "submitted", False, "a", "email"),
            ("e", "draft", False, None, "kpi_series"),
            ("f", "approved", True, None, "file")]  # fmt: skip
    frame = pl.DataFrame(
        [{"id": i, "status": s, "current": c, "counted": c and i != "f",
          "parent_evidence_id": p, "kind": k,
          "subcriterion_id": "n", "requirement_id": None, "unit_id": None,
          "kpi_series_id": f"s-{i}" if k == "kpi_series" else None}
         for i, s, c, p, k in rows]
    )  # fmt: skip
    facts = sources.evidence_facts(NS(frame=frame))
    assert [f["status"] for f in facts] == ["approved", "superseded", "rejected", "pending",
                                            "pending", "suspended"]  # fmt: skip
    assert [f["sub_evidence"] for f in facts] == [False, False, False, True, False, False]
    assert [f["kind"] for f in facts] == ["file"] * 4 + ["kpi_series", "file"]
    assert sources.live_kpis(NS(frame=frame)) == {"e": "s-e"}
    flagged = sources.evidence_facts(NS(frame=frame), {"a": ["source_replaced", "moved"]})
    assert [f["review"] for f in flagged][:2] == [["moved"], []]


def test_one_subscriber_list_serves_the_worker_and_the_operator_tool():
    events = EventRegistry()
    events.define(PUBLISHED_EVENT, FrameworkPublished)
    events.define(RUN_COMPLETED_EVENT, GapRunCompleted)
    subscribers.install(events)
    assert [s.name for s in events.subscribers()] == ["advisor.gap_radar",
                                                      "gap_engine.framework_baseline"]  # fmt: skip
    with pytest.raises(ValueError, match="مسجل مسبقاً"):
        subscribers.install(events)

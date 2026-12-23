"""T-204 بلا قاعدة: كل حقل بمصدره أو ناقص، وما كتبه إنسان لا يحل محل المسجل
(C25 الخطوة 4؛ DS-04.R003، DS-04.R006)."""

from __future__ import annotations

import uuid
from datetime import date
from types import SimpleNamespace

import pytest

from app.organization.api import Place
from app.studio import spec
from app.zero_bureaucracy.api import Handoff

UNIT, HELD, ABOVE = (uuid.UUID(int=n) for n in (1, 2, 3))
RECORDED = {
    "step_no": 2, "title_ar": "تصنيف الطلب", "step_type_ar": None,
    "documents": [{"name_ar": "نموذج", "holder_ar": None}],
    "data_fields": [{"name_ar": "رقم", "source_ar": None}],
    "approvals": [{"approver_ar": "مدير القسم", "decides": True},
                  {"approver_ar": "أمين السر", "decides": False},
                  {"approver_ar": "لجنة", "decides": None}],
}  # fmt: skip


@pytest.fixture(autouse=True)
def organisation(monkeypatch):
    places = {HELD: Place(HELD, "P-2", "مدير القسم", ABOVE), ABOVE: Place(ABOVE, "P-1", "المدير")}
    monkeypatch.setattr(spec, "position_place", lambda conn, key: places.get(key))
    monkeypatch.setattr(spec, "unit_place", lambda conn, key: Place(UNIT, "U-1", "القسم"))
    link = SimpleNamespace(id=uuid.UUID(int=9), user_id=uuid.UUID(int=8))
    monkeypatch.setattr(spec, "holder_on", lambda conn, key, day: link if key == HELD else None)


def filled(facts=None, entered=None, accountable=HELD, **step):
    procedure = {"code": "PR-1", "title_ar": "إجراء", "version": 3, "unit_id": str(UNIT)}
    place = Handoff(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), procedure,
                    {**RECORDED, **step}, accountable)  # fmt: skip
    return spec.fields(None, place, facts or {}, entered or {}, date(2026, 1, 1))


def texts(field):
    return [i["text_ar"] for i in field["items"]]


def test_a_partly_counted_input_list_is_shown_and_stays_missing():
    out = filled(data_fields=None)["inputs"]
    assert (out["state"], texts(out), len(out["sources"])) == ("missing", ["مستند: نموذج"], 1)
    out = filled(documents=[], data_fields=[])["inputs"]
    assert (out["state"], texts(out)) == ("recorded", [])  # حُصرت ولا يوجد


def test_only_an_approval_that_decides_is_a_decision_limit():
    out = filled({"reversibility": "partial"})["decision_limits"]
    assert out["state"] == "recorded"
    assert texts(out) == ["القرار في هذه الخطوة لـ: مدير القسم", "القرار قابل للرجوع جزئياً"]
    out = filled({"reversibility": "irreversible"}, approvals=None)["decision_limits"]
    assert (out["state"], texts(out)) == ("missing", ["القرار غير قابل للرجوع"])
    out = filled(approvals=[])["decision_limits"]
    assert (out["state"], texts(out), out["sources"]) == ("missing", [], [])


def test_what_a_human_wrote_never_replaces_a_recorded_source():
    entry = {"items": ["كتبه إنسان"], "by": "u", "at": "t"}
    out = filled(entered={"inputs": entry, "outputs": entry})
    assert texts(out["inputs"]) == ["مستند: نموذج", "بيان: رقم"]
    assert out["inputs"]["entered_by"] is None
    assert (out["outputs"]["state"], texts(out["outputs"])) == ("entered", ["كتبه إنسان"])
    assert (out["outputs"]["entered_by"], out["outputs"]["entered_at"]) == ("u", "t")


def test_positions_are_held_vacant_or_missing():
    out = filled()
    assert (out["supervisor"]["state"], out["escalation"]["state"]) == ("recorded", "vacant")
    assert texts(out["escalation"]) == ["P-1: المدير"]
    assert "escalation" in spec.missing(out) and "supervisor" not in spec.missing(out)
    out = filled(accountable=None)
    assert {out[k]["state"] for k in spec.POSITIONS} == {"missing"}
    assert filled(accountable=ABOVE)["escalation"]["state"] == "missing"  # لا رئيس فوقها

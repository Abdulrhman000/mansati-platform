# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-119-cont على PostgreSQL حقيقي (C3، C5؛ DS-06.R004، DS-03.R026؛ Q-310): اختصاص الجهة إعداد يغيره
مدير النظام وحده بتدقيق، ومنه يُحكم أي دليل ينتج مخالفة، وتشغيل سابق لتغيّره يظهر قديماً."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import psycopg
import pytest

from app.policy.api import Role
from tests.evidence_helpers import T0, person
from tests.integration.test_auth_pg import _org
from tests.integration.test_evidence_pg import run
from tests.integration.test_framework_pg import service
from tests.integration.test_gap_engine_pg import detect, owner
from tests.integration.test_kpi_effectiveness_pg import build, latest
from tests.integration.test_tenant_settings_pg import ROLES, URL, _as, _events, http  # noqa: F401
from tests.proposed_contracts import kpi_effectiveness  # noqa: F401

pytestmark = pytest.mark.usefixtures("kpi_effectiveness")
KEY = "entity_jurisdiction"
OWN = {"GEM-2.1": "uae_federal", "ADAEP-2026-V2": "abu_dhabi", "DGEP-2025": "dubai"}


def put(http, org, value):
    _as(http, org.admin())
    response = http.patch(URL, json={KEY: value})
    assert response.status_code == 200, response.text
    assert response.json()[KEY] == value


def violations(view):
    return [g for g in view["gaps"] if g["violation"]]


# --- الإعداد ---


def test_the_setting_is_audited_with_both_values_and_can_be_cleared(database, http):
    org = _org(database, "ej-audit")
    _as(http, org.admin())
    assert http.get(URL).json()[KEY] is None  # لا يُفترض اختصاص
    put(http, org, None)
    put(http, org, "abu_dhabi")
    put(http, org, "abu_dhabi")
    put(http, org, None)
    assert [e[2] for e in _events(database, org)] == [
        {"fields": [KEY], KEY: {"from": None, "to": "abu_dhabi"}},
        {"fields": [KEY], KEY: {"from": "abu_dhabi", "to": None}},
    ]


@pytest.mark.parametrize("value", ["", "sharjah", "global", "tenant", "DUBAI", 1])
def test_an_unknown_jurisdiction_is_refused_and_writes_nothing(database, http, value):
    org = _org(database, "ej-bad")
    _as(http, org.admin())
    assert http.patch(URL, json={KEY: value}).status_code == 422
    assert http.get(URL).json()[KEY] is None and _events(database, org) == []
    with database.app_scope(org.id) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE identity.tenants SET entity_jurisdiction = 'global' WHERE id = %s",
                     (org.id,))  # fmt: skip


@pytest.mark.parametrize("role", ROLES)
def test_only_the_system_admin_changes_it_and_framework_readers_see_it(
    database, http, tmp_path, role
):
    http.app.state.frameworks = service(tmp_path)
    org, other = _org(database, "ej-roles"), _org(database, "ej-other")
    put(http, org, "dubai")
    who = person(org, role)
    _as(http, who)
    changed = http.patch(URL, json={KEY: "abu_dhabi"})
    assert changed.status_code == (200 if role is Role.SYSTEM_ADMIN else 403)
    want = {"code": "abu_dhabi", "label_ar": "جهات أبوظبي"} if role is Role.SYSTEM_ADMIN else {
        "code": "dubai", "label_ar": "جهات دبي"}  # fmt: skip
    seen = http.get("/references")
    if role is None:
        assert seen.status_code == 403
    else:
        assert seen.json()[KEY] == want
    _as(http, person(other, Role.REVIEWER))
    assert http.get("/references").json()[KEY] == {"code": None, "label_ar": "غير محدد"}


# --- المخالفة ---


@pytest.mark.parametrize("code", OWN)
def test_only_a_guide_of_the_entitys_own_jurisdiction_makes_a_violation(
    database, http, tmp_path, monkeypatch, code
):
    """القبول: مخالفة الدليل الاتحادي لجهة اتحادية وحدها، ودليل أبوظبي لأبوظبي، ودبي لدبي."""
    w = build(database, tmp_path, monkeypatch, code)
    unset = detect(database, w)
    assert bool(violations(unset)) == (code != "GEM-2.1")  # [افتراض] غير الاتحادي على إلزامه
    counts = {len(unset["gaps"])}
    for entity in OWN.values():
        put(http, w["org"], entity)
        view = detect(database, w)
        assert view[KEY]["code"] == entity and view["stale"] is False
        assert bool(violations(view)) == (entity == OWN[code])
        counts.add(len(view["gaps"]))
    assert len(counts) == 1  # الفجوة تبقى ملاحظة ولا تختفي


def test_a_tenant_framework_keeps_its_obligation_everywhere(database, http, tmp_path, monkeypatch):
    w = build(database, tmp_path, monkeypatch, "MY-FRAMEWORK")
    before = detect(database, w)
    assert violations(before)
    for entity in OWN.values():
        put(http, w["org"], entity)
        assert latest(database, w, owner(w))["stale"] is False  # لا أثر، فلا تنبيه
        assert len(violations(detect(database, w))) == len(violations(before))


def test_a_changed_jurisdiction_marks_the_earlier_run_stale_until_it_is_rerun(
    database, http, tmp_path, monkeypatch
):
    w = build(database, tmp_path, monkeypatch, "GEM-2.1")
    first = detect(database, w)
    assert first[KEY] == {"code": None, "label_ar": "غير محدد"} and first["stale_reasons"] == []
    put(http, w["org"], "dubai")  # ما زال الاتحادي لا يلزمها
    assert latest(database, w, owner(w))["stale"] is False
    put(http, w["org"], "uae_federal")
    old = latest(database, w, owner(w))
    assert old["run_id"] == first["run_id"] and old["stale"] is True
    assert old[KEY]["code"] is None and not violations(old)  # النتيجة بما حُسبت به
    [reason] = old["stale_reasons"]
    assert reason["code"] == KEY and "أعد تشغيل" in reason["message_ar"]
    w["gaps"]._clock = lambda: T0 + timedelta(minutes=1)  # بلا هذا يتساوى وقتا التشغيلين
    again = detect(database, w)
    assert again["stale"] is False and violations(again)
    put(http, w["org"], "abu_dhabi")
    assert latest(database, w, owner(w))["stale"] is True
    with database.app_scope(w["org"].id) as conn:
        rows = conn.execute("SELECT details->>'entity_jurisdiction' FROM audit.events"
                            " WHERE action = 'gap.detected' ORDER BY seq").fetchall()  # fmt: skip
    assert [r[0] for r in rows] == [None, "uae_federal"]


def test_framework_references_state_whether_they_apply_to_the_entity(database, http, tmp_path):
    org, svc = _org(database, "ej-refs"), service(tmp_path)
    made = run(database, svc.instantiate_pack, org.admin(), "adaep-collaborative-initiatives-2026")
    fid = UUID(made["frameworks"][0]["framework_id"])
    for entity, status in ((None, "not_determined"), ("abu_dhabi", "applies"),
                           ("dubai", "practice_only"),
                           ("uae_federal", "practice_only")):  # fmt: skip
        put(http, org, entity)
        read = run(database, svc.version, person(org, Role.REVIEWER), fid, 1)
        [cited] = read["references"]
        assert read[KEY]["code"] == entity and cited["applicability"] == status

# ruff: noqa: F811 - تجهيزات pytest مستوردة من test_evidence_pg و test_evidence_cont_pg
"""T-106-cont2 على PostgreSQL حقيقي (C4؛ DS-06.R007، DS-07.R007): يوم القفل بمنطقة المستأجر الزمنية
(Q-289 البند 8)، والرفع المتزامن مع نشر نسخة يُنقل إليها (Q-289 البند 10)، ومنهجية سلسلة المؤشر
(``kpi-series`` 1.1.0، Q-291 البند 2)، وقراءة أعلام المراجعة وحدها (Q-291 البند 13)، وقراءة دفعة
للسلاسل (Q-292 البند 4)."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.evidence.api import EvidenceConflict, EvidenceInvalid, EvidenceNotFound
from app.policy.api import PermissionDenied, Role
from app.shared.contracts import validate
from tests import file_samples as s
from tests import org_samples as o
from tests.evidence_helpers import OTHER_KEY, audits, person
from tests.integration.test_evidence_cont_pg import (
    fetch,
    link,
    publish_next,
    reader,
    relay,  # noqa: F401 - مثبّت
)
from tests.integration.test_evidence_pg import (
    approved,
    node,
    run,
    upload,
    world,  # noqa: F401 - مثبّت
)
from tests.integration.test_organization_pg import do_import
from tests.integration.test_organization_pg import service as org_service
from tests.proposed_contracts import evidence_cont  # noqa: F401 - مثبّت

EVE = datetime(2026, 12, 31, 21, 30, tzinfo=UTC)
"""ليلة رأس السنة: 2026 بتوقيت UTC، و 2027 بتوقيت دبي (UTC+4)."""
METHOD = {"formula_ar": "المتعاملون الراضون ÷ المستجيبون", "source_ar": "نظام الاستبيان"}


def zone(database, world, name):
    with database.app_scope(world["org"].id) as conn:
        conn.execute("UPDATE identity.tenants SET timezone = %s WHERE id = %s",
                     (name, world["org"].id))  # fmt: skip


def lock(database, world, period, criterion="1.1"):
    body = {"framework_id": str(world["framework_id"]), "criterion": criterion, "period": period}
    run(database, world["svc"].lock, reader(world, Role.CRITERION_OWNER), body)


# --- Q-289 البند 8: يوم الرفع بمنطقة المستأجر ---


def test_the_upload_day_of_undated_evidence_is_the_tenant_local_day(database, world):
    svc = world["svc"]
    svc._clock = lambda: EVE
    item = approved(database, world)  # رُفع والمستأجر بلا منطقة: يوم 2026-12-31
    lock(database, world, "2027")
    assert fetch(database, world, item)["locked"] is False
    upload(database, world, s.png(), "utc.png")  # 2026 بتوقيت UTC: خارج القفل

    zone(database, world, "Asia/Dubai")
    assert fetch(database, world, item)["locked"] is True  # القاعدة تعيد الحساب بالمنطقة
    with pytest.raises(EvidenceConflict) as err:
        upload(database, world, s.png(), "local.png")
    assert err.value.code == "period_locked"
    kpi = {"subcriterion_id": str(node(world, "1.1.1").id), "name_ar": "م", "unit": "days",
           "direction": "lower_is_better"}  # fmt: skip
    with pytest.raises(EvidenceConflict):
        run(database, svc.create_series, reader(world, Role.EVIDENCE_CONTRIBUTOR), kpi)
    dated = upload(database, world, s.png(), "d.png", evidence_date="2026-12-31")
    assert dated["status"] == "draft"  # التاريخ المُدخل يحكم لا يوم الرفع

    with database.app_scope(world["org"].id) as conn:  # والمحفز يحسب اليوم نفسه
        pending = uuid.UUID(dated["id"])
        row = conn.execute("SELECT created_at FROM evidence.items WHERE id = %s",
                           (pending,)).fetchone()  # fmt: skip
        day = conn.execute("SELECT evidence.lock_day(%s, NULL, %s, NULL)",
                           (world["org"].id, row[0])).fetchone()[0]  # fmt: skip
    assert day.isoformat() == "2027-01-01"


def test_a_zone_the_database_does_not_know_falls_back_to_utc(database, world):
    world["svc"]._clock = lambda: EVE
    lock(database, world, "2027")
    zone(database, world, "Not/AZone")
    assert upload(database, world, s.png(), "a.png")["status"] == "draft"


# --- Q-289 البند 10: رفع فحص بنده قبل النشر ويُحفظ بعد معالجة حدثه ---


class Paused:
    """منفذ ملفات يتوقف داخل معاملة الحفظ (بعد فحص البند وقبل الكتابة) حتى يُؤذن له."""

    def __init__(self, inner):
        self.inner, self.inside, self.go = inner, threading.Event(), threading.Event()

    def import_file(self, *args, **kwargs):
        self.inside.set()
        assert self.go.wait(60)
        return self.inner.import_file(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def settled(database, carrier, timeout=60.0):
    """حتى ينتهي المشترك أو ينتظر قفلاً استشارياً (قفل الإطار): لا توقيت مفترض."""
    deadline = time.monotonic() + timeout
    with database.owner_conn() as conn:
        conn.autocommit = True
        while time.monotonic() < deadline and carrier.is_alive():
            row = conn.execute(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
            ).fetchone()
            if row[0]:
                return "waiting"
            time.sleep(0.05)
    return "alive" if carrier.is_alive() else "done"


def test_an_upload_racing_a_publish_lands_on_the_new_version(
    database, world, tmp_path, relay, evidence_cont
):
    """الترتيب حتمي: الرفع يفحص بند النسخة 1 ويتوقف؛ تُنشر النسخة 2؛ يبدأ مشترك النقل فينتظر قفل
    الإطار؛ يُثبَّت الرفع؛ فيراه المشترك وينقله. قبل الإصلاح كان المشترك يُنهي قبل الحفظ فيبقى الدليل
    على النسخة 1 حتى النشر التالي."""
    svc = world["svc"]
    paused = svc.files = Paused(svc.files)
    out: dict[str, object] = {}

    def save():
        try:
            out["created"] = upload(database, world, s.png(), "race.png", code="1.1.1")
        except Exception as exc:  # noqa: BLE001 - يُعاد في الخيط الرئيسي
            out["error"] = exc

    def deliver():
        try:
            relay()
        except Exception as exc:  # noqa: BLE001
            out["relay_error"] = exc

    saver = threading.Thread(target=save)
    saver.start()
    assert paused.inside.wait(60)
    nodes = publish_next(database, world, tmp_path)
    carrier = threading.Thread(target=deliver)
    carrier.start()
    state = settled(database, carrier)  # بلا الإصلاح: "done" والدليل يبقى على النسخة 1
    paused.go.set()
    saver.join(60)
    carrier.join(60)
    assert "error" not in out and "relay_error" not in out, out
    created = out["created"]
    assert isinstance(created, dict)
    got = fetch(database, world, uuid.UUID(created["id"]))
    assert got["evidence"]["subcriterion_id"] == str(nodes["1.1.1"].id)
    assert got["review"] == []
    with database.app_scope(world["org"].id) as conn:
        row = conn.execute("SELECT outcome, from_version_no, to_version_no FROM evidence.carries"
                           " WHERE evidence_id = %s", (created["id"],)).fetchone()  # fmt: skip
    assert row == ("carried", 1, 2)
    assert state == "waiting"


def test_after_the_publish_the_old_node_is_refused_as_before(
    database, world, tmp_path, relay, evidence_cont
):
    publish_next(database, world, tmp_path)
    with pytest.raises(EvidenceConflict) as err:
        upload(database, world, s.png(), "late.png", code="1.1.1")
    assert err.value.code == "outdated_node"


def test_a_replacement_follows_its_original_to_the_new_version(
    database, world, tmp_path, relay, evidence_cont
):
    requirement = str(node(world, "1.1.1").requirements[0].id)
    old = approved(database, world, requirement_id=requirement)
    owner = reader(world, Role.CRITERION_OWNER)
    nodes = publish_next(database, world, tmp_path)
    relay()
    new = run(database, world["svc"].replace, owner, old, s.jpeg(), "b.jpg", {"title_ar": "ب"})
    got = fetch(database, world, uuid.UUID(new["id"]))["evidence"]
    assert got["subcriterion_id"] == str(nodes["1.1.1"].id)
    assert got["requirement_id"] == str(nodes["1.1.1"].requirements[0].id)


# --- Q-291 البند 2: منهجية المؤشر ---


def units(database, tmp_path, org):
    do_import(database, org_service(tmp_path), org.admin(), o.org_xlsx(o.full_rows()), "org.xlsx")
    with database.app_scope(org.id) as conn:
        return [r[0] for r in conn.execute("SELECT id FROM organization.units ORDER BY code")]


def series(database, world, **extra):
    body = {"subcriterion_id": str(node(world, "1.1.1").id), "name_ar": "رضا المتعاملين",
            "unit": "percent", "direction": "higher_is_better", **extra}  # fmt: skip
    return run(database, world["svc"].create_series, reader(world, Role.EVIDENCE_CONTRIBUTOR), body)


def valued(database, world, created):
    """قيمة بمصدر معتمد: سلسلة بلا قيمة لا تُرسل."""
    source = approved(database, world, evidence_date="2024-12-31")
    value = {"period": "2024", "value": "80", "source_evidence_item_id": str(source)}
    run(database, world["svc"].add_values, reader(world, Role.EVIDENCE_CONTRIBUTOR),
        uuid.UUID(created["id"]), {"values": [value]})  # fmt: skip


def test_a_series_without_values_is_not_submitted(database, world):
    """الإرسال يقفل القيم، فسلسلة فارغة تبقى مسودة حتى تُضاف قيمة (Q-319)."""
    svc, contributor = world["svc"], reader(world, Role.EVIDENCE_CONTRIBUTOR)
    created = series(database, world)
    item = uuid.UUID(created["evidence_id"])
    with pytest.raises(EvidenceConflict) as err:
        run(database, svc.submit, contributor, item)
    assert err.value.code == "empty_series"
    valued(database, world, created)
    assert run(database, svc.submit, contributor, item)["status"] == "submitted"


def doc(database, world, created):
    return run(database, world["svc"].series, reader(world), uuid.UUID(created["id"]))["series"]


def test_methodology_is_stored_on_creation_and_read_in_the_contract(database, world, tmp_path):
    mine = units(database, tmp_path, world["org"])[0]
    full = {**METHOD, "scope_ar": "كل مراكز الخدمة", "sample_ar": "  ", "owner_unit_id": str(mine)}
    created = series(database, world, methodology=full)
    got = doc(database, world, created)
    validate("kpi-series", got)
    method = {k: v for k, v in got["methodology"].items() if k != "frequency"}  # 1.2.0
    assert method == {**METHOD, "scope_ar": "كل مراكز الخدمة", "sample_ar": None,
                                  "owner_unit_id": str(mine)}  # fmt: skip
    plain = doc(database, world, series(database, world))
    validate("kpi-series", plain)
    assert plain["methodology"] is None


@pytest.mark.parametrize(
    ("methodology", "code"),
    [
        ("نص", "invalid_methodology"),
        ({**METHOD, "weight": "1"}, "invalid_methodology"),
        ({"source_ar": "نظام"}, "invalid_formula_ar"),
        ({"formula_ar": "أ ÷ ب", "source_ar": " "}, "invalid_source_ar"),
        ({**METHOD, "formula_ar": "x" * 1001}, "invalid_formula_ar"),
        ({**METHOD, "scope_ar": "x" * 301}, "invalid_scope_ar"),
        ({**METHOD, "owner_unit_id": "ليس معرّفاً"}, "invalid_owner_unit_id"),
        ({**METHOD, "owner_unit_id": str(uuid.uuid4())}, "invalid_owner_unit_id"),
    ],
)
def test_invalid_methodology_is_refused(database, world, methodology, code):
    with pytest.raises(EvidenceInvalid) as err:
        series(database, world, methodology=methodology)
    assert err.value.code == code


def test_the_owner_unit_is_one_of_the_tenant_own_units(database, world, tmp_path):
    theirs = units(database, tmp_path, world["other"])[0]
    with pytest.raises(EvidenceInvalid) as err:
        series(database, world, methodology={**METHOD, "owner_unit_id": str(theirs)})
    assert err.value.code == "invalid_owner_unit_id"
    created = series(database, world)
    with (
        pytest.raises(psycopg.errors.ForeignKeyViolation),
        database.app_scope(world["org"].id) as conn,
    ):  # والقاعدة كذلك
        conn.execute("UPDATE evidence.kpi_series SET methodology_formula_ar = 'أ',"
                     " methodology_source_ar = 'ب', methodology_owner_unit_id = %s WHERE id = %s",
                     (theirs, created["id"]))  # fmt: skip
    for half in ("methodology_formula_ar = 'أ'", "methodology_scope_ar = 'ن'"):
        with (
            pytest.raises(psycopg.errors.CheckViolation),
            database.app_scope(world["org"].id) as conn,
        ):
            conn.execute(f"UPDATE evidence.kpi_series SET {half} WHERE id = %s",  # noqa: S608
                         (created["id"],))  # fmt: skip
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        database.app_scope(world["org"].id) as conn,
    ):  # ما عدا المنهجية لا يُعدَّل
        conn.execute("UPDATE evidence.kpi_series SET name_ar = 'آخر' WHERE id = %s",
                     (created["id"],))  # fmt: skip


def test_methodology_is_edited_on_an_approved_series_and_audited(database, world):
    svc, contributor = world["svc"], reader(world, Role.EVIDENCE_CONTRIBUTOR)
    created = series(database, world)
    valued(database, world, created)
    item = uuid.UUID(created["evidence_id"])
    run(database, svc.submit, contributor, item)
    run(database, svc.approve, reader(world), item)
    sid = uuid.UUID(created["id"])
    out = run(database, svc.set_methodology, contributor, sid, {"methodology": METHOD}, "10.0.0.2")
    assert out["changed"] == ["formula_ar", "source_ar"]
    assert doc(database, world, created)["methodology"]["formula_ar"] == METHOD["formula_ar"]
    again = run(database, svc.set_methodology, contributor, sid, {"methodology": METHOD})
    assert again["changed"] == []
    edited = {**METHOD, "scope_ar": "الإدارة كلها"}
    assert run(database, svc.set_methodology, contributor, sid, {"methodology": edited})[
        "changed"
    ] == ["scope_ar"]
    trail = [d for _, d, r in audits(database, world["org"], "kpi.updated")
             if d["op"] == "methodology_set" and r == created["id"]]  # fmt: skip
    assert trail == [{"op": "methodology_set", "fields": ["formula_ar", "source_ar"]},
                     {"op": "methodology_set", "fields": ["scope_ar"]}]  # fmt: skip
    with pytest.raises(EvidenceInvalid) as err:  # لا محو
        run(database, svc.set_methodology, contributor, sid, {"methodology": None})
    assert err.value.code == "invalid_methodology"
    with pytest.raises(EvidenceInvalid):
        run(database, svc.set_methodology, contributor, sid, ["ليس كائناً"])


def test_methodology_edit_is_refused_out_of_scope_retired_or_locked(database, world):
    svc, contributor = world["svc"], reader(world, Role.EVIDENCE_CONTRIBUTOR)
    created = series(database, world)
    sid = uuid.UUID(created["id"])
    body = {"methodology": METHOD}
    with pytest.raises(PermissionDenied):
        run(database, svc.set_methodology, person(world["org"], Role.EVIDENCE_CONTRIBUTOR,
                                                  OTHER_KEY), sid, body)  # fmt: skip
    with pytest.raises(PermissionDenied):
        run(database, svc.set_methodology, reader(world), sid, body)  # المراجع لا يرفع
    with pytest.raises(EvidenceNotFound):
        run(database, svc.set_methodology, contributor, uuid.uuid4(), body)
    lock(database, world, "2026")
    with pytest.raises(EvidenceConflict) as err:
        run(database, svc.set_methodology, contributor, sid, body)
    assert err.value.code == "period_locked"
    other = series(database, world, evidence_date="2025-06-01")
    valued(database, world, other)
    item = uuid.UUID(other["evidence_id"])
    run(database, svc.submit, contributor, item)
    run(database, svc.reject, reader(world), item, "ناقص")
    with pytest.raises(EvidenceConflict) as err:
        run(database, svc.set_methodology, contributor, uuid.UUID(other["id"]), body)
    assert err.value.code == "series_retired"


# --- Q-291 البند 13: أعلام المراجعة وحدها ---


def test_review_flags_match_the_listing_without_decrypting_or_auditing(
    database, world, tmp_path, relay, evidence_cont
):
    svc = world["svc"]
    flagged = {code: approved(database, world, code=code, evidence_date="2025-03-01")
               for code in ("1.1.1", "1.1.2", "1.2.1")}  # fmt: skip
    linked = uuid.UUID(link(database, world, flagged["1.1.1"], code="3.1")["id"])
    owner = reader(world, Role.CRITERION_OWNER)
    new = run(database, svc.replace, owner, flagged["1.1.1"], s.jpeg(), "b.jpg", {"title_ar": "ب"})
    run(database, svc.submit, owner, uuid.UUID(new["id"]))
    run(database, svc.approve, reader(world), uuid.UUID(new["id"]))
    publish_next(database, world, tmp_path)
    relay()
    before = len(audits(database, world["org"], "evidence.personal_read"))
    flags = run(database, svc.review_flags, reader(world))
    assert len(audits(database, world["org"], "evidence.personal_read")) == before
    assert flags == {str(flagged["1.1.2"]): ["changed"], str(flagged["1.2.1"]): ["removed"],
                     str(linked): ["source_replaced"]}  # fmt: skip
    listed = run(database, svc.list_items, reader(world), {"needs_review": "1"})
    assert flags == {e["evidence"]["id"]: [r["reason"] for r in e["review"]]
                     for e in listed["items"]}  # fmt: skip
    narrow = run(database, svc.review_flags, person(world["org"], Role.REVIEWER, OTHER_KEY))
    assert narrow == {str(flagged["1.2.1"]): ["removed"]}
    assert run(database, svc.review_flags, person(world["org"], None)) == {}


# --- Q-292 البند 4: قراءة دفعة للسلاسل ---


def test_series_batch_equals_one_read_per_series(database, world):
    svc = world["svc"]
    first = series(database, world, methodology=METHOD)
    second = series(database, world)
    ids = [uuid.UUID(first["id"]), uuid.UUID(second["id"])]
    batch = run(database, svc.series_batch, reader(world), [*ids, ids[0]])
    assert list(batch) == [str(i) for i in ids]
    for i in ids:
        assert batch[str(i)] == run(database, svc.series, reader(world), i)
    assert run(database, svc.series_batch, reader(world), []) == {}
    with pytest.raises(EvidenceNotFound):
        run(database, svc.series_batch, reader(world), [ids[0], uuid.uuid4()])
    with pytest.raises(PermissionDenied):
        run(database, svc.series_batch, person(world["org"], Role.REVIEWER, OTHER_KEY), ids)

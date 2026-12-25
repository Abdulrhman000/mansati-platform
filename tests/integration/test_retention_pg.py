"""T-213-cont على PostgreSQL حقيقي: ما يُحذف، وقبله ما لا يجوز أن يُحذف.

كل البيانات مصطنعة في قاعدة الاختبار. اختبار الحذف لكل فئة واختبار البقاء من جدول ADR-005.
"""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.audit.backup.state import LABELS
from app.audit.retention import __main__ as cli
from app.audit.retention import citations, runs, store
from app.audit.retention import files as sweeper
from app.audit.retention.awaiting import RetentionApprovals
from app.audit.retention.classes import CLASSES as DEFINED
from app.audit.retention.classes import KEPT, MIN_DAYS
from app.commercial.licensing.state import LicenseState
from app.integration.api import FileStore
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.config import load_defaults
from app.shared.tenancy import tenant_scope
from app.subscribers import streams
from tests import file_samples as s
from tests.evidence_helpers import KEY, person, proposed_evidence_audit  # noqa: F401
from tests.inbox_helpers import ids, waiting
from tests.proposed_contracts import (  # noqa: F401
    retention_contracts,
    without_retention_contracts,
)
from tests.retention_helpers import CLASSES, NOW, OLD, Bench, insert

pytestmark = pytest.mark.usefixtures("retention_contracts")
DAYS = 60
EVERY = dict.fromkeys(CLASSES, DAYS)


@pytest.fixture(autouse=True)
def clean(database):
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs; DELETE FROM audit.retention_files")
    yield
    runs.configure(None)


@pytest.fixture
def bench(database, tmp_path):
    return Bench(database, tmp_path)


@pytest.fixture
def other(database, tmp_path):
    made = Bench(database, tmp_path / "other", "ret-b")
    return made


def limits(monkeypatch, **values):
    monkeypatch.setattr(runs, "_limit", lambda name: values.get(name, 1000))


def counts(run, name):
    return run["counts"][name]


# --- ADR-005: لكل فئة، المنتهي يُحذف وغير المنتهي يبقى والحذف يُسجل ---


@pytest.mark.parametrize("name", CLASSES)
def test_expired_goes_unexpired_stays_and_the_deletion_is_logged(bench, other, name):
    old = bench.seed(name)
    young = bench.seed(name, NOW - timedelta(days=DAYS - 1))
    others = other.seed(name)
    if name == "domain_events":
        bench.seed(name)  # آخر حدث يبقى دائماً
    before = bench.ids(name)
    bench.period(**{name: DAYS})
    run = bench.delete()
    assert run["status"] == "done" and run["deleted_count"] == 1
    assert before - bench.ids(name) == {old} and bench.has(name, young)
    assert other.has(name, others)
    [event] = bench.events(store.DELETED)
    assert event == {"batch": 1, "counts": {name: 1}, "remaining": 0}
    assert other.events(store.DELETED) == []
    assert bench.intact() and other.intact()


def test_the_age_boundary_is_the_approved_number_of_days(bench):
    now = datetime.now(UTC)  # لا ``NOW``: وقت استيراد الملف، والمجموعة الكاملة قد تطول أكثر من ساعة
    kept = bench.seed("model_invocations", now - timedelta(days=DAYS) + timedelta(minutes=30))
    gone = bench.seed("model_invocations", now - timedelta(days=DAYS, minutes=1))
    bench.period(model_invocations=DAYS)
    bench.delete()
    assert bench.ids("model_invocations") & {kept, gone} == {kept}


# --- بلا مدة معتمدة لا حذف ---


def test_nothing_is_deletable_without_an_approved_period(bench):
    items = {n: bench.seed(n) for n in CLASSES}
    refused = bench.call(bench.admin, "POST", "/preview")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "no_period")
    bench.save(EVERY)  # مسودة لم تُعتمد
    assert bench.call(bench.admin, "POST", "/preview").json()["detail"]["code"] == "no_period"
    bench.approve_policy(bench.status()["draft"])
    bench.period()  # نسخة معتمدة بلا أي مدة تلغي السابقة
    assert bench.call(bench.admin, "POST", "/preview").json()["detail"]["code"] == "no_period"
    bench.work()
    assert all(bench.has(n, i) for n, i in items.items())


def test_a_class_without_a_period_stays_when_another_class_is_deleted(bench):
    items = {n: bench.seed(n) for n in CLASSES}
    bench.period(model_invocations=DAYS)
    run = bench.delete()
    assert set(run["counts"]) == {"model_invocations"}
    gone = {n for n, i in items.items() if not bench.has(n, i)}
    assert gone == {"model_invocations"}


BAD_PERIODS = [
    {"model_invocations": MIN_DAYS - 1},
    {"model_invocations": 36501},
    {"model_invocations": True},
    {"model_invocations": "90"},
    {"audit_events": 365},
    {"evidence_approved": 365},
]


@pytest.mark.parametrize("bad", BAD_PERIODS)
def test_a_short_period_or_an_unsettled_class_is_refused(bench, bad):
    assert bench.save(bad).status_code == 422
    assert bench.status()["draft"] is None


def test_the_view_says_what_is_never_deleted_and_offers_no_default(bench):
    seen = bench.status()
    assert seen["policy"] is None and {c["class"] for c in seen["classes"]} == set(CLASSES)
    kept = {n["label_ar"]: n["reason_ar"] for n in seen["not_deleted"]}
    assert "سجل التدقيق" in kept and "الأدلة المعتمدة" in kept
    assert not [k for k in load_defaults() if k.startswith("retention.") and k.endswith("days")]


# --- شخصان ---


def test_the_editor_does_not_approve_the_periods(bench):
    both = Subject(bench.admin.user_id, bench.org.id,
                   frozenset({Grant(Role.SYSTEM_ADMIN), Grant(Role.REVIEWER)}),
                   LicenseState.ACTIVE)  # fmt: skip
    draft = bench.save(EVERY, both).json()["draft"]
    second = bench.subject(Role.SYSTEM_ADMIN)
    draft = bench.save(EVERY | {"model_invocations": 90}, second).json()["draft"]
    assert bench.approve_policy(draft, both).status_code == 403  # محرر سابق للمسودة نفسها
    assert bench.status()["policy"] is None
    with pytest.raises(psycopg.errors.CheckViolation), bench.db.owner_conn() as conn:
        conn.execute(
            "UPDATE audit.retention_policies SET status = 'approved', approved_by = %s,"
            " approved_at = now() WHERE tenant_id = %s", (both.user_id, bench.org.id))  # fmt: skip
    assert bench.approve_policy(draft).status_code == 200


def test_an_approval_of_an_older_draft_and_an_edit_of_an_older_version_are_refused(bench):
    first = bench.save(EVERY).json()["draft"]
    bench.save({"model_invocations": 90})
    late = bench.approve_policy(first)
    assert (late.status_code, late.json()["detail"]["code"]) == (409, "policy_changed")
    body = {"periods": {}, "basis_ar": "x", "base_version": None}
    assert bench.call(bench.admin, "PUT", "/policy", json=body).status_code == 409
    assert bench.approve_policy(bench.status()["draft"]).status_code == 200


def test_the_requester_does_not_approve_the_deletion(bench):
    item = bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    both = Subject(uuid.uuid4(), bench.org.id,
                   frozenset({Grant(Role.SYSTEM_ADMIN), Grant(Role.REVIEWER)}),
                   LicenseState.ACTIVE)  # fmt: skip
    run = bench.call(both, "POST", "/preview").json()["run"]
    assert bench.approve(run, both).status_code == 403
    bench.work()
    assert bench.has("model_invocations", item)
    with pytest.raises(psycopg.errors.CheckViolation), bench.db.owner_conn() as conn:
        conn.execute("UPDATE audit.retention_runs SET status = 'approved', approved_by = %s,"
                     " approved_at = now() WHERE id = %s", (both.user_id, run["id"]))  # fmt: skip
    assert bench.approve(run).status_code == 200


def test_a_preview_alone_deletes_nothing(bench):
    item = bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    run = bench.preview()
    bench.work()
    assert bench.has("model_invocations", item)
    with bench.db.app_scope(bench.org.id) as conn:
        answer = conn.execute("SELECT audit.retention_delete(%s, 10, now())", (run["id"],))
        assert answer.fetchone() == ("not_approved",)
    assert bench.has("model_invocations", item)


def test_the_application_role_has_no_direct_way_to_delete(bench):
    bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    run = bench.preview()
    tables = [d.table for n, d in DEFINED.items()] + ["audit.retention_items",
                                                      "audit.retention_runs",
                                                      "audit.retention_holds"]  # fmt: skip
    for table in tables:
        with (pytest.raises(psycopg.errors.InsufficientPrivilege),
              bench.db.app_scope(bench.org.id) as conn):  # fmt: skip
            conn.execute(f"DELETE FROM {table}")  # noqa: S608
    with (pytest.raises(psycopg.errors.InsufficientPrivilege),
          bench.db.app_scope(bench.org.id) as conn):  # fmt: skip
        conn.execute("SELECT audit.retention_drop_files(gen_random_uuid(), '{}', now())")
    bench.approve(run)
    with (pytest.raises(psycopg.errors.CheckViolation),
          bench.db.app_scope(bench.org.id) as conn):  # fmt: skip
        conn.execute(
            "INSERT INTO audit.retention_items (tenant_id, run_id, position, class, item_id)"
            " VALUES (%s, %s, 1, 'model_invocations', %s)",
            (bench.org.id, run["id"], uuid.uuid4()))  # fmt: skip


# --- الحجز القانوني ---


@pytest.mark.parametrize("scope", ["tenant", "class", "item"])
def test_a_hold_keeps_what_it_covers(bench, scope):
    items = [bench.seed("model_invocations") for _ in range(2)]
    job = bench.seed("finished_jobs")
    bench.period(model_invocations=DAYS, finished_jobs=DAYS)
    args = {"tenant": (), "class": ("model_invocations",),
            "item": ("model_invocations", items[0])}[scope]  # fmt: skip
    hold = bench.hold(*args)
    held = {"tenant": 2, "class": 2, "item": 1}[scope]
    run = bench.preview()
    assert counts(run, "model_invocations")["kept"] == {"held": held}
    if run["status"] == "previewed":
        bench.approve(run)
        bench.work()
    assert bench.has("model_invocations", items[0])
    assert bench.has("model_invocations", items[1]) is (scope != "item")
    assert bench.has("finished_jobs", job) is (scope == "tenant")
    # من وضعه لا يرفعه، وغيره يرفعه بسبب
    path, body = f"/holds/{hold}/release", {"reason_ar": "انتهت القضية"}
    assert bench.call(bench.reviewer, "POST", path, json=body).status_code == 403
    second = bench.subject(Role.REVIEWER)
    assert bench.call(second, "POST", path, json=body).json()["holds"] == []
    assert bench.call(second, "POST", path, json=body).status_code == 409
    bench.delete()
    assert not bench.has("model_invocations", items[0])


@pytest.mark.parametrize("when", ["before_approval", "after_approval", "between_batches"])
def test_a_hold_placed_late_still_stops_the_deletion(bench, monkeypatch, when):
    limits(monkeypatch, batch_items=1)
    items = {bench.seed("model_invocations") for _ in range(3)}
    bench.period(model_invocations=DAYS)
    run = bench.preview()
    if when == "before_approval":
        bench.hold("model_invocations")
        refused = bench.approve(run)
        assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "preview_changed")
        assert bench.status()["run"]["status"] == "changed"
        assert bench.approve(run).json()["detail"]["code"] == "not_awaiting"
    else:
        bench.approve(run)
        if when == "between_batches":
            worker = bench.worker()
            worker.step()
            worker.close()
        bench.hold()
        bench.work()
        state = bench.status()["run"]
        assert (state["status"], state["stop_code"]) == ("stopped", "items_changed")
        [stop] = bench.events(store.STOPPED)
        done = 1 if when == "between_batches" else 0
        assert stop == {"code": "items_changed", "deleted": done, "remaining": 3 - done}
    left = 2 if when == "between_batches" else 3
    assert len(bench.ids("model_invocations") & items) == left and bench.intact()


def test_a_hold_names_something_that_exists_in_this_tenant(bench, other):
    foreign = other.seed("model_invocations")
    for body in ({"class": "model_invocations", "item_id": str(foreign)},
                 {"class": None, "item_id": str(foreign)}, {"class": "nope"},
                 {"class": "decision_log", "item_id": str(foreign)}):  # fmt: skip
        done = bench.call(bench.admin, "POST", "/holds", json=body | {"reason_ar": "س"})
        assert done.status_code == 422, body
    assert bench.call(bench.admin, "POST", "/holds", json={"reason_ar": " "}).status_code == 422


@pytest.mark.parametrize("name", [None, "decision_log"])
def test_a_hold_also_stops_the_decision_log_purge(bench, other, name):
    for made in (bench, other):
        _decision(made)
    bench.hold(name)
    with bench.db.app_conn() as conn:
        conn.execute("SELECT policy.decision_log_purge(365)")
    assert _decisions(bench) == 1 and _decisions(other) == 0


def _decision(made):
    with made.db.app_scope(made.org.id) as conn:
        conn.execute(
            "INSERT INTO policy.decision_log (tenant_id, decided_at, subject_type, subject_id,"
            " action, resource_type, allowed, reason_code, input_hash)"
            " VALUES (%s, %s, 'user', 'u', 'a.b', 'r', true, 'ok', %s)",
            (made.org.id, OLD, "0" * 64))  # fmt: skip


def _decisions(made):
    with made.db.app_scope(made.org.id) as conn:
        return conn.execute("SELECT count(*) FROM policy.decision_log WHERE decided_at < now()"
                            " - interval '1 year'").fetchone()[0]  # fmt: skip


# --- الاستشهاد ---


def _cite_decision(bench, item):
    bench.decision({"sources": [{"evidence_id": str(item), "reason": "rejected_evidence"}]})


def _cite_draft(bench, item):
    bench.seed("drafts_unapproved", NOW, evidence_item_ids=[item])


def _cite_approved_draft(bench, item):
    who = uuid.uuid4()
    draft = bench.seed("drafts_unapproved", OLD)
    blob = bench.enc("drafting.drafts.content_enc", draft, {"t": "x"})
    with bench.db.owner_conn() as conn:
        conn.execute(
            "UPDATE drafting.drafts SET evidence_item_ids = %s, content_enc = %s,"
            " ruleset_version = '1', evidence_digest = %s, status = 'awaiting_review'"
            " WHERE id = %s", ([item], blob, "0" * 64, draft))  # fmt: skip
        conn.execute(
            "UPDATE drafting.drafts SET status = 'approved', reviewed_by = %s,"
            " reviewed_at = now(), review_decision = 'approve' WHERE id = %s",
            (who, draft),
        )


def _cite_lesson(bench, item):
    """ذكر داخل نص مشفر في سجل معرفة."""
    lesson = uuid.uuid4()
    blob = bench.enc("organization.knowledge_versions.content", lesson, {"ev": str(item)})
    with bench.db.owner_conn() as conn:
        insert(conn, "organization.knowledge_versions", tenant_id=bench.org.id, id=lesson,
               kind="lesson", entry_id=uuid.uuid4(), version=1, content_enc=blob,
               created_by=uuid.uuid4(), created_at=NOW)  # fmt: skip


CITERS = {"decision": _cite_decision, "draft": _cite_draft, "approved_draft": _cite_approved_draft,
          "lesson": _cite_lesson}  # fmt: skip


@pytest.mark.parametrize("citer", CITERS)
def test_cited_evidence_stays_and_its_neighbour_goes(bench, citer):
    cited, free = bench.seed("evidence_unapproved"), bench.seed("evidence_unapproved")
    CITERS[citer](bench, cited)
    bench.period(evidence_unapproved=DAYS)
    run = bench.delete()
    assert counts(run, "evidence_unapproved")["kept"] == {"cited": 1}
    assert bench.has("evidence_unapproved", cited) and not bench.has("evidence_unapproved", free)


def test_a_citation_after_the_approval_stops_the_deletion(bench):
    item = bench.seed("evidence_unapproved")
    bench.period(evidence_unapproved=DAYS)
    bench.approved()
    _cite_decision(bench, item)
    bench.work()
    state = bench.status()["run"]
    assert (state["status"], state["stop_code"]) == ("stopped", "items_changed")
    assert bench.has("evidence_unapproved", item)


def test_an_engine_input_snapshot_alone_is_not_a_citation(bench):
    item = bench.seed("evidence_unapproved")
    bench.decision({"ok": 1}, inputs={"evidence": [str(item)]})
    bench.period(evidence_unapproved=DAYS)
    bench.delete()
    assert not bench.has("evidence_unapproved", item)


def test_a_field_that_cannot_be_opened_deletes_nothing(bench):
    item = bench.seed("evidence_unapproved")
    bench.period(evidence_unapproved=DAYS)
    bench.approved()
    record = bench.decision({"ok": 1})
    with bench.db.owner_conn() as conn:
        conn.execute("ALTER TABLE engines.decision_records DISABLE TRIGGER USER")
        conn.execute("UPDATE engines.decision_records SET output_enc = %s WHERE id = %s",
                     (b"x" * 40, record))  # fmt: skip
        conn.execute("ALTER TABLE engines.decision_records ENABLE TRIGGER USER")
    bench.work()
    state = bench.status()["run"]
    assert (state["status"], state["stop_code"]) == ("stopped", "unreadable_field")
    assert bench.has("evidence_unapproved", item)
    refused = bench.call(bench.admin, "POST", "/preview")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "unreadable_field")


def test_a_model_call_of_a_kept_draft_stays_until_the_draft_goes(bench):
    call = bench.seed("model_invocations")
    draft = bench.seed("drafts_unapproved", model_invocation_id=call)
    bench.period(model_invocations=DAYS)
    assert counts(bench.preview(), "model_invocations")["kept"] == {"cited": 1}
    bench.period(drafts_unapproved=DAYS, model_invocations=DAYS)
    bench.delete()
    assert not bench.has("drafts_unapproved", draft) and bench.has("model_invocations", call)
    bench.delete()
    assert not bench.has("model_invocations", call)


def test_every_column_that_can_carry_an_id_is_searched(database):
    """جدول جديد يدخل الفحص وحده، وما استُثني مكتوب هنا كاملاً."""
    with database.owner_conn() as conn:
        found = citations.columns(conn)
        every = {f"{t}.{c}" for t, c, k in conn.execute(citations._COLUMNS).fetchall()
                 if k in ("uuid", "uuid[]", "jsonb") or c.endswith("_enc")}  # fmt: skip
    seen = {f"{t}.{c}" for t, c, _ in found}
    assert {c.rsplit(".", 1)[0] for c in every - seen} == citations.HISTORY - {
        "policy.decision_log"  # لا عمود معرّف فيه غير الجهة
    }
    assert citations.HISTORY == {
        "audit.events", "policy.decision_log", "audit.jobs", "audit.job_schedules",
        "audit.domain_events", "audit.event_inbox", "audit.retention_policies",
        "audit.retention_holds", "audit.retention_runs", "audit.retention_items",
        "audit.retention_files"}  # fmt: skip
    assert set(LABELS) <= every
    assert citations.INPUT_SNAPSHOTS <= seen


def test_every_table_with_a_source_file_protects_its_file(database):
    """دالة حذف الملفات تذكر كل عمود يشير إلى ملف مستورد، ولو بلا مفتاح أجنبي."""
    with database.owner_conn() as conn:
        body = conn.execute("SELECT prosrc FROM pg_proc WHERE proname = 'retention_drop_files'"
                            ).fetchone()[0]  # fmt: skip
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT attrelid::regclass::text FROM pg_attribute a JOIN pg_class c"
                " ON c.oid = a.attrelid WHERE c.relkind = 'r'"
                " AND attname IN ('source_file_id', 'file_id') AND NOT attisdropped"
            ).fetchall()
        }
    assert len(tables) >= 12 and not {t for t in tables if t not in body}


# --- ما يبقى في كل فئة ---


def test_evidence_awaiting_approved_or_in_a_locked_period_stays(bench):
    waits = bench.seed("evidence_unapproved", status="submitted")
    good = bench.seed("evidence_unapproved", status="approved")
    draft = bench.seed("evidence_unapproved", status="draft")
    bench.period(evidence_unapproved=DAYS)
    run = bench.delete()
    assert counts(run, "evidence_unapproved")["kept"] == {"awaiting_decision": 1}
    assert bench.ids("evidence_unapproved") == {waits, good} and draft not in {waits, good}


def test_evidence_in_a_locked_period_stays(bench, proposed_evidence_audit):  # noqa: F811
    item = bench.seed("evidence_unapproved")
    owner = person(bench.org, Role.CRITERION_OWNER, KEY)
    with bench.db.app_conn() as conn:
        bench.evidence().lock(
            conn, owner, {"framework_id": str(bench.world()["framework_id"]), "criterion": "1.1"}
        )
    bench.period(evidence_unapproved=DAYS)
    run = bench.preview()
    assert (run["status"], counts(run, "evidence_unapproved")["kept"]) == (
        "empty", {"period_locked": 1})  # fmt: skip
    assert bench.approve(run).status_code == 409 and bench.has("evidence_unapproved", item)


def test_a_message_stays_whole_when_one_attachment_must_stay(bench):
    mail = s.eml([("a.png", s.png(), "image/png"), ("t.csv", s.csv_file(), "text/csv")])
    bench.upload(data=mail, name="m.eml")
    everything = bench.ids("evidence_unapproved")
    with bench.db.owner_conn() as conn:
        child = conn.execute("SELECT id FROM evidence.items WHERE tenant_id = %s AND"
                             " parent_evidence_id IS NOT NULL LIMIT 1",
                             (bench.org.id,)).fetchone()[0]  # fmt: skip
    bench.period(evidence_unapproved=DAYS)
    _cite_decision(bench, child)
    run = bench.preview()
    assert counts(run, "evidence_unapproved")["kept"] == {"cited": 1, "family_kept": 2}
    assert run["status"] == "empty" and bench.ids("evidence_unapproved") == everything


def test_a_nested_message_goes_in_small_batches_from_the_leaves(bench, monkeypatch):
    limits(monkeypatch, batch_items=1)
    bench.upload(data=s.nested_eml(3), name="m.eml")
    total = len(bench.ids("evidence_unapproved"))
    assert total >= 3
    bench.period(evidence_unapproved=DAYS)
    run = bench.delete()
    assert (run["status"], run["batches"]) == ("done", total)
    assert bench.ids("evidence_unapproved") == set()
    with bench.db.owner_conn() as conn:
        left = conn.execute("SELECT count(*) FROM integration.imported_files WHERE tenant_id = %s"
                            " AND depth > 0", (bench.org.id,)).fetchone()  # fmt: skip
    assert left == (0,)


def test_a_message_the_run_limit_cuts_stays_whole(bench, monkeypatch):
    limits(monkeypatch, max_run_items=2)
    bench.upload(data=s.eml([("a.png", s.png(), "image/png"), ("t.csv", s.csv_file(), "text/csv")]),
                 name="m.eml")  # fmt: skip
    bench.period(evidence_unapproved=DAYS)
    run = bench.preview()
    assert run["status"] == "empty"
    assert counts(run, "evidence_unapproved")["not_examined"] == 1


def test_open_drafts_failed_jobs_savings_calls_and_latest_versions_stay(bench):
    kept = {
        "drafts_unapproved": [bench.seed("drafts_unapproved", status=x)
                              for x in ("requested", "generating")],
        "finished_jobs": [bench.seed("finished_jobs", status="dead")],
        "model_invocations": [bench.seed("model_invocations", procedure_id=uuid.uuid4())],
        "persona_versions": [],
    }  # fmt: skip
    queued = bench.seed("finished_jobs", status="queued", finished_at=None)
    persona = bench.person()
    gone = bench.seed("persona_versions", person_id=persona)
    bench.period(**EVERY)
    bench.preview()
    run = bench.status()["run"]
    assert counts(run, "drafts_unapproved")["kept"] == {"in_progress": 2}
    assert counts(run, "finished_jobs")["kept"] == {"failed_job": 1}
    assert counts(run, "model_invocations")["kept"] == {"used_in_savings": 1}
    assert counts(run, "persona_versions")["kept"] == {"latest_version": 1}
    with bench.db.owner_conn() as conn:  # مهمة معلقة لا يعرفها السجل: لا يأخذها العامل
        conn.execute("UPDATE audit.jobs SET run_at = now() + interval '1 day' WHERE id = %s",
                     (queued,))  # fmt: skip
    bench.approve(run)
    bench.work()
    assert all(bench.has(n, i) for n, found in kept.items() for i in found)
    assert bench.has("finished_jobs", queued)
    assert not bench.has("persona_versions", gone)
    assert set().union(*(c["kept"] for c in run["counts"].values())) <= set(KEPT)


def test_an_event_a_subscriber_has_not_reached_stays(bench):
    kind = next(iter(streams().values()))[0]
    first, second = (bench.seed("domain_events", event_type=kind) for _ in range(2))
    bench.seed("domain_events")
    bench.period(domain_events=DAYS)
    assert counts(bench.preview(), "domain_events")["kept"]["undelivered"] == 2
    with bench.db.owner_conn() as conn:
        for subscriber in (n for n, types in streams().items() if kind in types):
            conn.execute("INSERT INTO audit.event_cursors (tenant_id, subscriber, position,"
                         " updated_at) VALUES (%s, %s, (SELECT seq FROM audit.domain_events"
                         " WHERE id = %s), now())", (bench.org.id, subscriber, first))  # fmt: skip
    bench.delete()
    assert not bench.has("domain_events", first) and bench.has("domain_events", second)


def test_no_event_goes_when_the_subscribers_are_unknown(bench):
    item = bench.seed("domain_events")
    bench.seed("domain_events")
    bench.period(domain_events=DAYS)
    runs.configure(None)
    assert bench.preview()["status"] == "empty" and bench.has("domain_events", item)


def test_the_last_event_stays_so_no_number_is_used_twice(bench):
    bench.seed("domain_events")
    last = bench.seed("domain_events")
    bench.period(domain_events=DAYS)
    run = bench.delete()
    assert counts(run, "domain_events")["kept"] == {"last_event": 1}
    assert bench.ids("domain_events") == {last}


# --- المعاينة هي ما يُحذف ---


def test_a_changed_set_is_refused_at_the_approval(bench):
    bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    run = bench.preview()
    late = bench.seed("model_invocations")
    refused = bench.approve(run)
    assert refused.json()["detail"]["code"] == "preview_changed"
    bench.work()
    assert bench.has("model_invocations", late) and len(bench.ids("model_invocations")) == 2
    fresh = bench.preview()
    assert fresh["item_count"] == 2
    assert bench.approve(fresh | {"items_sha256": run["items_sha256"]}).status_code == 409


def test_what_expires_after_the_preview_is_not_deleted_with_it(bench):
    gone = bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    bench.approved()
    late = bench.seed("model_invocations")
    bench.work()
    assert bench.ids("model_invocations") == {late} and gone != late


def test_new_periods_stop_an_approved_deletion(bench):
    item = bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    bench.approved()
    bench.period(model_invocations=3650)
    bench.work()
    state = bench.status()["run"]
    assert (state["status"], state["stop_code"]) == ("stopped", "policy_changed")
    assert bench.has("model_invocations", item)


def test_new_periods_refuse_the_old_preview(bench):
    bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    run = bench.preview()
    bench.period(model_invocations=3650)
    assert bench.approve(run).json()["detail"]["code"] == "preview_changed"


def test_a_second_preview_replaces_the_first_and_waits_for_an_approved_one(bench):
    bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    first, second = bench.preview(), bench.preview()
    assert bench.approve(first).json()["detail"]["code"] == "not_awaiting"
    assert bench.approve(second).status_code == 200
    busy = bench.call(bench.admin, "POST", "/preview")
    assert (busy.status_code, busy.json()["detail"]["code"]) == (409, "run_in_progress")


def test_the_items_of_a_preview_are_listed_in_pages(bench):
    made = {str(bench.seed("model_invocations")) for _ in range(3)}
    bench.period(model_invocations=DAYS)
    run = bench.preview()
    path = f"/runs/{run['id']}/items"
    first = bench.call(bench.reviewer, "GET", path, params={"limit": 2}).json()["items"]
    rest = bench.call(bench.reviewer, "GET", path, params={"after": 2}).json()["items"]
    assert [i["position"] for i in first + rest] == [1, 2, 3]
    assert {i["item_id"] for i in first + rest} == made


# --- السقوط وعاملان ---


def test_a_crash_inside_a_batch_leaves_no_trace_and_the_retry_completes(bench, monkeypatch):
    limits(monkeypatch, batch_items=2)
    items = {bench.seed("model_invocations") for _ in range(5)}
    bench.period(model_invocations=DAYS)
    bench.approved()
    real, calls = store.record, []

    def crash(conn, tenant, actor, action, *args, **kw):
        if action == store.DELETED:
            calls.append(1)
            if len(calls) == 2:  # بعد الحذف وقبل حدثه
                raise RuntimeError("سقوط مصطنع")
        real(conn, tenant, actor, action, *args, **kw)

    monkeypatch.setattr(store, "record", crash)
    worker = bench.worker()
    worker.step()
    worker.step()
    worker.close()
    assert len(calls) == 2
    assert len(bench.ids("model_invocations") & items) == 3  # الدفعة الثانية تراجعت كلها
    assert bench.status()["run"]["deleted_count"] == 2
    assert len(bench.events(store.DELETED)) == 1 and bench.intact()
    with bench.db.owner_conn() as conn:
        conn.execute("UPDATE audit.jobs SET run_at = now() WHERE status = 'queued'")
    bench.work()
    assert bench.status()["run"]["status"] == "done"
    assert [e["remaining"] for e in bench.events(store.DELETED)] == [3, 1, 0]
    assert not bench.ids("model_invocations") & items and bench.intact()


def test_two_workers_delete_each_item_once(bench, other, monkeypatch):
    limits(monkeypatch, batch_items=2)
    for _ in range(12):
        bench.seed("model_invocations")
    others = {other.seed("model_invocations") for _ in range(3)}
    bench.period(model_invocations=DAYS)
    run = bench.approved()
    outcomes, gate = [], threading.Barrier(2)

    def go():
        gate.wait()
        with bench.db.app_conn() as conn:
            for _ in range(12):
                with tenant_scope(conn, bench.org.id):
                    outcomes.append(runs.delete_batch(conn, bench.org.id, uuid.UUID(run["id"]),
                                                      NOW))  # fmt: skip

    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    state = bench.status()["run"]
    assert (state["status"], state["deleted_count"], state["batches"]) == ("done", 12, 6)
    events = bench.events(store.DELETED)
    assert sum(e["counts"]["model_invocations"] for e in events) == 12 and len(events) == 6
    assert other.ids("model_invocations") == others and bench.intact()


def test_a_job_that_dies_ends_the_run(bench, monkeypatch):
    item = bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    bench.approved()
    monkeypatch.setattr(runs, "delete_batch", lambda *a: 1 / 0)
    with bench.db.owner_conn() as conn:
        conn.execute("UPDATE audit.jobs SET max_attempts = 1")
    bench.work()
    state = bench.status()["run"]
    assert (state["status"], state["stop_code"]) == ("stopped", "job_failed")
    assert bench.has("model_invocations", item)


def test_another_tenant_cannot_run_or_approve_this_deletion(bench, other):
    item = bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    run = bench.preview()
    assert other.approve(run).status_code == 409
    bench.approve(run)
    with other.db.app_scope(other.org.id) as conn:
        assert runs.delete_batch(conn, other.org.id, uuid.UUID(run["id"]), NOW) is False
    assert other.status()["run"] is None and bench.has("model_invocations", item)


# --- الملفات ---


def sweep(bench):
    return sweeper.sweep(bench.db.app, FileStore(bench.tmp / "files"), NOW)


def blobs(bench):
    folder = bench.tmp / "files" / str(bench.org.id)
    return {p.name for p in folder.rglob("*") if p.is_file()}


def test_a_file_goes_only_when_no_record_uses_it(bench):
    first = bench.seed("evidence_unapproved")
    kept = bench.seed("evidence_unapproved", status="approved")  # المحتوى نفسه
    bench.upload(data=s.csv_file(), name="t.csv")
    before = blobs(bench)
    bench.period(evidence_unapproved=DAYS)
    bench.delete()
    assert not bench.has("evidence_unapproved", first) and bench.has("evidence_unapproved", kept)
    assert blobs(bench) == before  # لا يُمحى ملف قبل أمر المشغّل
    waiting_now = bench.status()["files_waiting"]
    assert waiting_now == 2
    assert sweep(bench) == (1, 1) and sweep(bench) == (0, 0)
    assert len(before - blobs(bench)) == 1 and bench.status()["files_waiting"] == 0
    [event] = bench.events(store.FILES_REMOVED)
    assert event["removed"] == 1 and bench.intact()


def test_a_hold_and_a_new_upload_keep_the_file(bench):
    bench.seed("evidence_unapproved")
    bench.period(evidence_unapproved=DAYS)
    bench.delete()
    before = blobs(bench)
    hold = bench.hold()
    assert sweep(bench) == (0, 0) and blobs(bench) == before
    bench.call(bench.subject(Role.REVIEWER), "POST", f"/holds/{hold}/release",
               json={"reason_ar": "س"})  # fmt: skip
    bench.upload(NOW)
    assert sweep(bench) == (0, 1) and blobs(bench) == before


def test_the_sweep_command_prints_counts_only(bench, monkeypatch, capsys, request):
    bench.seed("evidence_unapproved")
    bench.period(evidence_unapproved=DAYS)
    bench.delete()
    db = bench.db.app
    values = {"HOST": db.host, "PORT": str(db.port), "NAME": db.dbname, "APP_USER": db.user,
              "APP_PASSWORD": db.password, "CONNECT_TIMEOUT_SECONDS": "5"}  # fmt: skip
    for name, value in values.items():
        monkeypatch.setenv(f"MANSATI_DB_{name}", value)
    assert cli.main([]) == 2
    monkeypatch.delenv("MANSATI_FILES_DIR", raising=False)
    assert cli.main(["sweep-files"]) == 1
    monkeypatch.setenv("MANSATI_FILES_DIR", str(bench.tmp / "files"))
    capsys.readouterr()
    assert cli.main(["sweep-files"]) == 0
    assert capsys.readouterr().out == "ملفات مُحيت: 1، وبقيت لأن لها سجلاً جديداً: 0\n"
    monkeypatch.setenv("MANSATI_DB_NAME", "mansati_missing")
    assert cli.main(["sweep-files"]) == 1
    out = capsys.readouterr().out
    assert "OperationalError" in out and db.password not in out
    request.getfixturevalue("without_retention_contracts")
    assert cli.main(["sweep-files"]) == 1


# --- قبل ضم العقد، والصلاحيات، والصندوق ---


def test_before_the_contract_is_merged_nothing_is_written_or_deleted(
    bench, retention_contracts, request  # noqa: F811
):  # fmt: skip
    item = bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    bench.approved()
    request.getfixturevalue("without_retention_contracts")
    calls = [("PUT", "/policy", {"periods": {}, "basis_ar": "x", "base_version": 1}),
             ("POST", "/holds", {"reason_ar": "x"}), ("POST", "/preview", None)]  # fmt: skip
    for method, path, body in calls:
        done = bench.call(bench.admin, method, path, json=body)
        assert done.json()["detail"]["code"] == "contract_pending"
    with pytest.raises(store.RetentionConflict), bench.db.app_scope(bench.org.id) as conn:
        runs.delete_batch(conn, bench.org.id, uuid.UUID(bench.status()["run"]["id"]), NOW)
    assert bench.has("model_invocations", item)


ZERO = str(uuid.UUID(int=1))
OPERATIONS = {
    ("GET", ""): (None, "read"),
    ("GET", f"/runs/{ZERO}/items"): (None, "read"),
    ("PUT", "/policy"): ({"periods": {}, "basis_ar": "س", "base_version": 9}, "manage"),
    ("POST", "/preview"): (None, "manage"),
    ("POST", "/policy/approve"): ({"version": 9, "content_sha256": "0" * 64}, "approve"),
    ("POST", f"/runs/{ZERO}/approve"): ({"items_sha256": "0" * 64}, "approve"),
    ("POST", f"/holds/{ZERO}/release"): ({"reason_ar": "س"}, "approve"),
    ("POST", "/holds"): ({"reason_ar": "س", "class": "finished_jobs"}, "hold"),
}
ALLOWED = {Role.SYSTEM_ADMIN: {"read", "manage", "hold"},
           Role.REVIEWER: {"read", "approve", "hold"}}  # fmt: skip


def test_roles_by_operation_by_scope(bench):
    for role in Role:
        for scope in (None, Scope(ScopeKind.CRITERION, "k"),
                      Scope(ScopeKind.DEPARTMENT, str(uuid.uuid4()))):  # fmt: skip
            grant = Grant(role) if scope is None else Grant(role, scope)
            who = Subject(uuid.uuid4(), bench.org.id, frozenset({grant}), LicenseState.ACTIVE)
            for (method, path), (body, need) in OPERATIONS.items():
                code = bench.call(who, method, path, json=body).status_code
                allowed = scope is None and need in ALLOWED.get(role, set())
                assert (code in (200, 409)) if allowed else code == 403, (role, scope, path, code)


def test_after_the_licence_expires_a_hold_works_and_new_deletions_do_not(bench):
    item = bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)

    bench.app.state.licensing.state = bench.licence.state = LicenseState.EXPIRED

    def expired(role):
        return Subject(uuid.uuid4(), bench.org.id, frozenset({Grant(role)}), LicenseState.EXPIRED)

    admin = expired(Role.SYSTEM_ADMIN)
    assert bench.call(admin, "GET").status_code == 200
    assert bench.call(admin, "POST", "/preview").status_code == 403
    assert bench.call(admin, "POST", "/holds", json={"reason_ar": "س"}).status_code == 200
    assert bench.has("model_invocations", item)


def test_the_inbox_shows_each_approval_to_the_one_who_may_give_it(bench):
    port = RetentionApprovals()
    assert waiting(bench.db, port, bench.reviewer, "runs") == ([], 0)
    draft = bench.save({"model_invocations": DAYS}).json()["draft"]
    [item], own = waiting(bench.db, port, bench.reviewer, "policies")
    assert own == 0 and item["draft"] == draft and "60" in item["text_ar"]
    assert waiting(bench.db, port, bench.admin, "policies")[0] == []
    bench.approve_policy(draft)
    assert waiting(bench.db, port, bench.reviewer, "policies") == ([], 0)
    bench.seed("model_invocations")
    both = Subject(uuid.uuid4(), bench.org.id,
                   frozenset({Grant(Role.SYSTEM_ADMIN), Grant(Role.REVIEWER)}),
                   LicenseState.ACTIVE)  # fmt: skip
    run = bench.call(both, "POST", "/preview").json()["run"]
    assert ids(waiting(bench.db, port, bench.reviewer, "runs")) == ({run["id"]}, 0)
    assert ids(waiting(bench.db, port, both, "runs")) == (set(), 1)
    bench.approve(run)
    assert waiting(bench.db, port, bench.reviewer, "runs") == ([], 0)


def test_events_carry_no_written_text(bench):
    bench.seed("model_invocations")
    bench.period(model_invocations=DAYS)
    bench.hold("finished_jobs")
    bench.delete()
    with bench.db.app_scope(bench.org.id) as conn:
        rows = conn.execute("SELECT action, details::text FROM audit.events"
                            " WHERE action LIKE 'retention.%%'").fetchall()  # fmt: skip
    assert {r[0] for r in rows} == {store.SAVED, store.APPROVED, store.HELD, store.PREVIEWED,
                                    store.RUN_APPROVED, store.DELETED}  # fmt: skip
    assert not [r for r in rows if "تجريبي" in r[1]]

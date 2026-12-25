"""T-104-cont على PostgreSQL حقيقي: فصل الأيدي في النشر بالخدمة والقاعدة (Q-260)، وحدث
``framework.published`` في الصندوق الصادر (Q-264)، والاستخراج من وثيقة عبر طابور المهام (Q-263)
(C3، C13، C9؛ DS-03.R027، DS-06.R002، DS-10.R003، DS-10.R004، DS-10.R027).

قبول المهمة: **ناشر غير المحرر**."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import psycopg
import pytest

from app.audit.events import EVENT_PAYLOAD_COLUMN
from app.framework.events import FrameworkPublished
from app.framework.service import (
    ExtractionUnavailable,
    FrameworkConflict,
    FrameworkInvalid,
)
from app.integration.api import FileRejected
from app.policy.api import Grant, PermissionDenied, Role, Subject
from app.shared.keyring import decrypt_json
from tests import framework_samples as f
from tests.integration.test_framework_pg import (
    T0,
    FakeExtractor,
    audits,
    docx,
    drain,
    orgs,  # noqa: F401
    run,
    service,
)
from tests.proposed_contracts import framework_cont  # noqa: F401


def admin(org, name):
    """مدير آخر في المستأجر نفسه، بمعرّف ثابت لاسمه."""
    return Subject(uuid.uuid5(org.id, name), org.id, frozenset({Grant(Role.SYSTEM_ADMIN)}),
                   org.admin().license_state)  # fmt: skip


def editors(database, org, fid, version_no):
    with database.app_scope(org.id) as conn:
        row = conn.execute("SELECT editors FROM framework.versions WHERE framework_id = %s"
                           " AND version_no = %s", (fid, version_no)).fetchone()  # fmt: skip
    return set(row[0])


def published_events(database, org):
    with database.app_scope(org.id) as conn:
        rows = conn.execute(
            "SELECT id, aggregate_type, aggregate_id, actor_type, actor_id, payload_enc"
            " FROM audit.domain_events WHERE event_type = 'framework.published' ORDER BY seq"
        ).fetchall()
        return [(r[1:5], decrypt_json(conn, org.id, EVENT_PAYLOAD_COLUMN, r[0], r[5]))
                for r in rows]  # fmt: skip


def imported(database, svc, org, rows=None):
    out = run(database, svc.import_xlsx, org.admin(), f.xlsx(rows), "fw.xlsx")
    return uuid.UUID(out["framework_id"])


# --- فصل الأيدي (Q-260) ---


def test_publisher_is_not_the_editor(database, tmp_path, orgs, framework_cont):  # noqa: F811
    """قبول T-104-cont: من استورد النسخة لا ينشرها، وينشرها غيره؛ والرفض مُدقَّق."""
    a, _ = orgs
    svc = service(tmp_path)
    fid = imported(database, svc, a)
    with pytest.raises(FrameworkConflict) as info:
        run(database, svc.publish, a.admin(), fid, 1, "10.0.0.9")
    assert info.value.code == "separation_of_duties"
    assert info.value.message.startswith("لا ينشر النسخة من حرّرها أو استوردها")
    ((outcome, details),) = audits(database, a, "framework.publish_rejected")
    assert outcome == "failure"
    assert details == {"version_no": 1, "code": "separation_of_duties"}
    assert run(database, svc.version, a.admin(), fid, 1)["version"]["status"] == "draft"
    published = run(database, svc.publish, f.publisher(a), fid, 1)
    assert published["status"] == "published"
    assert published["published_by"] == str(f.publisher(a).user_id)


def test_every_editing_hand_is_barred_from_publishing(database, tmp_path, orgs):  # noqa: F811
    a, _ = orgs
    svc = service(tmp_path, FakeExtractor())
    creator, adder, rubric, reviewer = (admin(a, n) for n in ("c", "add", "rub", "rev"))
    fid = uuid.UUID(run(database, svc.create, creator, "HANDS", "custom", "أيدٍ")["framework"]["id"])
    run(database, svc.add_node, adder, fid,
        {"code": "1", "title_ar": "محور", "kind": "محور", "weight": 100})  # fmt: skip
    node = run(database, svc.add_node, creator, fid, {"code": "1.1", "title_ar": "معيار",
                                                      "kind": "معيار", "parent_code": "1",
                                                      "weight": 100})  # fmt: skip
    run(database, svc.update_node, adder, uuid.UUID(node["id"]), {"title_ar": "معيار معدّل"})
    run(database, svc.set_rubric, rubric, fid, {})
    assert editors(database, a, fid, 1) == {creator.user_id, adder.user_id, rubric.user_id}
    for hand in (creator, adder, rubric):
        with pytest.raises(FrameworkConflict) as info:
            run(database, svc.publish, hand, fid, 1)
        assert info.value.code == "separation_of_duties"
    run(database, svc.publish, reviewer, fid, 1)
    # نسخة جديدة: من فتحها محرر لها، ومن قبل بنداً مقترحاً كذلك، ومن حذف بنداً كذلك
    run(database, svc.new_version, adder, fid)
    assert editors(database, a, fid, 2) == {adder.user_id}
    run(database, svc.delete_node, rubric, uuid.UUID(next(
        n["id"] for n in run(database, svc.version, a.admin(), fid, 2)["nodes"]
        if n["code"] == "1.1")))  # fmt: skip
    assert editors(database, a, fid, 2) == {adder.user_id, rubric.user_id}
    with pytest.raises(FrameworkConflict):
        run(database, svc.publish, rubric, fid, 2)
    # القائمة لكل نسخة: منشئ النسخة الأولى لم يحرر الثانية فينشرها
    assert run(database, svc.publish, creator, fid, 2)["status"] == "published"


def test_review_of_a_model_proposal_counts_as_editing(database, tmp_path, orgs):  # noqa: F811
    """قبول البند المقترح بـ ``framework.manage`` (Q-260) تحرير: المراجع لا ينشر ما قبله."""
    a, _ = orgs
    svc = service(tmp_path, FakeExtractor())
    requester, reviewer, publisher = (admin(a, n) for n in ("req", "rv", "pub"))
    fid = uuid.UUID(
        run(database, svc.create, requester, "REV", "award", "جائزة")["framework"]["id"]
    )
    run(database, svc.extract_document, requester, fid, docx(["المحور"]), "d.docx")
    assert drain(database, a, svc) == ["succeeded"]
    doc = run(database, svc.version, a.admin(), fid, 1)
    by = {n["code"]: n["id"] for n in doc["nodes"]}
    run(database, svc.update_node, reviewer, uuid.UUID(by["1.2"]), {"weight": "40"})
    for node_id in by.values():
        run(database, svc.review_node, reviewer, uuid.UUID(node_id))
    assert editors(database, a, fid, 1) == {requester.user_id, reviewer.user_id}
    for hand in (requester, reviewer):
        with pytest.raises(FrameworkConflict):
            run(database, svc.publish, hand, fid, 1)
    assert run(database, svc.publish, publisher, fid, 1)["status"] == "published"


def test_database_backs_separation_of_duties(database, tmp_path, orgs):  # noqa: F811
    """ولو تجاوز الكود فحصه: القيد يرفض نشر المحرر، والمحفز يرفض إنقاص قائمة المحررين."""
    a, _ = orgs
    svc = service(tmp_path)
    fid = imported(database, svc, a)
    publish_sql = ("UPDATE framework.versions SET status = 'published', published_by = %s,"
                   " published_at = now(), content_sha256 = repeat('a', 64)"
                   " WHERE framework_id = %s")  # fmt: skip
    with database.app_scope(a.id) as conn, pytest.raises(psycopg.errors.CheckViolation) as info:
        conn.execute(publish_sql, (a.admin_id, fid))
    assert info.value.diag.constraint_name == "versions_publisher_not_editor"
    with database.app_scope(a.id) as conn, pytest.raises(psycopg.errors.CheckViolation) as info:
        conn.execute("UPDATE framework.versions SET editors = '{}' WHERE framework_id = %s",
                     (fid,))  # fmt: skip
    assert info.value.diag.constraint_name in ("versions_editors_grow",
                                               "versions_draft_lists_creator")  # fmt: skip
    with database.app_scope(a.id) as conn:  # غير المحرر تقبله القاعدة
        conn.execute(publish_sql, (uuid.uuid4(), fid))


# --- حدث framework.published (Q-264) ---


def test_publish_writes_the_outbox_event_for_c24(database, tmp_path, orgs):  # noqa: F811
    a, b = orgs
    svc = service(tmp_path)
    fid = imported(database, svc, a)
    with pytest.raises(FrameworkConflict):
        run(database, svc.publish, a.admin(), fid, 1)
    assert published_events(database, a) == []  # الرفض لا يكتب حدثاً
    first = run(database, svc.publish, f.publisher(a), fid, 1)
    run(database, svc.new_version, a.admin(), fid)
    second = run(database, svc.publish, f.publisher(a), fid, 2)
    (head1, p1), (head2, p2) = published_events(database, a)
    assert head1 == ("framework", str(fid), "user", str(f.publisher(a).user_id))
    assert p1 == {"framework_id": str(fid), "framework_code": "ADGPEM-SYN",
                  "framework_type": "award", "version_id": first["id"], "version_no": 1,
                  "previous_version_no": None, "content_sha256": first["content_sha256"],
                  "nodes": 40}  # fmt: skip
    assert (p2["version_no"], p2["previous_version_no"]) == (2, 1)
    assert p2["content_sha256"] == second["content_sha256"] == first["content_sha256"]
    FrameworkPublished.model_validate(p2)
    assert published_events(database, b) == []  # العزل بين المستأجرين


# --- الاستخراج عبر طابور المهام (Q-263) ---


def test_extraction_runs_as_a_job_and_needs_human_review(database, tmp_path, orgs,  # noqa: F811
                                                        framework_cont):  # noqa: F811  # fmt: skip
    a, _ = orgs
    fake = FakeExtractor()
    svc = service(tmp_path, fake)
    fid = uuid.UUID(
        run(database, svc.create, a.admin(), "DOC", "award", "جائزة")["framework"]["id"]
    )
    out = run(database, svc.extract_document, a.admin(), fid,
              docx(["المحور المستخرج", "معيار مستخرج"]), "دليل.docx", "confidential",
              "10.0.0.7")  # fmt: skip
    assert out["status"] == "queued" and out["llm_assisted"] is True
    assert fake.calls == []  # لا استدعاء نموذج داخل الطلب
    assert run(database, svc.version, a.admin(), fid, 1)["nodes"] == []
    ((_, queued),) = audits(database, a, "framework.extraction_queued")
    assert queued == {"file_id": out["file_id"], "job_id": out["job_id"],
                      "classification": "confidential"}  # fmt: skip
    assert drain(database, a, svc) == ["succeeded"]
    assert fake.calls[0][0] == "المحور المستخرج\nمعيار مستخرج"
    assert fake.calls[0][1:] == ("award", "confidential", a.id)
    assert callable(fake.heartbeats[0])  # نبض الإيجار قبل استدعاء النموذج (Q-70)
    doc = run(database, svc.version, a.admin(), fid, 1)
    assert doc["version"]["llm_assisted"] is True and doc["version"]["origin"] == "document"
    assert doc["version"]["source_file_id"] == out["file_id"]
    assert all(n["llm_assisted"] and n["review_status"] == "pending" for n in doc["nodes"])
    # النموذج اقترح وزناً لبند وترك أخاه بلا وزن: خلط يُرفض، لا صفر مخترع (T-105-cont2)
    assert {e["code"] for e in doc["publish_issues"]} == {"weights_mixed", "review_pending"}
    ((_, details),) = audits(database, a, "framework.extracted")
    assert details["job_id"] == out["job_id"] and details["nodes"] == 3
    assert details["invocation_id"]
    with pytest.raises(FrameworkInvalid):  # لا قبول آلي: لا نشر قبل المراجعة البشرية
        run(database, svc.publish, f.publisher(a), fid, 1)
    assert drain(database, a, svc) == []  # لا مهمة مكررة


def test_extraction_outcomes(database, tmp_path, orgs, framework_cont):  # noqa: F811
    a, _ = orgs

    def framework(svc, code):
        created = run(database, svc.create, a.admin(), code, "methodology", "منهجية")
        return uuid.UUID(created["framework"]["id"])

    pending = service(tmp_path, FakeExtractor(status="pending"))
    fid = framework(pending, "OUT")
    run(database, pending.extract_document, a.admin(), fid, docx(["x"]), "d.docx")
    assert drain(database, a, pending) == ["succeeded"]  # معلق: مهمة لاحقة تنتظر النموذج (A8)
    cases = [
        (FakeExtractor(status="refused", code="no_eligible_adapter"), "no_eligible_adapter", 0),
        (FakeExtractor(text="ليس JSON"), "invalid_proposal", 1),
        (FakeExtractor(text='{"nodes": [{"code": "1", "kind": "x", "title_ar": "أ"}, 5]}'),
         "invalid_proposal", 2),
    ]  # fmt: skip
    for extractor, code, errors in cases:
        svc = service(tmp_path, extractor)
        assert drain(database, a, svc) == ["succeeded"]  # نتيجة نهائية لا تُعاد
        details = audits(database, a, "framework.extraction_failed")[-1][1]
        assert (details["code"], details["errors"]) == (code, errors)
        run(database, svc.extract_document, a.admin(), fid, docx(["x"]), "d.docx")
    with database.app_scope(a.id) as conn:
        assert conn.execute("SELECT count(*) FROM framework.nodes n JOIN framework.versions v"
                            " ON v.id = n.version_id WHERE v.framework_id = %s",
                            (fid,)).fetchone()[0] == 0  # fmt: skip
    # حرّر إنسان المسودة بعد الإدراج: الاستخراج لا يمحو تحريره
    ok = service(tmp_path, FakeExtractor())
    run(database, ok.add_node, a.admin(), fid,
        {"code": "9", "title_ar": "بند بشري", "kind": "محور", "weight": 100})  # fmt: skip
    assert drain(database, a, ok) == ["succeeded"]
    assert audits(database, a, "framework.extraction_failed")[-1][1]["code"] == "draft_not_empty"
    assert [n["code"] for n in run(database, ok.version, a.admin(), fid, 1)["nodes"]] == ["9"]
    # العامل بلا خدمة مهيأة: المهمة تُعاد ولا تضيع
    other = framework(ok, "OUT2")
    run(database, ok.extract_document, a.admin(), other, docx(["x"]), "d.docx")
    from app.audit.jobs import REGISTRY, JobRunner, JobSettings
    from app.audit.jobs.queue import Claim
    from app.framework.jobs import JOB_TYPE
    from tests.licensing_helpers import StaticLicence

    runner = JobRunner(REGISTRY, JobSettings.from_defaults(), worker_id="t104c",
                       licensing=StaticLicence())  # fmt: skip
    with database.app_conn() as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(a.id),))
            (job_id, token), = conn.execute(
                "UPDATE audit.jobs SET status = 'running', attempts = attempts + 1,"
                " claim_token = gen_random_uuid(), lease_until = now() + interval '5 minutes'"
                " WHERE tenant_id = %s AND job_type = %s AND status = 'queued'"
                " RETURNING id, claim_token", (a.id, JOB_TYPE)).fetchall()  # fmt: skip
        from datetime import UTC, datetime

        result = runner.execute(conn, Claim(a.id, job_id, token, datetime.now(UTC)))
    assert result.outcome == "retry"
    without = service(tmp_path, None)
    with pytest.raises(ExtractionUnavailable):
        run(database, without.run_extraction, a.id, _payload(database, a, job_id),
            job_id=job_id)  # fmt: skip


def _jobs(database, org):
    with database.app_scope(org.id) as conn:
        return conn.execute("SELECT id, status, run_at FROM audit.jobs"
                            " WHERE job_type = 'framework.extract_document'"
                            " ORDER BY run_at, created_at").fetchall()  # fmt: skip


def _state(database, svc, org, fid):
    return run(database, svc.get, org.admin(), fid)["extraction"]


def _framework(database, svc, org, code):
    made = run(database, svc.create, org.admin(), code, "custom", "إطار")
    return uuid.UUID(made["framework"]["id"])


def test_a_long_outage_keeps_one_extraction_waiting_then_finishes_it(
    database, tmp_path, orgs, framework_cont  # noqa: F811
):  # fmt: skip
    """T-214-cont (A8): انتظار أطول من حد المحاولات، بلا ضياع ولا تكرار ولا نسخ للنص."""
    a, b = orgs
    down = FakeExtractor(status="pending")
    svc = service(tmp_path, down)
    fid = _framework(database, svc, a, "WAIT")
    assert _state(database, svc, a, fid) is None
    out = run(database, svc.extract_document, a.admin(), fid, docx(["نص سري للوثيقة"]), "d.docx")
    assert _state(database, svc, a, fid)["status"] == "queued"
    for n in range(1, 8):  # حد المحاولات خمس
        assert drain(database, a, svc) == ["succeeded"]
        [later] = [j for j in _jobs(database, a) if j[1] == "queued"]
        assert later[2] == T0 + timedelta(seconds=300) and len(down.calls) == n
        payload = _payload(database, a, later[0])
        assert payload.text is None and str(payload.extraction_id) == out["job_id"]
    shown = _state(database, svc, a, fid)
    assert shown["status"] == "waiting" and "ينتظر النموذج" in shown["message_ar"]
    assert shown["job_id"] == out["job_id"]
    assert datetime.fromisoformat(shown["retry_at"]) == later[2]
    with database.owner_conn() as conn:  # النص مشفر، وصف واحد
        [(blob,)] = conn.execute("SELECT text_enc FROM framework.extractions WHERE tenant_id = %s",
                                 (a.id,)).fetchall()  # fmt: skip
        assert "نص سري".encode() not in bytes(blob)
    with database.app_scope(b.id) as conn:
        assert conn.execute("SELECT count(*) FROM framework.extractions").fetchone() == (0,)
    assert audits(database, a, "framework.extraction_failed") == []

    svc.extractor = back = FakeExtractor()
    assert drain(database, a, svc) == ["succeeded"]
    assert back.calls[0][0] == down.calls[0][0] == "نص سري للوثيقة"
    assert _state(database, svc, a, fid)["status"] == "extracted"
    ((_, details),) = audits(database, a, "framework.extracted")
    assert details["job_id"] == out["job_id"] and details["nodes"] == 3
    with database.app_scope(a.id) as conn:
        kept = conn.execute("SELECT count(text_enc) FROM framework.extractions").fetchone()
    assert kept == (0,) and drain(database, a, svc) == []


def test_a_waiting_extraction_is_cancelled_by_a_new_file_or_by_hand(
    database, tmp_path, orgs, framework_cont  # noqa: F811
):  # fmt: skip
    a, _ = orgs
    svc = service(tmp_path, FakeExtractor(status="pending"))
    fid = _framework(database, svc, a, "CAN")
    first = run(database, svc.extract_document, a.admin(), fid, docx(["أ"]), "a.docx")
    drain(database, a, svc)
    second = run(database, svc.extract_document, a.admin(), fid, docx(["ب"]), "b.docx")
    [(outcome, details)] = audits(database, a, "framework.extraction_failed")
    assert (outcome, details["code"], details["job_id"]) == (
        "failure", "superseded", first["job_id"])  # fmt: skip
    assert drain(database, a, svc) == ["succeeded", "succeeded"]
    assert [c[0] for c in svc.extractor.calls] == ["أ", "ب"]  # الملغى لا يعود إلى النموذج
    run(database, svc.add_node, a.admin(), fid,
        {"code": "9", "title_ar": "بند بشري", "kind": "محور", "weight": 100})  # fmt: skip
    svc.extractor = back = FakeExtractor()
    assert drain(database, a, svc) == ["succeeded"] and back.calls == []
    state = _state(database, svc, a, fid)
    assert (state["status"], state["code"], state["job_id"]) == (
        "failed", "draft_not_empty", second["job_id"])  # fmt: skip
    assert len(audits(database, a, "framework.extraction_failed")) == 2


def test_a_file_that_replaces_another_while_the_model_works_wins(
    database, tmp_path, orgs, framework_cont  # noqa: F811
):  # fmt: skip
    a, _ = orgs
    svc = service(tmp_path)
    fid = _framework(database, svc, a, "RACE")

    class Slow(FakeExtractor):
        def propose(self, *args, **kwargs):
            if not self.calls:
                run(database, svc.extract_document, a.admin(), fid, docx(["ب"]), "b.docx")
            return super().propose(*args, **kwargs)

    svc.extractor = Slow()
    run(database, svc.extract_document, a.admin(), fid, docx(["أ"]), "a.docx")
    assert drain(database, a, svc) == ["succeeded"]
    assert audits(database, a, "framework.extracted") == []  # نتيجة الأول لا تُكتب
    assert drain(database, a, svc) == ["succeeded"]
    ((_, details),) = audits(database, a, "framework.extracted")
    assert details["job_id"] == _state(database, svc, a, fid)["job_id"]


def test_a_job_queued_before_the_table_existed_still_runs(
    database, tmp_path, orgs, framework_cont  # noqa: F811
):  # fmt: skip
    a, _ = orgs
    svc = service(tmp_path, FakeExtractor(status="pending"))
    fid = _framework(database, svc, a, "OLD")
    out = run(database, svc.extract_document, a.admin(), fid, docx(["أ"]), "a.docx")
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM framework.extractions WHERE tenant_id = %s", (a.id,))
    assert drain(database, a, svc) == ["succeeded"]
    assert _state(database, svc, a, fid)["job_id"] == out["job_id"]
    svc.extractor = FakeExtractor()
    assert drain(database, a, svc) == ["succeeded"]
    assert _state(database, svc, a, fid)["status"] == "extracted"


def test_a_dead_extraction_job_is_audited_as_failed(database, tmp_path, orgs, framework_cont):  # noqa: F811
    """T-118: المهمة تموت بلا خدمة، ويبقى للطالب حدث نتيجة لا طلب بلا نهاية."""
    a, _ = orgs

    class Broken:
        def propose(self, *args, **kwargs):
            raise RuntimeError("sensitive-detail")

    svc = service(tmp_path, Broken())
    created = run(database, svc.create, a.admin(), "DEAD", "methodology", "منهجية")
    fid = uuid.UUID(created["framework"]["id"])
    out = run(database, svc.extract_document, a.admin(), fid, docx(["x"]), "d.docx")
    with database.app_scope(a.id) as conn:
        conn.execute(
            "UPDATE audit.jobs SET attempts = max_attempts - 1 WHERE id = %s", (out["job_id"],)
        )
    assert drain(database, a, svc) == ["dead"]
    outcome, details = audits(database, a, "framework.extraction_failed")[-1]
    assert details["code"] == "job_failed" and details["job_id"] == out["job_id"]
    assert outcome == "failure" and "sensitive-detail" not in str(details)


def _payload(database, org, job_id):
    from app.audit.jobs import REGISTRY
    from app.shared.keyring import JOB_PAYLOAD_COLUMN

    with database.app_scope(org.id) as conn:
        blob = conn.execute("SELECT payload_enc, job_type FROM audit.jobs WHERE id = %s",
                            (job_id,)).fetchone()  # fmt: skip
        data = decrypt_json(conn, org.id, JOB_PAYLOAD_COLUMN, job_id, blob[0])
    return REGISTRY.get(blob[1]).validate(data)


def test_extraction_request_refusals(database, tmp_path, orgs):  # noqa: F811
    a, _ = orgs
    svc = service(tmp_path, FakeExtractor())
    fid = uuid.UUID(run(database, svc.create, a.admin(), "REQ", "custom", "طلب")["framework"]["id"])
    unwired = service(tmp_path, FakeExtractor(), queue=None)
    with pytest.raises(ExtractionUnavailable):
        run(database, unwired.extract_document, a.admin(), fid, docx(["x"]), "d.docx")
    with pytest.raises(FileRejected) as rejected:
        run(database, svc.extract_document, a.admin(), fid, f.xlsx(), "x.xlsx")
    assert rejected.value.code == "unsupported_type"
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.extract_document, a.admin(), fid, docx(["x"]), "d.docx", "secretish")
    assert info.value.errors[0]["code"] == "invalid_classification"
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.extract_document, a.admin(), fid, docx([" "]), "d.docx")
    assert info.value.errors[0]["code"] == "empty_document"
    from app.framework.service import FrameworkService, FrameworkSettings

    tiny = FrameworkService(svc.files, FrameworkSettings(8, 10, 5, 10), svc.extractor,
                            queue=svc.queue)  # fmt: skip
    with pytest.raises(FrameworkInvalid) as info:
        run(database, tiny.extract_document, a.admin(), fid, docx(["نص طويل جداً"]), "d.docx")
    assert info.value.errors[0]["code"] == "document_too_long"
    reader = Subject(uuid.uuid4(), a.id, frozenset({Grant(Role.REVIEWER)}),
                     a.admin().license_state)  # fmt: skip
    with pytest.raises(PermissionDenied):
        run(database, svc.extract_document, reader, fid, docx(["x"]), "d.docx")
    run(database, svc.add_node, a.admin(), fid,
        {"code": "1", "title_ar": "محور", "kind": "محور", "weight": 100})  # fmt: skip
    with pytest.raises(FrameworkConflict) as conflict:
        run(database, svc.extract_document, a.admin(), fid, docx(["x"]), "d.docx")
    assert conflict.value.code == "draft_not_empty"
    with database.app_scope(a.id) as conn:  # لم يُدرج شيء
        assert conn.execute("SELECT count(*) FROM audit.jobs WHERE job_type ="
                            " 'framework.extract_document'").fetchone()[0] == 0  # fmt: skip

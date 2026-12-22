# ruff: noqa: F811 - تجهيزات pytest مستوردة من test_evidence_pg و proposed_contracts
"""T-106-cont على PostgreSQL حقيقي: بقاء الأدلة مع نسخة الإطار التالية بحدث ``framework.published``
(Q-275)، وربط دليل قائم بمعيار آخر (Q-276)، وفك القفل وقفل الدليل بلا تاريخ (Q-277)، وفرض القاعدة
نفسها (C4، C24؛ DS-06.R007)."""

from __future__ import annotations

import uuid
from datetime import timedelta

import psycopg
import pytest

from app.audit.events import EVENTS, EventBus, EventRegistry, EventSettings, dispatch_in
from app.audit.jobs import JobWorker, Registry
from app.evidence import carry
from app.evidence.api import EvidenceConflict, EvidenceInvalid, EvidenceNotFound, install_carry
from app.framework.api import (
    PUBLISHED_EVENT,
    FrameworkPublished,
    FrameworkService,
    FrameworkSettings,
    published,
)
from app.policy.api import PermissionDenied, Role
from app.shared.contracts import validate
from tests import file_samples as s
from tests import framework_samples as f
from tests.evidence_helpers import KEY, OTHER_KEY, T0, audits, files, person
from tests.integration.test_events_pg import JOBS, LICENCE, RETRY, drain
from tests.integration.test_evidence_pg import (
    approved,
    node,
    run,
    upload,
    world,  # noqa: F401 - مثبّت
)
from tests.proposed_contracts import evidence_cont, evidence_cont_absent  # noqa: F401

NODES, REQS = "البنود", "متطلبات الأدلة"


@pytest.fixture
def relay(database):
    """يوصل الأحداث المعلقة بمشترك النقل كما يفعل العامل، بسجل أحداث خاص بالاختبار."""
    events, jobs = EventRegistry(), Registry()
    events.define(PUBLISHED_EVENT, FrameworkPublished)
    events.subscribe(carry.SUBSCRIBER, [PUBLISHED_EVENT], carry.on_published)
    bus = EventBus(events, EventSettings(deliver_batch=100, dispatch_batch=100, **RETRY))
    bus.install(jobs)

    def deliver():
        worker = JobWorker(database.app_conn, jobs, JOBS, licensing=LICENCE, worker_id="w-carry",
                           clock=lambda: T0, pre_steps=[dispatch_in(bus, jobs, JOBS)])  # fmt: skip
        drain(worker)

    return deliver


def edited(rows, edits, drop=()):
    """صفوف الملف بعد تعديل خلايا: ``{(الورقة، الرمز): {رقم العمود: قيمة}}`` وحذف رموز."""
    out = {name: [list(r) for r in sheet if r[0] not in drop] for name, sheet in rows.items()}
    for (sheet, code), cells in edits.items():
        row = next(r for r in out[sheet] if r[0] == code)
        for i, value in cells.items():
            row[i] = value
    return out


NEXT = edited(
    f.abu_dhabi_rows(),
    {
        (NODES, "1.1.2"): {1: "عنوان معدل"},
        (NODES, "1.2.2"): {5: "100"},
        (REQS, "1.3.1"): {1: "متطلب أُعيدت صياغته"},
        (NODES, "1.4.1"): {4: "1.5", 5: "20"},
        (NODES, "1.4.2"): {5: "100"},
        (NODES, "1.5.1"): {5: "40"},
        (NODES, "1.5.2"): {5: "40"},
    },
    drop=("1.2.1",),
)
"""النسخة الثانية: 1.1.1 كما هو، و 1.1.2 تغير عنوانه، و 1.2.1 حُذف، ومتطلب 1.3.1 أُعيدت صياغته،
و 1.4.1 انتقل إلى المعيار 1.5."""


def publish_next(database, world, tmp_path, rows=NEXT):
    """مسودة من الملف ثم نشرها بمدير آخر؛ يعيد بنود النسخة الجديدة بالرمز."""
    org = world["org"]
    svc = FrameworkService(files(tmp_path), FrameworkSettings.from_defaults(), clock=lambda: T0)
    out = run(database, svc.import_xlsx, org.admin(), f.xlsx(rows), "fw2.xlsx")
    assert out["framework_id"] == str(world["framework_id"])
    with database.app_scope(org.id) as conn:
        number = conn.execute(
            "SELECT max(version_no) FROM framework.versions WHERE framework_id = %s",
            (world["framework_id"],),
        ).fetchone()[0]
    run(database, svc.publish, f.publisher(org), world["framework_id"], number)
    with database.app_scope(org.id) as conn:
        return {n.code: n for n in published(conn, world["framework_id"])}


def reader(world, role=Role.REVIEWER, scope="tenant"):
    return person(world["org"], role, scope)


def fetch(database, world, item):
    return run(database, world["svc"].get, reader(world), item)


def seed(database, world):
    """دليل معتمد لكل بند يتغير مصيره، بمتطلبه."""
    out = {}
    for code in ("1.1.1", "1.1.2", "1.2.1", "1.3.1", "1.4.1"):
        reqs = node(world, code).requirements
        fields = {"requirement_id": str(reqs[0].id)} if reqs else {}
        out[code] = approved(database, world, code=code, evidence_date="2025-03-01", **fields)
    return out


# --- Q-275: بقاء الأدلة مع نسخة الإطار التالية ---


def test_evidence_stays_with_the_next_framework_version(
    database, world, tmp_path, relay, evidence_cont
):
    """القبول: الدليل يبقى مع نسخة الإطار التالية بالرمز، والمتغير والمحذوف موسومان للمراجعة."""
    svc, owner = world["svc"], reader(world, Role.CRITERION_OWNER)
    items = seed(database, world)
    contributor = reader(world, Role.EVIDENCE_CONTRIBUTOR)
    draft = uuid.UUID(upload(database, world, s.png(), "d.png", code="1.1.1")["id"])
    rejected = uuid.UUID(upload(database, world, s.png(), "r.png", code="1.1.1")["id"])
    run(database, svc.submit, contributor, rejected)
    run(database, svc.reject, reader(world), rejected, "ناقص")
    before = {c: fetch(database, world, i) for c, i in items.items()}
    nodes = publish_next(database, world, tmp_path)
    relay()
    after = {c: fetch(database, world, i) for c, i in items.items()}

    same = after["1.1.1"]["evidence"]
    assert same["subcriterion_id"] == str(nodes["1.1.1"].id)
    assert same["requirement_id"] == str(nodes["1.1.1"].requirements[0].id)
    assert after["1.1.1"]["review"] == [] and after["1.1.1"]["counted"]
    for code in items:  # القرار البشري والمحتوى كما كانا
        for field in ("status", "decided_by", "decided_at", "file", "evidence_date", "title_ar"):
            assert after[code]["evidence"][field] == before[code]["evidence"][field]
        validate("evidence-item", after[code]["evidence"])

    assert after["1.1.2"]["evidence"]["subcriterion_id"] == str(nodes["1.1.2"].id)
    assert after["1.1.2"]["review"] == [
        {"reason": "changed", "changed_fields": ["title_ar"], "from_version_no": 1,
         "to_version_no": 2}
    ]  # fmt: skip
    reworded = after["1.3.1"]
    assert reworded["evidence"]["subcriterion_id"] == str(nodes["1.3.1"].id)
    # أُعيدت صياغة متطلبه الوحيد: ينتقل إليه، ولا يُحتسب حتى يؤكده إنسان (Q-298)
    assert reworded["evidence"]["requirement_id"] == str(nodes["1.3.1"].requirements[0].id)
    assert reworded["suspended"] and not reworded["counted"]
    assert reworded["review"][0]["changed_fields"] == ["evidence"]
    for code, reason in (("1.2.1", "removed"), ("1.4.1", "moved")):
        assert after[code]["review"][0]["reason"] == reason
        assert after[code]["evidence"]["subcriterion_id"] == str(node(world, code).id)
    assert fetch(database, world, draft)["evidence"]["subcriterion_id"] == str(nodes["1.1.1"].id)
    assert fetch(database, world, rejected)["evidence"]["subcriterion_id"] == str(
        node(world, "1.1.1").id
    )

    ready = run(database, svc.readiness, owner, world["framework_id"])
    by_code = {n["code"]: n for n in ready["nodes"]}
    assert ready["version_no"] == 2 and by_code["1.1.1"]["requirements"][0]["approved"] == 1
    assert by_code["1.1.1"]["ready"] and not by_code["1.3.1"]["ready"]
    assert [by_code[c]["needs_review"] for c in ("1.1.1", "1.1.2", "1.3.1")] == [0, 1, 1]
    assert ready["detached_evidence"] == 2
    flagged = run(database, svc.list_items, reader(world), {"needs_review": "1"})
    assert {e["evidence"]["id"] for e in flagged["items"]} == {
        str(items[c]) for c in ("1.1.2", "1.2.1", "1.3.1", "1.4.1")
    }
    [(outcome, details, _)] = audits(database, world["org"], "evidence.carried")
    counts = {k: details[k] for k in carry.OUTCOMES}
    assert outcome == "success"
    assert counts == {"carried": 2, "changed": 2, "removed": 1, "moved": 1}
    assert details["suspended"] == 2
    assert details["suspended_by_criterion"] == {KEY: 1, "ADGPEM-SYN:1.3": 1}


def test_redelivery_and_later_versions_neither_repeat_nor_skip(
    database, world, tmp_path, relay, evidence_cont
):
    """نسختان قبل التوصيل: يقارن الدليل بنسخته هو لا بالسابقة، والحذف لا يُسجل مرتين."""
    items = seed(database, world)
    publish_next(database, world, tmp_path)
    third = publish_next(database, world, tmp_path)
    relay()
    got = fetch(database, world, items["1.1.2"])
    assert got["evidence"]["subcriterion_id"] == str(third["1.1.2"].id)
    assert [(r["from_version_no"], r["to_version_no"]) for r in got["review"]] == [(1, 3)]
    assert len(audits(database, world["org"], "evidence.carried")) == 1
    relay()
    fourth = publish_next(database, world, tmp_path)
    relay()
    got = fetch(database, world, items["1.1.2"])
    assert got["evidence"]["subcriterion_id"] == str(fourth["1.1.2"].id)
    assert len(got["review"]) == 1  # الرابعة كالثالثة فلا علم جديد، والقديم باقٍ حتى يؤكَّد
    assert len(fetch(database, world, items["1.2.1"])["review"]) == 1
    back = publish_next(database, world, tmp_path, f.abu_dhabi_rows())  # عاد البند 1.2.1
    relay()
    got = fetch(database, world, items["1.2.1"])
    assert got["evidence"]["subcriterion_id"] == str(back["1.2.1"].id)
    assert [r["reason"] for r in got["review"]] == ["removed"]  # وعلمه باقٍ حتى يؤكده إنسان


def test_carry_is_per_tenant_and_ignores_locks(database, world, tmp_path, relay, evidence_cont):
    items = seed(database, world)
    body = {"framework_id": str(world["framework_id"]), "criterion": "1.1"}
    run(database, world["svc"].lock, reader(world, Role.CRITERION_OWNER), body)
    nodes = publish_next(database, world, tmp_path)
    relay()
    got = fetch(database, world, items["1.1.1"])
    assert got["locked"] and got["evidence"]["subcriterion_id"] == str(nodes["1.1.1"].id)
    assert audits(database, world["other"], "evidence.carried") == []
    with database.app_scope(world["other"].id) as conn:
        assert conn.execute("SELECT count(*) FROM evidence.carries").fetchone()[0] == 0


def test_review_is_confirmed_by_another_human_and_audited(
    database, world, tmp_path, relay, evidence_cont
):
    svc, items = world["svc"], seed(database, world)
    publish_next(database, world, tmp_path)
    relay()
    changed, removed = items["1.1.2"], items["1.2.1"]
    with database.app_scope(world["org"].id) as conn:
        uploader = conn.execute(
            "SELECT submitted_by FROM evidence.items WHERE id = %s", (changed,)
        ).fetchone()[0]
    for who in (
        person(world["org"], Role.REVIEWER, user=uploader),
        reader(world, Role.CRITERION_OWNER),
        reader(world, scope=OTHER_KEY),
    ):
        with pytest.raises(PermissionDenied):
            run(database, svc.confirm_review, who, changed)
    reviewer = reader(world, scope=KEY)
    done = run(database, svc.confirm_review, reviewer, changed)
    assert done == {"id": str(changed), "confirmed": ["changed"], "review": []}
    assert fetch(database, world, changed)["review"] == []
    with pytest.raises(EvidenceConflict) as err:
        run(database, svc.confirm_review, reviewer, changed)
    assert err.value.code == "nothing_to_review"
    run(database, svc.confirm_review, reader(world), removed)
    draft = uuid.UUID(upload(database, {**world, "nodes": _latest(database, world)}, s.png(),
                             "d.png")["id"])  # fmt: skip
    with pytest.raises(EvidenceConflict) as err:
        run(database, svc.confirm_review, reader(world), draft)
    assert err.value.code == "not_approved"
    details = [a[1] for a in audits(database, world["org"], "evidence.review_confirmed")]
    assert details[0] == {"criterion_key": KEY, "reasons": ["changed"]} and len(details) == 2
    with (
        database.app_scope(world["org"].id) as conn,
        pytest.raises(psycopg.errors.RestrictViolation),
    ):  # العلم يُغلق مرة
        conn.execute(
            "UPDATE evidence.carries SET resolved_by = %s, resolved_at = now()"
            " WHERE evidence_id = %s",
            (uuid.uuid4(), changed),
        )


def _latest(database, world):
    with database.app_scope(world["org"].id) as conn:
        return {n.code: n for n in published(conn, world["framework_id"])}


def test_deciding_a_submitted_item_settles_its_changed_flag(
    database, world, tmp_path, relay, evidence_cont
):
    svc = world["svc"]
    item = uuid.UUID(upload(database, world, s.png(), "p.png", code="1.1.2")["id"])
    run(database, svc.submit, reader(world, Role.EVIDENCE_CONTRIBUTOR), item)
    publish_next(database, world, tmp_path)
    relay()
    assert fetch(database, world, item)["review"][0]["reason"] == "changed"
    run(database, svc.approve, reader(world), item)
    assert fetch(database, world, item)["review"] == []


def test_new_evidence_goes_to_the_latest_version_only(database, world, tmp_path, evidence_cont):
    """وإلا بقي على نسخة تجاوزها الإطار. والبديل يتبع بند أصله ولو لم يُنقل بعد."""
    old = approved(database, world, evidence_date="2025-01-01")
    nodes = publish_next(database, world, tmp_path)
    with pytest.raises(EvidenceConflict) as err:
        upload(database, world, s.png(), "n.png")
    assert err.value.code == "outdated_node"
    kpi = {"subcriterion_id": str(node(world, "3.1").id), "name_ar": "م", "unit": "days",
           "direction": "lower_is_better"}  # fmt: skip
    with pytest.raises(EvidenceConflict):
        run(database, world["svc"].create_series, reader(world, Role.EVIDENCE_CONTRIBUTOR), kpi)
    upload(database, {**world, "nodes": nodes}, s.png(), "n.png")
    owner = reader(world, Role.CRITERION_OWNER)
    run(database, world["svc"].replace, owner, old, s.jpeg(), "b.jpg", {"title_ar": "بديل"})


def test_database_refuses_moves_without_a_matching_carry(
    database, world, tmp_path, relay, evidence_cont
):
    org = world["org"]
    item = approved(database, world)
    nodes = publish_next(database, world, tmp_path)
    move = "UPDATE evidence.items SET subcriterion_id = %s WHERE id = %s"
    row = ("INSERT INTO evidence.carries (tenant_id, evidence_id, from_version_no, to_version_no,"
           " outcome, from_node_id, to_node_id, event_id, carried_at)"
           " VALUES (%s, %s, 1, 2, 'carried', %s, %s, %s, now())")  # fmt: skip
    start = node(world, "1.1.1").id
    with pytest.raises(psycopg.errors.RestrictViolation), database.app_scope(org.id) as conn:
        conn.execute(move, (nodes["1.1.1"].id, item))
    with pytest.raises(psycopg.errors.RestrictViolation), database.app_scope(org.id) as conn:
        target = nodes["1.1.2"].id  # صف موجود لكن الرمز مختلف
        conn.execute(row, (org.id, item, start, target, uuid.uuid4()))
        conn.execute(move, (target, item))
    with pytest.raises(psycopg.errors.RestrictViolation), database.app_scope(org.id) as conn:
        conn.execute(
            "INSERT INTO evidence.carries (tenant_id, evidence_id, from_version_no, to_version_no,"
            " outcome, from_node_id, event_id, carried_at, resolved_by, resolved_at)"
            " VALUES (%s, %s, 1, 2, 'removed', %s, %s, now(), %s, now())",
            (org.id, item, start, uuid.uuid4(), uuid.uuid4()),
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(org.id) as conn:
        conn.execute("DELETE FROM evidence.carries")


def test_carry_subscribes_only_when_its_audit_event_is_in_the_contract(
    monkeypatch, evidence_cont_absent
):
    """لا نقل بلا تدقيق: بلا الحدث في العقد لا اشتراك، فلا يتقدم مؤشر ولا يفوت حدث."""
    assert EVENTS.get(PUBLISHED_EVENT).payload_model is FrameworkPublished
    events = EventRegistry()
    events.define(PUBLISHED_EVENT, FrameworkPublished)
    monkeypatch.setattr("app.audit.events.EVENTS", events)
    assert install_carry() is False and events.subscribers() == []
    monkeypatch.setattr(carry, "audit_wired", lambda action: True)
    assert install_carry() is True
    assert [(x.name, x.event_types) for x in events.subscribers()] == [
        ("evidence.framework_carry", (PUBLISHED_EVENT,))
    ]


# --- Q-276: ربط دليل قائم بمعيار آخر ---


def link(database, world, item, code="1.2.1", who=None, **body):
    who = who or reader(world, Role.CRITERION_OWNER)
    return run(database, world["svc"].link, who, item,
               {"subcriterion_id": str(node(world, code).id), **body})  # fmt: skip


def test_link_reuses_the_file_and_runs_its_own_cycle(database, world):
    svc, org = world["svc"], world["org"]
    uploader = reader(world, Role.EVIDENCE_CONTRIBUTOR)
    item = uuid.UUID(
        upload(database, world, s.png(), "a.png", who=uploader, evidence_date="2025-01-01",
               description_ar="وصف")["id"]
    )  # fmt: skip
    with pytest.raises(EvidenceConflict) as err:  # مسودة لا تُربط
        link(database, world, item)
    assert err.value.code == "not_linkable"
    run(database, svc.submit, uploader, item)
    run(database, svc.approve, reader(world), item)
    with database.app_scope(org.id) as conn:
        stored = conn.execute("SELECT count(*) FROM integration.imported_files").fetchone()[0]
    owner = reader(world, Role.CRITERION_OWNER)
    req = str(node(world, "1.2.1").requirements[0].id)
    out = link(database, world, item, who=owner, requirement_id=req)
    new = uuid.UUID(out["id"])
    assert out["status"] == "draft" and out["criterion_key"] == OTHER_KEY
    with database.app_scope(org.id) as conn:
        count = conn.execute("SELECT count(*) FROM integration.imported_files").fetchone()[0]
    assert count == stored  # لا رفع جديد
    source, got = fetch(database, world, item), fetch(database, world, new)
    validate("evidence-item", got["evidence"])
    for field in ("file", "title_ar", "description_ar", "evidence_date", "extracted_metadata"):
        assert got["evidence"][field] == source["evidence"][field]
    assert got["linked_from_id"] == str(item) and got["counted"] is False
    assert got["evidence"]["requirement_id"] == req
    with pytest.raises(EvidenceConflict) as err:
        link(database, world, item, requirement_id=req)
    assert err.value.code == "already_linked"
    with pytest.raises(EvidenceConflict):  # ولا إلى بنده ومتطلبه نفسيهما
        link(database, world, item, code="1.1.1")
    with pytest.raises(PermissionDenied):  # الربط يرسله من يملك evidence.link
        run(database, svc.submit, uploader, new)
    run(database, svc.submit, owner, new)
    for own in (owner.user_id, uploader.user_id):  # لا من ربط ولا من رفع الأصل
        with pytest.raises(PermissionDenied):
            run(database, svc.approve, person(org, Role.REVIEWER, user=own), new)
    with pytest.raises(psycopg.errors.RestrictViolation), database.app_scope(org.id) as conn:
        conn.execute("UPDATE evidence.items SET status = 'approved', decided_by = %s,"
                     " decided_at = now() WHERE id = %s", (uploader.user_id, new))  # fmt: skip
    run(database, svc.approve, reader(world), new)
    assert fetch(database, world, new)["counted"] and fetch(database, world, item)["counted"]
    again = link(database, world, new, code="1.3.1")  # الربط بمربوط يعود إلى الأصل
    assert again["linked_from_id"] == str(item)
    created = [a[1] for a in audits(database, org, "evidence.created") if "linked_from" in a[1]]
    assert created[0] == {"criterion_key": OTHER_KEY, "linked_from": str(item)}


def test_link_needs_read_on_the_source_and_link_on_the_target(database, world):
    item = approved(database, world)
    for scope in (KEY, OTHER_KEY):
        with pytest.raises(PermissionDenied):
            link(database, world, item, who=reader(world, Role.CRITERION_OWNER, scope))
    with pytest.raises(EvidenceInvalid) as err:
        link(database, world, item, requirement_id=str(uuid.uuid4()))
    assert err.value.code == "invalid_requirement"
    with pytest.raises(EvidenceNotFound):
        link(database, world, item, who=person(world["other"], Role.CRITERION_OWNER))
    body = {"subcriterion_id": str(node(world, "3.1").id), "name_ar": "م", "unit": "days",
            "direction": "lower_is_better"}  # fmt: skip
    contributor = reader(world, Role.EVIDENCE_CONTRIBUTOR)
    series = run(database, world["svc"].create_series, contributor, body)
    with pytest.raises(EvidenceConflict) as conflict:
        link(database, world, uuid.UUID(series["evidence_id"]))
    assert conflict.value.code == "not_linkable"


def test_link_respects_the_target_lock_and_a_replaced_source(database, world, evidence_cont):
    svc, owner = world["svc"], reader(world, Role.CRITERION_OWNER)
    item = approved(database, world, evidence_date="2025-05-01")
    pending = uuid.UUID(link(database, world, item)["id"])
    done = uuid.UUID(link(database, world, item, code="1.3.1")["id"])
    for one in (pending, done):
        run(database, svc.submit, owner, one)
    run(database, svc.approve, reader(world), done)
    lock = {"framework_id": str(world["framework_id"]), "criterion": "1.4", "period": "2025"}
    run(database, svc.lock, owner, lock)
    with pytest.raises(EvidenceConflict) as err:
        link(database, world, item, code="1.4.1")
    assert err.value.code == "period_locked"
    new = run(database, svc.replace, owner, item, s.jpeg(), "b.jpg", {"title_ar": "بديل"})
    run(database, svc.submit, owner, uuid.UUID(new["id"]))
    run(database, svc.approve, reader(world), uuid.UUID(new["id"]))
    with pytest.raises(EvidenceConflict) as err:
        run(database, svc.approve, reader(world), pending)
    assert err.value.code == "source_replaced"
    assert fetch(database, world, done)["review"] == [{"reason": "source_replaced"}]
    flagged = run(database, svc.list_items, reader(world), {"needs_review": "1"})
    assert str(done) in {e["evidence"]["id"] for e in flagged["items"]}
    run(database, svc.reject, reader(world), pending, "استُبدل الأصل")


# --- Q-277: فك القفل، والدليل بلا تاريخ ---


def test_unlock_needs_a_reason_and_is_audited(database, world, evidence_cont):
    svc, org = world["svc"], world["org"]
    owner = reader(world, Role.CRITERION_OWNER, KEY)
    body = {"framework_id": str(world["framework_id"]), "criterion": "1.1", "period": "2025"}
    run(database, svc.lock, owner, body)
    run(database, svc.lock, owner, {**body, "period": "2024"})
    for bad in ({}, {"reason_ar": "  "}, {"reason_ar": "س" * 1001}):
        with pytest.raises(EvidenceInvalid) as err:
            run(database, svc.unlock, owner, {**body, **bad})
        assert err.value.code == "invalid_reason_ar"
    with pytest.raises(EvidenceConflict):
        upload(database, world, s.png(), "n.png", evidence_date="2025-07-01")
    asked = {**body, "reason_ar": "وصل تقرير مدقق بعد القفل"}
    for who in (reader(world, Role.CRITERION_OWNER, OTHER_KEY), reader(world)):
        with pytest.raises(PermissionDenied):
            run(database, svc.unlock, who, asked)
    out = run(database, svc.unlock, owner, asked)
    assert out["remaining_locks"] == ["2024"]
    upload(database, world, s.png(), "n.png", evidence_date="2025-07-01")
    with pytest.raises(EvidenceConflict) as conflict:
        run(database, svc.unlock, owner, asked)
    assert conflict.value.code == "not_locked"
    with database.app_scope(org.id) as conn:
        row = conn.execute(
            "SELECT id, released_by, release_reason_ar FROM evidence.locks WHERE period = '2025'"
        ).fetchone()
    assert row[1:] == (owner.user_id, asked["reason_ar"])
    [(outcome, details, resource)] = audits(database, org, "evidence.unlocked")
    assert (outcome, resource) == ("success", str(row[0]))
    assert details == {"criterion_key": KEY, "period": "2025"}  # السبب في صف القفل لا في السجل
    assert run(database, svc.lock, owner, body)["created"] is True  # قفل جديد، والقديم تاريخ
    with pytest.raises(psycopg.errors.RestrictViolation), database.app_scope(org.id) as conn:
        conn.execute("UPDATE evidence.locks SET released_at = now() WHERE id = %s", (row[0],))
    with pytest.raises(EvidenceNotFound):
        run(database, svc.unlock, owner, {**asked, "framework_id": str(uuid.uuid4())})


def test_unlock_and_review_fail_closed_without_their_events(database, world, evidence_cont_absent):
    body = {"framework_id": str(world["framework_id"]), "criterion": "1.1", "reason_ar": "سبب"}
    with pytest.raises(EvidenceConflict) as err:
        run(database, world["svc"].unlock, reader(world, Role.CRITERION_OWNER), body)
    assert err.value.code == "unlock_unaudited"
    with pytest.raises(EvidenceConflict) as err:
        run(database, world["svc"].confirm_review, reader(world), uuid.uuid4())
    assert err.value.code == "review_unaudited"


def test_undated_evidence_is_locked_by_its_upload_day(database, world):
    """T0 في 2026-12-12: الدليل بلا تاريخ يقع في 2026، ولا يُكتب له تاريخ لم يدخله أحد."""
    svc, owner = world["svc"], reader(world, Role.CRITERION_OWNER)
    contributor = reader(world, Role.EVIDENCE_CONTRIBUTOR)
    item = approved(database, world)
    pending = uuid.UUID(upload(database, world, s.png(), "p.png")["id"])
    run(database, svc.submit, contributor, pending)
    base = {"framework_id": str(world["framework_id"]), "criterion": "1.1"}
    run(database, svc.lock, owner, {**base, "period": "2025"})
    assert fetch(database, world, item)["locked"] is False
    run(database, svc.lock, owner, {**base, "period": "2026-Q4"})
    got = fetch(database, world, item)
    assert got["locked"] is True and got["evidence"]["evidence_date"] is None
    with pytest.raises(EvidenceConflict) as err:
        upload(database, world, s.png(), "n.png")
    assert err.value.code == "period_locked"
    kpi = {"subcriterion_id": str(node(world, "1.1.1").id), "name_ar": "م", "unit": "days",
           "direction": "lower_is_better"}  # fmt: skip
    with pytest.raises(EvidenceConflict):
        run(database, svc.create_series, contributor, kpi)
    with pytest.raises(EvidenceConflict):
        run(database, svc.approve, reader(world), pending)
    with (
        pytest.raises(psycopg.errors.RestrictViolation),
        database.app_scope(world["org"].id) as conn,
    ):  # والقاعدة كذلك
        conn.execute("UPDATE evidence.items SET status = 'approved', decided_by = %s,"
                     " decided_at = now() WHERE id = %s", (uuid.uuid4(), pending))  # fmt: skip


def test_undated_link_falls_on_the_upload_day_of_its_source(database, world):
    svc, owner = world["svc"], reader(world, Role.CRITERION_OWNER)
    item = approved(database, world)
    svc._clock = lambda: T0 + timedelta(days=60)  # رُبط في 2027 وأصله رُفع في 2026
    new = uuid.UUID(link(database, world, item)["id"])
    base = {"framework_id": str(world["framework_id"]), "criterion": "1.2"}
    run(database, svc.lock, owner, {**base, "period": "2027"})
    assert fetch(database, world, new)["locked"] is False
    run(database, svc.lock, owner, {**base, "period": "2026"})
    assert fetch(database, world, new)["locked"] is True


def test_relationship_fields_live_inside_the_document(database, world):
    """``evidence-item`` 1.4.0: الوحدة والبديل وما حل محله في الوثيقة لا في الغلاف."""
    svc, owner = world["svc"], reader(world, Role.CRITERION_OWNER)
    old = approved(database, world)
    new = uuid.UUID(
        run(database, svc.replace, owner, old, s.jpeg(), "b.jpg", {"title_ar": "بديل"})["id"]
    )
    run(database, svc.submit, owner, new)
    run(database, svc.approve, reader(world), new)
    first, second = fetch(database, world, old), fetch(database, world, new)
    assert first["evidence"]["superseded_by"] == str(new)
    assert second["evidence"]["replaces_id"] == str(old)
    for entry in (first, second):
        validate("evidence-item", entry["evidence"])
        assert entry["evidence"]["unit_id"] is None
        assert not {"unit_id", "replaces_id", "superseded_by"} & entry.keys()

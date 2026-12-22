# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-106-cont3 على PostgreSQL حقيقي (C4، C5؛ DS-06.R007؛ Q-298 البند 2): نشر نسخة تغيّر نص بند يوقف
احتساب دليله فتهبط التغطية ويظهر السبب بالرقمين، والمراجعة تعيده، والوزن وحده لا يوقف، والموقوف لا
يسند رقماً ولا ادعاءً ولا مسودة. ومصفوفة الصلاحيات (دور × عملية × نطاق) لما أضيف إلى القراءة."""

from __future__ import annotations

import itertools
import uuid
from datetime import timedelta

import pytest

from app.drafting.api import run_gates
from app.engines.api import analytics_rows
from app.evidence.api import EvidenceConflict, EvidenceIndex, LedgerLookup
from app.identity.api import TenantMarkets
from app.organization.knowledge import KnowledgeConflict, KnowledgeService
from app.policy.api import PermissionDenied, Role, Subject
from app.shared.contracts import validate
from tests import file_samples as s
from tests import framework_samples as f
from tests.drafting_helpers import drafting
from tests.evidence_helpers import ACTIVE, KEY, OTHER_KEY, T0, audits, person
from tests.integration.test_drafting_pg import (
    body,
    decide,
    draft_id,
    drafted,
    owner,
    refused,
    reviewer,
    rules,
    world,  # noqa: F401 - مثبّت بسجل الادعاء والهيكل
)
from tests.integration.test_evidence_cont_pg import (
    NODES,
    REQS,
    edited,
    publish_next,
    relay,  # noqa: F401 - مثبّت
)
from tests.integration.test_evidence_pg import approved, run, upload
from tests.integration.test_gap_engine_pg import (
    ROLES,
    SCOPES,
    _as,
    call,
    detect,
    http,  # noqa: F401 - مثبّت
    kpi,
)
from tests.proposed_contracts import changed_evidence, without_changed_evidence  # noqa: F401

BASE = f.abu_dhabi_rows()
RETITLED = edited(BASE, {(NODES, "1.1.1"): {1: "عنوان معدل"}})
REWEIGHTED = edited(BASE, {(NODES, "1.1.1"): {5: "60"}, (NODES, "1.1.2"): {5: "40"}})
REWORDED = edited(BASE, {(REQS, "1.1.1"): {1: "متطلب أُعيدت صياغته"}})


def requirement(world, code="1.1.1"):
    return str(world["nodes"][code].requirements[0].id)


def proven(database, world, code="1.1.1", **fields):
    """دليل معتمد لمتطلب البند."""
    fields.setdefault("requirement_id", requirement(world, code))
    return approved(database, world, code=code, evidence_date="2025-03-01", **fields)


def publish(database, world, tmp_path, relay, rows=RETITLED):
    world["nodes"] = publish_next(database, world, tmp_path, rows)
    relay()


def confirm(database, world, item, who=None):
    return run(database, world["svc"].confirm_review, who or reviewer(world), item)


def fetch(database, world, item):
    return run(database, world["svc"].get, reviewer(world), item)


def latest(database, world, who=None):
    return run(database, world["gaps"].latest, who or owner(world), world["framework_id"])


def held(view):
    return {(g["type"], g["node_code"]): g["suspended_evidence_ids"]
            for g in view["gaps"] if g.get("suspended_evidence_ids")}  # fmt: skip


# --- القبول ---


def test_changed_text_lowers_coverage_with_its_cause_and_the_review_restores_it(
    database, world, tmp_path, relay, changed_evidence
):
    ticks = itertools.count(1)  # ترتيب التشغيلات بوقتها
    world["gaps"]._clock = lambda: T0 + timedelta(minutes=next(ticks))
    item, other = proven(database, world), proven(database, world, code="1.2.1")
    before = detect(database, world)
    assert before["suspension"] is None
    decided = fetch(database, world, item)["evidence"]
    publish(database, world, tmp_path, relay)
    waiting = latest(database, world)  # قبل تشغيل جديد: التشغيل السابق قديم، والسبب ظاهر
    assert waiting["stale"] and waiting["suspension"]["outdated"]
    assert [i["evidence_id"] for i in waiting["suspension"]["items"]] == [str(item)]

    after = detect(database, world)
    full, low = before["coverage"]["coverage"], after["coverage"]["coverage"]
    assert float(low) < float(full)
    told = after["suspension"]
    assert (told["coverage"]["counted"], told["coverage"]["with_suspended"]) == (low, full)
    assert "تغيّر نص بنودها" in told["message_ar"] and "المطلوب" in told["message_ar"]
    assert not told["outdated"] and told["hidden"] == 0
    assert {n["code"] for n in told["nodes"]} >= {"1.1.1", "1.1"}
    assert not {n["code"] for n in told["nodes"]} & {"1.2.1", "1.2"}
    [entry] = told["items"]
    assert entry["evidence_id"] == str(item) and entry["node_code"] == "1.1.1"
    assert (entry["from_version_no"], entry["to_version_no"]) == (1, 2)
    assert (entry["reason"], entry["changed_fields"]) == ("changed", ["title_ar"])
    assert entry["reviewers"]["roles"] == ["reviewer"] and entry["can_review"] is False
    # الرقمان من المحرك الحتمي بسجلي قرار يُعادان
    system = Subject.for_system(world["org"].id, ACTIVE)
    with database.app_scope(world["org"].id) as conn:
        for name in ("counted", "with_suspended"):
            record_id = uuid.UUID(told["coverage"][f"{name}_record_id"])
            replay = world["gaps"].hub.replay(conn, system, record_id)
            assert replay.reproduced and replay.record.engine_id == "coverage.weighted"
            assert replay.record.output["coverage"] == told["coverage"][name]
    # فجوة الإيقاف متميزة عن المفقود فعلاً
    assert held(after)["missing_evidence", "1.1.1"] == [str(item)]
    truly = [
        g for g in after["gaps"] if g["type"] == "missing_evidence" and g["node_code"] == "1.3.1"
    ]
    assert truly and truly[0]["suspended_evidence_ids"] == []
    for gap in after["gaps"]:
        validate("gap", gap)
        assert str(item) not in gap["evidence_item_ids"]
    # ليست رفضاً: الحالة والقرار كما كانا، ولا حدث اعتماد جديد
    got = fetch(database, world, item)
    assert got["suspended"] and not got["counted"]
    for field in ("status", "decided_by", "decided_at", "rejection_reason_ar"):
        assert got["evidence"][field] == decided[field]
    assert len(audits(database, world["org"], "evidence.approved")) == 2
    [carried] = audits(database, world["org"], "evidence.carried")
    assert carried[1]["suspended"] == 1 and carried[1]["suspended_by_criterion"] == {KEY: 1}
    assert audits(database, world["org"], "gap.detected")[-1][1]["suspended"] == 1

    confirm(database, world, item)
    stale = latest(database, world)["suspension"]
    assert stale["outdated"] and stale["items"] == [] and "أعد تشغيل" in stale["message_ar"]
    again = detect(database, world)
    assert again["coverage"]["coverage"] == full and again["suspension"] is None
    assert held(again) == {} and fetch(database, world, item)["counted"]
    assert fetch(database, world, other)["counted"]
    assert len(audits(database, world["org"], "evidence.approved")) == 2


def test_a_weight_only_change_keeps_the_flag_and_the_coverage(
    database, world, tmp_path, relay, changed_evidence
):
    item = proven(database, world)
    publish(database, world, tmp_path, relay, REWEIGHTED)
    got = fetch(database, world, item)
    assert got["review"][0]["changed_fields"] == ["weight"]
    assert got["counted"] and not got["suspended"]
    view = detect(database, world)
    assert view["suspension"] is None and held(view) == {}
    [node] = [n for c in view["coverage"]["criteria"] for n in c["subcriteria"]
              if n["code"] == "1.1.1"]  # fmt: skip
    assert node["coverage"] == "1.0000"
    assert audits(database, world["org"], "evidence.carried")[0][1]["suspended"] == 0


def test_a_requirement_weight_alone_does_not_suspend(
    database, world, tmp_path, relay, changed_evidence
):
    """الحقل المحفوظ ``evidence`` لا يميز الوزن من النص؛ البندان المحفوظان في الصف يميزانه."""

    def two(weight, other):
        rows = {name: [list(r) for r in sheet] for name, sheet in BASE.items()}
        first = next(r for r in rows[REQS] if r[0] == "1.1.1")
        first[2] = weight
        rows[REQS].append(["1.1.1", "متطلب ثان", other, "وثيقة", "لا"])
        return rows

    item = proven(database, world)
    publish(database, world, tmp_path, relay, two("60", "40"))  # متطلب زائد: يوقف
    assert fetch(database, world, item)["suspended"]
    confirm(database, world, item)
    publish(database, world, tmp_path, relay, two("30", "70"))
    got = fetch(database, world, item)
    assert got["review"][0]["changed_fields"] == ["evidence"]
    assert got["counted"] and not got["suspended"]
    assert got["evidence"]["requirement_id"] == requirement(world)


def test_what_cannot_be_compared_takes_the_safer_reading(database, world):
    """حقل محتوى يُضاف لاحقاً، أو بند غير موجود: يوقف."""
    ask = "SELECT evidence.carry_suspends(%s, %s, %s, %s, %s)"
    tenant, node, gone = world["org"].id, world["nodes"]["1.1.1"].id, uuid.uuid4()
    with database.app_scope(tenant) as conn:

        def suspends(outcome, fields, old=node, new=node):
            return conn.execute(ask, (tenant, outcome, fields, old, new)).fetchone()[0]

        assert suspends("changed", ["weight"], gone, gone) is False
        assert suspends("changed", ["evidence", "weight"]) is False
        assert suspends("changed", ["evidence"], new=gone) is True
        assert suspends("changed", ["weight", "future_field"]) is True
        assert suspends("removed", []) is False and suspends("carried", []) is False


def test_a_reworded_requirement_is_restored_by_its_review_and_a_lost_one_is_told(
    database, world, tmp_path, relay, changed_evidence
):
    item = proven(database, world)
    full = detect(database, world)["coverage"]["coverage"]
    publish(database, world, tmp_path, relay, REWORDED)
    view = detect(database, world)
    assert view["suspension"]["coverage"]["with_suspended"] == full
    assert held(view)["missing_evidence", "1.1.1"] == [str(item)]
    confirm(database, world, item)
    assert detect(database, world)["coverage"]["coverage"] == full
    split = {name: [list(r) for r in sheet] for name, sheet in BASE.items()}
    split[REQS] = [r for r in split[REQS] if r[0] != "1.1.1"]
    split[REQS] += [["1.1.1", d, "50", "وثيقة", "لا"] for d in ("نصف أول", "نصف ثان")]
    publish(database, world, tmp_path, relay, split)
    told = detect(database, world)["suspension"]
    assert told["items"][0]["requirement_lost"] and "أُعيدت صياغة متطلبه" in told["message_ar"]


# --- نهايات الإيقاف ---


def test_replacing_ends_the_suspension_and_a_rejected_replacement_does_not(
    database, world, tmp_path, relay, changed_evidence
):
    svc, item = world["svc"], proven(database, world)
    full = detect(database, world)["coverage"]["coverage"]
    publish(database, world, tmp_path, relay)

    def replacement():
        new = run(database, svc.replace, owner(world), item, s.jpeg(), "b.jpg",
                  {"title_ar": "بديل"})  # fmt: skip
        run(database, svc.submit, owner(world), uuid.UUID(new["id"]))
        return uuid.UUID(new["id"])

    run(database, svc.reject, reviewer(world), replacement(), "ناقص")
    assert fetch(database, world, item)["suspended"]
    new = replacement()
    run(database, svc.approve, reviewer(world), new)
    assert fetch(database, world, new)["counted"]
    old = fetch(database, world, item)
    assert not old["suspended"] and not old["counted"] and old["evidence"]["status"] == "approved"
    view = detect(database, world)
    assert view["coverage"]["coverage"] == full and view["suspension"] is None
    with pytest.raises(EvidenceConflict):  # المُحَل لا يُراجع
        confirm(database, world, item)


def test_deciding_a_waiting_item_after_the_change_leaves_nothing_suspended(
    database, world, tmp_path, relay, changed_evidence
):
    svc, items = world["svc"], []
    for name in ("a.png", "b.png"):
        item = uuid.UUID(upload(database, world, s.png(), name)["id"])
        run(database, svc.submit, person(world["org"], Role.EVIDENCE_CONTRIBUTOR), item)
        items.append(item)
    publish(database, world, tmp_path, relay)
    assert not fetch(database, world, items[0])["suspended"]  # معلّق لا موقوف
    run(database, svc.approve, reviewer(world), items[0])
    run(database, svc.reject, reviewer(world), items[1], "لا يخص البند")
    ok, refused_ = (fetch(database, world, i) for i in items)
    assert ok["counted"] and not refused_["suspended"] and refused_["review"] == []
    assert detect(database, world)["suspension"] is None


def test_a_later_unchanged_version_does_not_end_the_suspension(
    database, world, tmp_path, relay, changed_evidence
):
    item = proven(database, world)
    publish(database, world, tmp_path, relay)
    publish(database, world, tmp_path, relay)
    [entry] = detect(database, world)["suspension"]["items"]
    assert entry["evidence_id"] == str(item)
    assert (entry["from_version_no"], entry["to_version_no"]) == (1, 3)


def test_only_a_human_other_than_the_uploader_ends_it(
    database, world, tmp_path, relay, changed_evidence
):
    uploader = person(world["org"], Role.EVIDENCE_CONTRIBUTOR)
    item = uuid.UUID(upload(database, world, s.png(), "u.png", who=uploader)["id"])
    run(database, world["svc"].submit, uploader, item)
    run(database, world["svc"].approve, reviewer(world), item)
    publish(database, world, tmp_path, relay)
    detect(database, world)
    system = Subject.for_system(world["org"].id, ACTIVE)
    same = person(world["org"], Role.REVIEWER, user=uploader.user_id)
    for who in (system, same, owner(world), reviewer(world, OTHER_KEY)):
        with pytest.raises(PermissionDenied):
            confirm(database, world, item, who)
    for who, able in ((same, False), (owner(world), False), (reviewer(world), True)):
        [entry] = latest(database, world, who)["suspension"]["items"]
        assert entry["can_review"] is able
    assert fetch(database, world, item)["suspended"]


# --- لا يسند شيئاً ---


def test_suspended_evidence_supports_no_number_index_or_lesson(
    database, world, tmp_path, relay, changed_evidence
):
    series = kpi(database, world, {"2024": "70", "2025": "86"}, code="1.1.1")
    item, org = uuid.UUID(series["evidence_id"]), world["org"]
    lookup = LedgerLookup(database.app_conn)
    text = f"بلغ الرضا 86 [[EV:{item}]]."

    def codes():
        found = run_gates(org.id, text, lookup, TenantMarkets(database.app)).provenance.findings
        return [x.code for x in found]

    def rows():
        with database.app_scope(org.id) as conn:
            index = EvidenceIndex.load(conn, world["svc"].settings.index)
        return index, {r["evidence_item_id"] for r in analytics_rows(index)}

    assert codes() == [] and str(item) in rows()[1]
    publish(database, world, tmp_path, relay)
    assert codes() == ["PC-004"]
    assert lookup.facts(org.id, {item})[item].status == "suspended"
    index, counted = rows()
    assert str(item) in index.suspended() and counted == set()
    assert index.summary(KEY)["counted"] == 0 and index.approved_refs(KEY, 9) == []
    assert index.with_suspended().suspended() == []
    batch = run(database, world["svc"].series_batch, owner(world), [uuid.UUID(series["id"])])
    assert batch[series["id"]]["counted"] is False and batch[series["id"]]["status"] == "approved"
    assert not run(database, world["svc"].series, owner(world), uuid.UUID(series["id"]))["counted"]
    for query, total in (({"suspended": "1"}, 2), ({"counted": "1"}, 0)):
        assert run(database, world["svc"].list_items, owner(world), query)["total"] == total
    ready = run(database, world["svc"].readiness, owner(world), world["framework_id"])
    [node] = [n for n in ready["nodes"] if n["code"] == "1.1.1"]
    assert not node["ready"] and node["requirements"][0]["suspended"] == 0  # بلا متطلب عند الرفع
    knowledge = KnowledgeService.__new__(KnowledgeService)
    knowledge.ledger = world["svc"]
    with pytest.raises(KnowledgeConflict) as err, database.app_conn() as conn:
        knowledge._cited(conn, owner(world), {"source_evidence_item_id": str(item)}, None,
                         approved=True)  # fmt: skip
    assert err.value.code == "source_suspended"
    confirm(database, world, item)
    assert codes() == []


def test_readiness_counts_the_suspended_apart(database, world, tmp_path, relay, changed_evidence):
    proven(database, world)
    publish(database, world, tmp_path, relay)
    ready = run(database, world["svc"].readiness, owner(world), world["framework_id"])
    [node] = [n for n in ready["nodes"] if n["code"] == "1.1.1"]
    [req] = node["requirements"]
    assert (req["approved"], req["suspended"], req["ready"], node["needs_review"]) == (
        0,
        1,
        False,
        1,
    )


def test_a_draft_on_suspended_evidence_is_flagged_and_never_approved(
    database, world, tmp_path, relay, changed_evidence
):
    item = proven(database, world)
    service, view, who = drafted(database, world)
    assert view["draft"]["status"] == "awaiting_review", view["draft"]["gate_findings"]
    claim = f"claim:{view['claims'][0]['id']}"
    publish(database, world, tmp_path, relay)
    seen = run(database, service.get, who, draft_id(view))
    assert set(seen["draft"]["flags"]) == {"evidence_changed", "framework_changed"}
    refused("stale", decide, database, service, reviewer(world), view)
    # مسودة جديدة: تُرفض بسببها، ثم تُقبل بعد التأكيد
    refused("evidence_suspended", run, database, service.request, who, body(world))
    # وادعاء المسودة السابقة بلا سند حتى المراجعة، والسبب هو الإيقاف
    [gap] = [g for g in detect(database, world)["gaps"] if g["subject"] == claim]
    assert gap["type"] == "unsupported_claim" and gap["suspended_evidence_ids"] == [str(item)]
    confirm(database, world, item)
    _, fresh, _ = drafted(database, world)
    assert fresh["draft"]["status"] == "awaiting_review" and fresh["draft"]["flags"] == []


def test_new_drafts_use_only_what_still_counts(database, world, tmp_path, relay, changed_evidence):
    proven(database, world)
    service, model, _ = drafting(database, world)
    queued = run(database, service.request, owner(world), body(world))
    publish(database, world, tmp_path, relay)
    # أُوقف بعد الطلب وقبل الصياغة (عامل الأحداث في الاختبار لا يعرف مهمتها، فتُنفذ مباشرة)
    run(database, service.generate, world["org"].id, draft_id(queued))
    final = run(database, service.get, owner(world), draft_id(queued))
    assert model.calls == [] and rules(final) == {"TG-041"}
    new = proven(database, world)
    _, view, _ = drafted(database, world)
    assert view["draft"]["evidence_item_ids"] == [str(new)]


# --- الصلاحيات والعقد ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_who_sees_and_who_ends_a_suspension(
    database, world, tmp_path, relay, http, changed_evidence, role, scope
):
    """دور × عملية × نطاق: القراءة ``gap.read`` بقائمة في نطاق ``evidence.read``، والتأكيد
    ``evidence.approve``."""
    item = proven(database, world)
    publish(database, world, tmp_path, relay)
    detect(database, world)
    who = person(world["org"], role, SCOPES[scope])
    _as(http, who)
    response = call(http, world, "read")
    reads = role in (Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER)
    confirms = role is Role.REVIEWER and scope in ("tenant", "criterion")
    if reads and scope != "department":
        told = response.json()["suspension"]
        if scope == "other_criterion":
            assert told is None
        else:
            assert [i["evidence_id"] for i in told["items"]] == [str(item)]
            assert told["items"][0]["can_review"] is confirms
            assert (told["coverage"]["with_suspended"] is not None) == (scope == "tenant")
            assert {n["criterion_key"] for n in told["nodes"]} >= {KEY}
    else:
        assert response.status_code == 403
    listed = http.get("/evidence", params={"suspended": "1"})
    sees = reads and scope in ("tenant", "criterion")
    assert (listed.json()["total"] if listed.status_code == 200 else 0) == int(sees)
    done = http.post(f"/evidence/{item}/review")
    assert done.status_code == (200 if confirms else 403), done.text


def test_another_tenant_learns_nothing(database, world, tmp_path, relay, http, changed_evidence):
    item = proven(database, world)
    publish(database, world, tmp_path, relay)
    detect(database, world)
    stranger = person(world["other"], Role.REVIEWER)
    assert run(database, world["svc"].suspended, stranger, world["framework_id"]) == ([], {})
    _as(http, stranger)
    assert call(http, world, "read").status_code in (403, 404)
    assert http.post(f"/evidence/{item}/review").status_code == 404


def test_unreadable_items_are_counted_without_their_ids(
    database, world, tmp_path, relay, changed_evidence
):
    item = proven(database, world)
    publish(database, world, tmp_path, relay)
    nobody = person(world["org"], None)
    items, hidden = run(database, world["svc"].suspended, nobody, world["framework_id"])
    assert items == [] and hidden == {str(item): KEY}


def test_before_the_contract_the_gap_lacks_the_field_but_the_cause_is_told(
    database, world, tmp_path, relay, without_changed_evidence
):
    item = proven(database, world)
    publish(database, world, tmp_path, relay)
    view = detect(database, world)
    assert all("suspended_evidence_ids" not in g for g in view["gaps"])
    assert [i["evidence_id"] for i in view["suspension"]["items"]] == [str(item)]
    assert T0.isoformat() == view["computed_at"]

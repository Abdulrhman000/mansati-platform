# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-103 على PostgreSQL حقيقي: القاموس المؤسسي والدروس المستفادة والملف القيادي (C2؛ DS-02.R007،
DS-05.R005): دورة النسخ بفصل المهام، والتدقيق، والتشفير والحجب، ومصفوفة الصلاحيات، وعزل المستأجر،
وتنبيه التشابه، ومرادف القاموس في مطابقة الحقائق (Q-292 البند 3)."""

from __future__ import annotations

import itertools
import uuid

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.organization.api import approved_synonyms
from app.organization.facts import fold
from app.organization.knowledge import KnowledgeService, KnowledgeSettings
from app.policy.api import Grant, Role, Subject
from app.shared.contracts import validate
from tests import org_samples as o
from tests.evidence_helpers import audits, person, proposed_evidence_audit  # noqa: F401
from tests.inbox_helpers import ids, waiting
from tests.integration.test_evidence_api_pg import _as, setup  # noqa: F401 - مثبّت
from tests.integration.test_fact_reconciliation_pg import check, claim, decide, upload
from tests.integration.test_organization_api_pg import post
from tests.integration.test_organization_pg import service
from tests.proposed_contracts import (
    evidence_cont,  # noqa: F401 - مثبّت
    proposed_knowledge,  # noqa: F401 - مثبّت
    without_knowledge_contracts,  # noqa: F401 - مثبّت
)

TERM = {"term_ar": "المستفيدون", "definition_ar": "من تقدم لهم الجهة خدماتها",
        "synonyms_ar": ["المتعاملون"]}  # fmt: skip
LESSON = {"lesson_kind": "initiative", "outcome": "stalled", "title_ar": "رقمنة خدمات المتعاملين",
          "description_ar": "تحويل الطلبات الورقية إلى نماذج", "period": "2024-Q3",
          "reasons_ar": "غياب الربط بين الأنظمة", "recommendation_ar": "الربط قبل الإطلاق",
          "source_ar": "تقرير إغلاق المبادرة"}  # fmt: skip
PERSONA = {"depth": "brief", "max_lines": 3, "red_green_figures": True,
           "delivery_ar": "قبل الاجتماع بخمس دقائق"}  # fmt: skip
ADMIN, REVIEWER, OWNER = Role.SYSTEM_ADMIN, Role.REVIEWER, Role.CRITERION_OWNER
CONTRIBUTOR = Role.EVIDENCE_CONTRIBUTOR


@pytest.fixture
def world(setup, tmp_path, proposed_knowledge):
    """المستأجر برسم مؤسسي مستورد وسجل أدلة، والعقود بمقترح المهمة."""
    http, org = setup["http"], setup["org"]
    http.app.state.org = service(tmp_path)
    _as(http, person(org, ADMIN))
    assert post(http, o.org_xlsx(o.full_rows())).status_code == 200
    graph = http.get("/org/graph").json()
    return {
        **setup,
        "units": {u["code"]: u["id"] for u in graph["units"]},
        "people": {p["code"]: p["id"] for p in graph["people"]},
    }


def call(world, who, method, path, body=None, **params):
    subject = person(world["org"], who) if isinstance(who, Role) else who
    _as(world["http"], subject)
    return world["http"].request(method, f"/org/{path}", json=body, params=params)


def saved(world, who, path, body, entry=None):
    r = call(world, who, "PUT" if entry else "POST", f"{path}/{entry}" if entry else path, body)
    assert r.status_code == (200 if entry else 201), r.json()
    return r.json()["entry"]


def decided(world, who, path, version, decision="approve", expect=200, **body):
    r = call(world, who, "POST", f"{path}/{version}/decision", {"decision": decision, **body})
    assert r.status_code == expect, r.json()
    return r.json()["entry"] if expect == 200 else r.json()["detail"]


def approved(world, who, path, body, entry=None):
    return decided(world, REVIEWER, path, saved(world, who, path, body, entry)["id"])


# --- القاموس ---


def test_a_term_takes_effect_only_after_another_human_approves_it(world):
    db, org = world["database"], world["org"]
    draft = saved(world, ADMIN, "lexicon", TERM)
    validate("lexicon-entry", draft)
    assert (draft["status"], draft["version"]) == ("pending", 1)
    assert call(world, OWNER, "GET", "lexicon").json()["items"] == []
    with db.app_conn() as conn:
        assert approved_synonyms(conn, org.id) == {}
    first = decided(world, REVIEWER, "lexicon", draft["id"])
    validate("lexicon-entry", first)
    assert first["status"] == "approved" and first["decided_at"]
    with db.app_conn() as conn:
        assert approved_synonyms(conn, org.id) == {
            fold("المستفيدون"): "المستفيدون",
            fold("المتعاملون"): "المستفيدون",
        }
        assert approved_synonyms(conn, world["other"].id) == {}

    # نسخة ثانية معلقة لا تغيّر الساري حتى تُعتمد
    change = {**TERM, "synonyms_ar": ["العملاء"]}
    old = saved(world, ADMIN, "lexicon", change, first["entry_id"])
    second = saved(world, ADMIN, "lexicon", change, first["entry_id"])
    (live,) = call(world, OWNER, "GET", "lexicon").json()["items"]
    assert live["id"] == first["id"] and second["version"] == 3
    decided(world, REVIEWER, "lexicon", second["id"])
    (live,) = call(world, OWNER, "GET", "lexicon").json()["items"]
    assert live["id"] == second["id"]
    past = call(world, OWNER, "GET", "lexicon", status="superseded").json()
    assert {i["id"] for i in past["items"]} == {first["id"], old["id"]} and past["total"] == 2

    decided(world, REVIEWER, "lexicon", second["id"], "retire", reason_ar="لم يعد مستعملاً")
    assert call(world, OWNER, "GET", "lexicon").json()["total"] == 0
    (gone,) = call(world, OWNER, "GET", "lexicon", status="retired").json()["items"]
    assert gone["reason_ar"] == "لم يعد مستعملاً"
    trail = audits(db, org, "org.lexicon_decided")
    assert [d["decision"] for _, d, _ in trail] == ["approve", "approve", "retire"]
    assert trail[0][1] == {"entry_id": first["entry_id"], "version": 1, "decision": "approve"}
    assert len(audits(db, org, "org.lexicon_saved")) == 3
    assert "المستفيدون" not in str(trail) + str(audits(db, org, "org.lexicon_saved"))


def test_the_editor_cannot_decide_and_the_database_agrees(world):
    db, org = world["database"], world["org"]
    both = person(org, REVIEWER)
    both = type(both)(both.user_id, org.id, both.grants | person(org, ADMIN).grants,
                      both.license_state)  # fmt: skip
    draft = saved(world, both, "lexicon", TERM)
    detail = decided(world, both, "lexicon", draft["id"], expect=409)
    assert detail["code"] == "separation_of_duties"
    (rejected,) = audits(db, org, "org.write_rejected")
    assert rejected == (
        "failure",
        {"operation": "lexicon", "code": "separation_of_duties", "errors": 0},
        draft["id"],
    )
    update = ("UPDATE organization.knowledge_versions SET status = 'approved', decided_by = %s,"
              " decided_at = now() WHERE id = %s")  # fmt: skip
    with pytest.raises(psycopg.errors.CheckViolation), db.app_scope(org.id) as conn:
        conn.execute(update, (both.user_id, draft["id"]))


@pytest.mark.parametrize(
    "change",
    ["status = 'pending'", "status = 'rejected'", "decided_by = gen_random_uuid()"],
)
def test_an_approved_version_cannot_be_reopened_or_rewritten(world, change):
    done = approved(world, ADMIN, "lexicon", TERM)
    db, org = world["database"], world["org"]
    with pytest.raises(psycopg.errors.CheckViolation), db.app_scope(org.id) as conn:
        conn.execute(
            f"UPDATE organization.knowledge_versions SET {change} WHERE id = %s",  # noqa: S608
            (done["id"],),
        )
    for sql in ("DELETE FROM organization.knowledge_versions",
                "UPDATE organization.knowledge_versions SET content_enc = ''"):  # fmt: skip
        with pytest.raises(psycopg.errors.InsufficientPrivilege), db.app_scope(org.id) as conn:
            conn.execute(sql)


def test_one_name_belongs_to_one_approved_term(world):
    approved(world, ADMIN, "lexicon", TERM)
    other = {"term_ar": "الشركاء", "definition_ar": "جهات", "synonyms_ar": ["المتعاملون"]}
    draft = saved(world, ADMIN, "lexicon", other)
    detail = decided(world, REVIEWER, "lexicon", draft["id"], expect=409)
    assert detail["code"] == "term_taken" and "المستفيدون" in detail["message"]
    decided(world, REVIEWER, "lexicon", draft["id"], "reject", reason_ar="مرادف مكرر")
    assert decided(world, REVIEWER, "lexicon", draft["id"], expect=409)["code"] == "wrong_status"


def test_approved_synonyms_join_facts_in_reconciliation(world):
    a, b = upload(world), upload(world, "1.2.1")
    two = (claim(a, "10", fact="عدد الموظفين"), claim(b, "12", fact="عدد العاملين"))
    assert check(world, *two).json()["conflicts"] == []
    entry = {"term_ar": "عدد الموظفين", "definition_ar": "المعينون في نهاية الفترة",
             "synonyms_ar": ["عدد العاملين"]}  # fmt: skip
    draft = saved(world, ADMIN, "lexicon", entry)
    assert check(world, *two).json()["conflicts"] == []  # معلق: لا أثر له
    decided(world, REVIEWER, "lexicon", draft["id"])
    (found,) = check(world, *two).json()["conflicts"]
    assert found["fact_ar"] == "عدد الموظفين"
    assert found["names_ar"] == ["عدد العاملين", "عدد الموظفين"]
    assert [v["value"] for v in found["values"]] == ["10", "12"]


# --- الدروس وتنبيه التشابه ---


def test_a_similar_stalled_initiative_raises_an_alert_with_reasons_and_source(world):
    query = {"title_ar": "مبادرة رقمنة خدمة المتعامل"}
    assert call(world, OWNER, "POST", "lessons/similar", query).json()["status"] == (
        "nothing_to_compare"
    )
    draft = saved(world, OWNER, "lessons", LESSON)
    assert call(world, OWNER, "POST", "lessons/similar", query).json()["compared"] == 0
    known = decided(world, REVIEWER, "lessons", draft["id"])
    validate("lesson", known)
    approved(world, OWNER, "lessons", {**LESSON, "title_ar": "حفل التكريم السنوي",
                                       "description_ar": "تنظيم الفعالية"})  # fmt: skip
    out = call(world, OWNER, "POST", "lessons/similar", query).json()
    assert (out["status"], out["compared"], out["threshold"]) == ("alert", 2, "0.60")
    (alert,) = out["alerts"]
    assert alert["lesson_id"] == known["id"] and alert["level"] == "caution"
    assert (alert["score"], alert["compared"]) == ("1.00", "title")
    assert alert["shared_words"] == ["رقمنه", "خدمه", "المتعامل"]
    for part in ("2024-Q3", "غياب الربط بين الأنظمة", "الربط قبل الإطلاق", "تقرير إغلاق المبادرة"):
        assert part in alert["message_ar"]
    again = call(world, OWNER, "POST", "lessons/similar", query).json()
    assert again == out
    none = call(world, OWNER, "POST", "lessons/similar", {"title_ar": "صيانة مباني الفروع"}).json()
    assert none["status"] == "none_found" and none["alerts"] == []
    short = call(world, OWNER, "POST", "lessons/similar", {"title_ar": "مبادرة"}).json()
    assert short["status"] == "text_too_short"
    assert call(world, OWNER, "POST", "lessons/similar", {"title": "س"}).status_code == 422


def test_recording_a_lesson_reports_similar_ones_but_not_itself(world):
    known = approved(world, OWNER, "lessons", LESSON)
    r = call(world, OWNER, "POST", "lessons", {**LESSON, "outcome": "succeeded"}).json()
    assert [a["lesson_id"] for a in r["similar"]["alerts"]] == [known["id"]]
    revised = call(world, OWNER, "PUT", f"lessons/{known['entry_id']}", LESSON).json()
    assert revised["similar"]["status"] == "nothing_to_compare"
    out = call(world, OWNER, "GET", "lessons", similar_to=r["entry"]["id"]).json()
    assert [a["lesson_id"] for a in out["alerts"]] == [known["id"]]
    assert call(world, OWNER, "GET", "lessons", similar_to=known["id"]).json()["compared"] == 0
    missing = call(world, OWNER, "GET", "lessons", similar_to=str(uuid.uuid4()))
    assert missing.status_code == 404


def test_a_success_is_information_and_a_note_has_no_outcome(world):
    approved(world, OWNER, "lessons", {**LESSON, "outcome": "succeeded", "period": None,
                                       "recommendation_ar": None})  # fmt: skip
    note = {k: v for k, v in LESSON.items() if k != "outcome"}
    approved(world, OWNER, "lessons", {**note, "lesson_kind": "assessor_note"})
    out = call(world, OWNER, "POST", "lessons/similar", {"title_ar": LESSON["title_ar"]}).json()
    assert {(a["lesson_kind"], a["level"]) for a in out["alerts"]} == {
        ("initiative", "information"), ("assessor_note", "caution")}  # fmt: skip


def test_the_cited_evidence_must_be_readable_live_and_approved(world):
    item = upload(world, decision=None)
    cited = {**LESSON, "source_evidence_item_id": item}
    draft = saved(world, OWNER, "lessons", cited)
    assert decided(world, REVIEWER, "lessons", draft["id"], expect=409)["code"] == (
        "source_not_approved"
    )
    decide(world, item)
    assert decided(world, REVIEWER, "lessons", draft["id"])["source_evidence_item_id"] == item
    rejected = upload(world, decision="reject")
    for source, code in ((rejected, 409), (str(uuid.uuid4()), 404)):
        body = {**LESSON, "source_evidence_item_id": source}
        assert call(world, OWNER, "POST", "lessons", body).status_code == code
    ledger, world["http"].app.state.evidence = world["http"].app.state.evidence, None
    r = call(world, OWNER, "POST", "lessons", cited)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "evidence_unavailable")
    world["http"].app.state.evidence = ledger


def test_a_department_grant_records_for_its_unit_only(world):
    unit, elsewhere = world["units"]["S1.D1"], world["units"]["S1.D2"]
    who = person(world["org"], CONTRIBUTOR, f"unit:{unit}")
    child = {**LESSON, "unit_id": world["units"]["S1.D1.C1"]}
    r = call(world, who, "POST", "lessons", child)
    assert r.status_code == 201 and r.json()["similar"] is None  # لا يقرأ دروس المستأجر كله
    entry = r.json()["entry"]
    assert call(world, who, "POST", "lessons", {**LESSON, "unit_id": elsewhere}).status_code == 403
    assert call(world, who, "POST", "lessons", LESSON).status_code == 403
    assert call(world, who, "GET", "lessons").status_code == 403
    path = f"lessons/{entry['entry_id']}"
    outsider = person(world["org"], CONTRIBUTOR, f"unit:{elsewhere}")
    moved = {**LESSON, "unit_id": elsewhere}
    assert call(world, outsider, "PUT", path, moved).status_code == 403  # وحدته السابقة
    here = person(world["org"], REVIEWER, f"unit:{unit}")
    there = person(world["org"], REVIEWER, f"unit:{elsewhere}")
    decided(world, there, "lessons", entry["id"], expect=403)
    decided(world, here, "lessons", entry["id"])
    ghost = {**LESSON, "unit_id": str(uuid.uuid4())}
    assert call(world, OWNER, "POST", "lessons", ghost).status_code == 404


# --- الملف القيادي ---


def test_a_persona_is_explicit_masked_encrypted_and_approved_with_its_source(world):
    db, org = world["database"], world["org"]
    someone = world["people"]["E-S1"]
    draft = saved(world, ADMIN, "personas", PERSONA, someone)
    validate("executive-persona", draft)
    assert draft["entry_id"] == someone and draft["preferences"]["legal_risks"] is None
    assert decided(world, ADMIN, "personas", draft["id"], expect=422)["errors"][0]["field"] == (
        "approval_source"
    )
    done = decided(world, ADMIN, "personas", draft["id"], approval_source="office")
    assert (done["status"], done["approval_source"]) == ("approved", "office")
    (shown,) = call(world, ADMIN, "GET", "personas").json()["items"]
    assert shown["preferences"]["delivery_ar"] == "قبل الاجتماع بخمس دقائق"
    reads = len(audits(db, org, "org.personal_read"))
    for role in (REVIEWER, OWNER, CONTRIBUTOR):
        (hidden,) = call(world, role, "GET", "personas").json()["items"]
        assert hidden["preferences"] == "***" and hidden["entry_id"] == someone
        validate("executive-persona", hidden)
    assert len(audits(db, org, "org.personal_read")) == reads
    call(world, ADMIN, "GET", "personas")
    assert len(audits(db, org, "org.personal_read")) == reads + 1
    (trail,) = audits(db, org, "org.persona_decided")
    assert trail[1]["approval_source"] == "office" and "دقائق" not in str(trail)
    with db.app_scope(org.id) as conn:
        ((blob,),) = conn.execute(
            "SELECT content_enc FROM organization.knowledge_versions"
        ).fetchall()
    assert "قبل الاجتماع".encode() not in bytes(blob) and b"brief" not in bytes(blob)
    decided(world, ADMIN, "personas", done["id"], "retire", reason_ar="بطلب صاحبه")
    (gone,) = call(world, REVIEWER, "GET", "personas", status="retired").json()["items"]
    assert gone["reason_ar"] == "***"


def test_a_persona_needs_a_person_of_the_graph(world):
    r = call(world, ADMIN, "PUT", f"personas/{uuid.uuid4()}", PERSONA)
    assert r.status_code == 404
    assert call(world, ADMIN, "POST", "personas", PERSONA).status_code == 405


# --- الصلاحيات والعزل والحجب ---

SCOPES = {"tenant": "tenant", "criterion": "ADGPEM-SYN:1.1"}
HOLDS = {
    ADMIN: {"read", "lexicon", "personas", "personas/approve"},
    OWNER: {"read", "lessons"},
    CONTRIBUTOR: {"read", "lessons"},
    REVIEWER: {"read", "lexicon/approve", "lessons/approve"},
    None: set(),
}


@pytest.mark.parametrize(("role", "scope"), list(itertools.product([None, *Role], SCOPES)))
def test_permission_matrix(world, role, scope):
    someone = world["people"]["E-S1"]
    drafts = {
        "lexicon": saved(world, ADMIN, "lexicon", TERM),
        "lessons": saved(world, OWNER, "lessons", LESSON),
        "personas": saved(world, ADMIN, "personas", PERSONA, someone),
    }
    who = person(world["org"], role, SCOPES[scope])
    held = HOLDS[role] if scope == "tenant" else set()
    for path in drafts:
        r = call(world, who, "GET", path, status="pending")
        assert r.status_code == (200 if "read" in held else 403), path
    r = call(world, who, "POST", "lessons/similar", {"title_ar": "رقمنة الخدمات"})
    assert r.status_code == (200 if "read" in held else 403)
    for path, draft in drafts.items():
        extra = {"approval_source": "owner"} if path == "personas" else {}
        body = {"decision": "approve", **extra}
        r = call(world, who, "POST", f"{path}/{draft['id']}/decision", body)
        assert r.status_code == (200 if f"{path}/approve" in held else 403), path
        gone = call(world, who, "POST", f"{path}/{uuid.uuid4()}/decision", body)
        assert gone.status_code == (404 if f"{path}/approve" in held else 403), path
    writes = {"lexicon": TERM, "lessons": LESSON, "personas": PERSONA}
    for path, body in writes.items():
        r = call(world, who, "PUT", f"{path}/{drafts[path]['entry_id']}", body)
        assert r.status_code == (200 if path in held else 403), path


def test_another_tenant_sees_and_changes_nothing(world):
    term = approved(world, ADMIN, "lexicon", TERM)
    known = approved(world, OWNER, "lessons", LESSON)
    other = world["other"]
    admin, reviewer = person(other, ADMIN), person(other, REVIEWER)
    owner = person(other, OWNER)
    for path in ("lexicon", "lessons", "personas"):
        assert call(world, admin, "GET", path).json()["total"] == 0
    assert call(world, admin, "PUT", f"lexicon/{term['entry_id']}", TERM).status_code == 404
    persona = call(world, admin, "PUT", f"personas/{world['people']['E-S1']}", PERSONA)
    assert persona.status_code == 404
    decided(world, reviewer, "lessons", known["id"], "retire", 404, reason_ar="س")
    out = call(world, owner, "POST", "lessons/similar", {"title_ar": LESSON["title_ar"]}).json()
    assert out["status"] == "nothing_to_compare"
    foreign = {**LESSON, "unit_id": world["units"]["S1"]}
    assert call(world, owner, "POST", "lessons", foreign).status_code == 404


def test_requests_are_refused_whole_with_arabic_messages_and_audited(world):
    db, org = world["database"], world["org"]
    r = call(world, ADMIN, "POST", "lexicon", {"term_ar": "س", "x": 1})
    detail = r.json()["detail"]
    assert r.status_code == 422 and [e["field"] for e in detail["errors"]] == ["x", "definition_ar"]
    (refused,) = audits(db, org, "org.write_rejected")
    assert refused[1] == {"operation": "lexicon", "code": "invalid_request", "errors": 2}
    for bad in ({"status": "live"}, {"limit": 0}, {"limit": 201}, {"offset": -1}):
        page = call(world, ADMIN, "GET", "lexicon", **bad)
        assert (page.status_code, page.json()["detail"]["code"]) == (422, "invalid_page")
    draft = saved(world, ADMIN, "lexicon", TERM)
    for body in ({"decision": "maybe"}, {"decision": "reject"},
                 {"decision": "approve", "reason_ar": "س"},
                 {"decision": "approve", "approval_source": "owner"}):  # fmt: skip
        path = f"lexicon/{draft['id']}/decision"
        assert call(world, REVIEWER, "POST", path, body).status_code == 422, body


def test_an_expired_licence_reads_but_does_not_write(world):
    approved(world, ADMIN, "lexicon", TERM)
    world["http"].app.state.licensing.state = LicenseState.EXPIRED
    assert call(world, ADMIN, "GET", "lexicon").json()["total"] == 1
    assert call(world, ADMIN, "POST", "lexicon", TERM).status_code == 403
    assert audits(world["database"], world["org"], "org.write_rejected")[-1][1]["code"] == (
        "license_expired"
    )


def test_everything_waits_for_the_contracts(setup, without_knowledge_contracts):
    world = setup
    for path, who, body in (("lexicon", ADMIN, TERM), ("lessons", OWNER, LESSON)):
        for r in (call(world, who, "GET", path), call(world, who, "POST", path, body)):
            assert r.status_code == 409 and r.json()["detail"]["code"] == "contract_pending"
    assert check(world).status_code == 200  # المطابقة تعمل بقاموس فارغ


# --- صندوق الاعتماد (T-211-cont) ---


class Inbox:
    """خدمة المعرفة كما يبنيها ``main``."""

    def __init__(self, world):
        self.world, self.org = world, world["org"]
        self.service = KnowledgeService(
            world["http"].app.state.evidence, KnowledgeSettings.from_defaults())  # fmt: skip

    def __call__(self, who, kind):
        who = person(self.org, who) if isinstance(who, Role) else who
        return waiting(self.world["database"], self.service, who, kind)


def test_pending_knowledge_waits_for_who_may_approve_it(world):
    inbox = Inbox(world)
    both = Subject(uuid.uuid4(), world["org"].id, frozenset(map(Grant, (ADMIN, OWNER, REVIEWER))),
                   LicenseState.ACTIVE)  # fmt: skip
    term = saved(world, both, "lexicon", TERM)
    lesson = saved(world, both, "lessons", LESSON)
    assert ids(inbox(both, "lexicon")) == (set(), 1) == ids(inbox(both, "lesson"))
    [[item], own] = inbox(REVIEWER, "lexicon")
    assert (item["id"], item["title_ar"], own) == (term["id"], TERM["term_ar"], 0)
    assert "المتعاملون" in item["text_ar"]
    [[item], _] = inbox(REVIEWER, "lesson")
    assert item["id"] == lesson["id"] and LESSON["reasons_ar"] in item["text_ar"]
    assert inbox(CONTRIBUTOR, "lexicon") == ([], 0)
    decided(world, REVIEWER, "lexicon", term["id"])
    decided(world, REVIEWER, "lessons", lesson["id"], "reject", reason_ar="بلا مصدر")
    assert inbox(REVIEWER, "lexicon") == ([], 0) == inbox(REVIEWER, "lesson")


def test_a_leader_profile_waits_without_its_content_or_owner(world):
    who = next(iter(world["people"].values()))
    made = saved(world, ADMIN, "personas", PERSONA, who)
    [[item], _] = Inbox(world)(ADMIN, "persona")
    assert set(item) == {"id", "since", "title_ar"} and item["id"] == made["id"]
    assert PERSONA["delivery_ar"] not in str(item) and who not in str(item)

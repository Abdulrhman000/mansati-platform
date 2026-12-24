# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-116-cont على PostgreSQL حقيقي (C4، C35؛ DS-02.R003، DS-01.R004): لا رقم متعارض يصل إلى مسودة
قبل قرار بشري (بطلب الصياغة و ``LedgerLookup`` الفعليين)، والدمج والتسمية من أولهما إلى آخرهما
بتدقيق وتاريخ باق، وفصل المهام، وإعادة الفتح، والمسودات القائمة، ومصفوفة الصلاحيات، والعزل،
والسباق."""

from __future__ import annotations

import itertools
import re
import threading
import uuid
from datetime import timedelta

import psycopg
import pytest

from app.cockpit.api import CockpitService, Ports
from app.drafting.api import run_gates
from app.evidence.api import (
    EvidenceConflict,
    EvidenceIndex,
    EvidenceInvalid,
    EvidenceNotFound,
    LedgerLookup,
)
from app.identity.api import TenantMarkets
from app.organization.knowledge import KnowledgeConflict, KnowledgeService, KnowledgeSettings
from app.organization.reconciliation import Reconciliation, ReconciliationSettings
from app.policy.api import PermissionDenied, Role, Subject
from app.shared.contracts import validate
from tests.drafting_helpers import drafting
from tests.evidence_helpers import ACTIVE, KEY, OTHER_KEY, T0, audits, person
from tests.integration.test_drafting_pg import (
    body,
    decide,
    draft_id,
    drafted,
    output,
    owner,
    refused,
    reviewer,
    rules,
    world,  # noqa: F401 - مثبّت بسجل الادعاء والهيكل
)
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_gap_engine_pg import (
    ROLES,
    SCOPES,
    _as,
    detect,
    http,  # noqa: F401 - مثبّت
)
from tests.proposed_contracts import proposed_conflicts, without_conflicts  # noqa: F401

NAME = "رضا المتعاملين"
MARK = re.compile(r"\[\[.*?\]\]")  # معرّف عشوائي قد يحوي الرقم المبحوث عنه
METHOD = {"formula_ar": "الراضون على المستجيبين", "source_ar": "استبيان سنوي"}


@pytest.fixture(autouse=True)
def _wired(request):
    """كل الاختبارات بالمقترح إلا ما يطلب العقود قبله."""
    if "without_conflicts" not in request.fixturenames:
        request.getfixturevalue("proposed_conflicts")


def series(database, world, values, code="1.1.1", name=NAME, approve=True, who=None, **fields):
    """سلسلة بدليل مصدرها؛ يعيد (السلسلة، دليلها، ملف المصدر)."""
    svc, who = world["svc"], who or person(world["org"], Role.EVIDENCE_CONTRIBUTOR)
    source = str(approved(database, world, code=code))
    made = run(database, svc.create_series, who, {
        "subcriterion_id": str(world["nodes"][code].id), "name_ar": name, "unit": "percent",
        "direction": "higher_is_better", **fields})  # fmt: skip
    run(database, svc.add_values, who, uuid.UUID(made["id"]), {"values": [
        {"period": p, "value": v, "source_evidence_item_id": source}
        for p, v in values.items()]})  # fmt: skip
    item = uuid.UUID(made["evidence_id"])
    if approve:
        run(database, svc.submit, who, item)
        run(database, svc.approve, reviewer(world), item)
    return made["id"], item, uuid.UUID(source)


def clash(database, world, first="85", second="80", **fields):
    """إدارتان ورقمان للمؤشر والفترة نفسيهما، في معيارين."""
    a = series(database, world, {"2025": first}, **fields)
    b = series(database, world, {"2025": second}, code="1.2.1", **fields)
    return a, b


def judge(world, scope="tenant", **kw):
    """مراجع مستخدم حقيقي: قاعدة البيانات تطلبه في القرار."""
    return person(world["org"], Role.REVIEWER, scope, user=world["org"].admin_id, **kw)


def listed(database, world, who=None, state="open"):
    return run(database, world["svc"].list_conflicts, who or judge(world), state)


def only(database, world, state="open"):
    [found] = listed(database, world, state=state)["items"]
    return found


def merge(conflict, series_id, value="85", **changes):
    definition = {**METHOD, "frequency": "annual", "owner_unit_id": changes.pop("unit", None)}
    return {"outcome": "merge", "revision": conflict["revision"], "reason_ar": "القياس نفسه",
            "adopted_series_id": series_id, "values": [{"period": "2025", "value": value}],
            "definition": definition, **changes}  # fmt: skip


def rename(conflict, **names):
    return {"outcome": "rename", "revision": conflict["revision"], "reason_ar": "عينتان مختلفتان",
            "names": [{"series_id": i, "name_ar": n} for i, n in names.items()]}  # fmt: skip


def resolve(database, world, conflict, decision, who=None):
    return run(database, world["svc"].decide_conflict, who or judge(world),
               uuid.UUID(conflict["id"]), decision, "10.0.0.7")  # fmt: skip


def unit(database, world):
    with database.app_scope(world["org"].id) as conn:
        return str(conn.execute("SELECT id FROM organization.units ORDER BY code").fetchone()[0])


def entry(database, world, item):
    return run(database, world["svc"].get, judge(world), item)


def codes(database, world, item, number="85"):
    text = f"بلغ الرضا {number} [[EV:{item}]]."
    out = run_gates(world["org"].id, text, LedgerLookup(database.app_conn),
                    TenantMarkets(database.app))  # fmt: skip
    messages = [f["message_ar"] for f in out.gate_findings() if f["rule_id"].startswith("PC")]
    return [f.code for f in out.provenance.findings], " ".join(messages)


def error(kind, code, fn, *args, **kwargs):
    with pytest.raises(kind) as err:
        fn(*args, **kwargs)
    assert err.value.code == code, err.value.message
    return err.value.message


# --- (أ) لا رقم متعارض يصل إلى مسودة ---


def test_no_conflicting_number_reaches_a_draft_before_a_human_decides(database, world):
    a = series(database, world, {"2025": "85"})
    assert codes(database, world, a[1]) == ([], "")
    b = series(database, world, {"2025": "80"}, code="1.2.1")
    # الدليلان مجمدان، ولم تتغير حالة أي منهما
    for item in (a[1], b[1]):
        got = entry(database, world, item)
        assert got["evidence"]["status"] == "approved" and got["evidence"]["superseded_by"] is None
        assert (got["disputed"], got["counted"], got["suspended"]) == (True, False, False)
    found, message = codes(database, world, a[1])
    assert found == ["PC-004"] and "محل تعارض" in message and "يحسمه مراجع" in message
    facts = LedgerLookup(database.app_conn).facts(world["org"].id, {a[1], b[1]})
    assert {f.status for f in facts.values()} == {"disputed"}
    # طلب الصياغة الفعلي: البند له دليل ملف محتسب، فتُكتب المسودة بلا المؤشر ومعها سبب استبعاده
    service, view, who = drafted(database, world)
    assert view["draft"]["evidence_item_ids"] == [str(a[2])]
    assert view["draft"]["status"] == "awaiting_review"
    first = run(database, service.request, who, body(world))
    [left] = first["excluded_evidence"]
    assert left["reason"] == "disputed" and NAME in left["message_ar"]
    # ومحرر يكتب الرقم بيده، بوسم السلسلة أو بوسم ملفها المعتمد: يُرفض
    for cited in (a[1], a[2]):
        text = f"سجل المؤشر القيمة 85 [[EV:{cited}]] في الفترة."
        fresh = drafted(database, world)[1]
        got = run(database, service.edit, who, draft_id(fresh), {"text_ar": text, "revision": 1})
        assert got["draft"]["status"] != "awaiting_review"
        assert "PC-004" in rules(got)


def test_a_node_whose_only_number_is_disputed_gets_a_refusal_that_says_who_decides(database, world):
    a, _ = clash(database, world)
    with database.owner_conn() as conn:  # لا دليل آخر للبند: يبقى المؤشر وحده
        conn.execute("ALTER TABLE evidence.items DISABLE TRIGGER USER")
        conn.execute("UPDATE evidence.items SET superseded_by = %s WHERE id = %s", (a[1], a[2]))
        conn.execute("ALTER TABLE evidence.items ENABLE TRIGGER USER")
    service, model, _ = drafting(database, world)
    message = error(Exception, "evidence_disputed", run, database, service.request, owner(world),
                    body(world))  # fmt: skip
    assert "محل تعارض" in message and "مراجع" in message and model.calls == []


def test_a_dispute_between_the_request_and_the_job_removes_the_number(database, world):
    a = series(database, world, {"2025": "85"})
    service, model, _ = drafting(database, world)
    queued = run(database, service.request, owner(world), body(world))
    assert str(a[1]) in queued["draft"]["evidence_item_ids"]
    series(database, world, {"2025": "80"}, code="1.2.1")
    run(database, service.generate, world["org"].id, draft_id(queued))
    sent = str(model.calls)
    assert str(a[1]) not in sent and str(a[2]) in sent
    text = run(database, service.get, owner(world), draft_id(queued))["draft"]["text_ar"]
    assert "85" not in MARK.sub("", text)


def test_data_from_before_the_feature_is_scanned_before_the_first_draft(database, world):
    a, _ = clash(database, world)
    with database.owner_conn() as conn:  # كأن السلسلتين اعتُمدتا قبل الهجرة 0047
        for table in ("conflict_sources", "conflicts", "conflict_scans"):
            sql = f"DELETE FROM evidence.{table} WHERE tenant_id = %s"  # noqa: S608
            conn.execute(sql, (world["org"].id,))
    assert entry(database, world, a[1])["counted"]
    drafted(database, world)
    assert entry(database, world, a[1])["disputed"] and only(database, world)["state"] == "open"


# --- ما يُعد تعارضاً ---


def test_only_approved_numbers_of_the_same_fact_and_period_conflict(database, world):
    series(database, world, {"2024": "70", "2025": "85"})
    series(database, world, {"2025": "0.85"}, unit="ratio", code="1.2.1")  # القيمة نفسها
    series(database, world, {"2023": "60"}, code="1.2.1")  # فترة أخرى
    series(database, world, {"2025": "10"}, name="عدد الزيارات")
    pending = series(database, world, {"2025": "99"}, approve=False)
    assert listed(database, world)["total"] == 0
    assert audits(database, world["org"], "evidence.conflict_opened") == []
    contributor = person(world["org"], Role.EVIDENCE_CONTRIBUTOR)
    run(database, world["svc"].submit, contributor, pending[1])
    run(database, world["svc"].approve, reviewer(world), pending[1])
    found = only(database, world)
    # كل من يحمل الفترة المختلف عليها طرف؛ وصاحب الفترة الأخرى لا
    assert found["revision"] == 3 and [p["period"] for p in found["periods"]] == ["2025"]
    assert [(v["value"], v["unit"]) for v in found["periods"][0]["values"]] == [
        ("85", "percent"), ("99", "percent")]  # fmt: skip


def test_a_conflict_says_where_each_number_came_from(database, world):
    base = {"period": "2024", "value": "70"}
    fields = {"methodology": METHOD, "target": "90"}
    a = series(database, world, {"2025": "85"}, **fields)
    b = series(database, world, {"2025": "80", "2026": "81"}, code="1.2.1")
    found = only(database, world)
    assert found["fact_ar"] == NAME and found["reason"] == "values_differ"
    by = {x["kpi_series_id"]: x for v in found["periods"][0]["values"] for x in v["sources"]}
    assert set(by) == {a[0], b[0]} and base  # مصدر كل رقم ومعياره
    for sid, item, source in (a, b):
        assert by[sid]["evidence_item_id"] == str(item)
        assert by[sid]["cited_evidence_id"] == str(source) and by[sid]["name_ar"] == NAME
    kpis = {k["series_id"]: k for k in found["kpis"]}
    assert kpis[a[0]]["missing_ar"] == ["دورية القياس", "خط الأساس", "المالك (وحدة أو وظيفة)"]
    assert "معادلة القياس" in kpis[b[0]]["missing_ar"]
    assert {d["field"] for d in found["differences_ar"]} == {
        "formula_ar", "source_ar", "target", "periods"}  # fmt: skip
    assert found["decider"]["roles"] == ["reviewer"] and found["decider"]["can_decide"]
    assert found["decision"] is None


def test_a_third_source_joins_the_open_conflict_and_the_reader_must_read_again(database, world):
    a, _ = clash(database, world)
    before = only(database, world)
    c = series(database, world, {"2025": "85"})  # يوافق أحدهما، ويبقى الأصل للقرار
    after = only(database, world)
    assert after["id"] == before["id"] and (before["revision"], after["revision"]) == (2, 3)
    assert entry(database, world, c[1])["disputed"]
    error(EvidenceConflict, "conflict_changed", resolve, database, world, before,
          merge(before, a[0], unit=unit(database, world)))  # fmt: skip


def test_an_approved_synonym_opens_the_conflict_it_reveals(database, world):
    a = series(database, world, {"2025": "85"})
    b = series(database, world, {"2025": "80"}, name="سعادة المراجعين", code="1.2.1")
    assert listed(database, world)["total"] == 0
    lexicon = KnowledgeService(world["svc"], KnowledgeSettings.from_defaults(), clock=lambda: T0)
    term = {"term_ar": NAME, "definition_ar": "نسبة الراضين", "synonyms_ar": ["سعادة المراجعين"]}
    saved = run(database, lexicon.save, world["org"].admin(), "lexicon", term)["entry"]
    assert listed(database, world)["total"] == 0  # المعلّق لا أثر له
    run(database, lexicon.decide, reviewer(world), "lexicon", uuid.UUID(saved["id"]),
        {"decision": "approve"})  # fmt: skip
    found = only(database, world)
    assert set(found["names_ar"]) == {NAME, "سعادة المراجعين"}
    assert entry(database, world, a[1])["disputed"] and entry(database, world, b[1])["disputed"]


# --- (ب) المؤشر نفسه: دمج ---


def test_merge_from_the_alert_to_new_drafts(database, world):
    a, b = clash(database, world)
    found, owner_unit = only(database, world), unit(database, world)
    done = resolve(database, world, found, merge(found, a[0], unit=owner_unit))
    assert done["opened"] == []
    decision = done["conflict"]["decision"]
    assert decision["outcome"] == "merge" and decision["adopted_evidence_id"] == str(a[1])
    assert decision["values"] == [{"period": "2025", "value": "85", "unit": "percent",
                                   "evidence_item_id": str(a[1]),
                                   "cited_evidence_id": str(a[2])}]  # fmt: skip
    assert decision["owner"] == {"unit_id": owner_unit, "position_id": None}
    assert decision["definition"]["frequency"] == "annual"
    assert decision["definition"]["formula_ar"] == METHOD["formula_ar"]
    assert decision["definition"]["missing_ar"] == ["خط الأساس", "المستهدف"]
    # المعتمد يُحتسب، والآخر باق بحالته وقيمه ولا يُحتسب
    won, lost = entry(database, world, a[1]), entry(database, world, b[1])
    assert won["counted"] and not won["disputed"]
    assert lost["evidence"]["status"] == "approved" and lost["not_adopted"]
    assert not lost["counted"] and not lost["disputed"]
    assert lost["kpi_series"]["values"][0]["value"] == "80"
    assert codes(database, world, a[1]) == ([], "")
    for cited in (b[1], b[2]):  # بوسم السلسلة أو بوسم ملفها
        got, message = codes(database, world, cited, "80")
        assert got == ["PC-004"] and "لصالح مصدر آخر" in message
    # مسودة جديدة: بند المعتمد يحمل رقمه، وبند الآخر بلا رقمه
    _, view, _ = drafted(database, world)
    assert (
        "85" in MARK.sub("", view["draft"]["text_ar"])
        and view["draft"]["status"] == "awaiting_review"
    )
    _, other, _ = drafted(database, world, code="1.2.1")
    assert "80" not in MARK.sub("", other["draft"]["text_ar"])
    # التدقيق والحدث: معرّفات وأعداد
    [opened] = audits(database, world["org"], "evidence.conflict_opened")
    [resolved] = audits(database, world["org"], "evidence.conflict_resolved")
    assert opened[2] == resolved[2] == found["id"] and opened[1]["sources"] == 2
    assert resolved[1]["outcome"] == "merge" and resolved[1]["adopted_evidence_id"] == str(a[1])
    assert "85" not in str(opened[1]["sources"]) and "القياس نفسه" not in str(resolved[1])
    with database.owner_conn() as conn:
        events = conn.execute(
            "SELECT event_type FROM audit.domain_events WHERE tenant_id = %s"
            " AND event_type LIKE 'evidence.conflict%%' ORDER BY seq",
            (world["org"].id,),
        ).fetchall()
    assert [e[0] for e in events] == ["evidence.conflict_opened", "evidence.conflict_resolved"]
    # مطابقة T-116 لا تعرض المحسوم تعارضاً
    check = Reconciliation(world["svc"], ReconciliationSettings.from_defaults()).check
    assert run(database, check, judge(world), {})["status"] == "none_found"
    assert listed(database, world)["total"] == 0 and only(database, world, "resolved")
    error(EvidenceConflict, "already_decided", resolve, database, world, found,
          merge(found, b[0], "80", unit=owner_unit))  # fmt: skip


def test_the_merge_form_names_what_is_missing_and_invents_nothing(database, world):
    a, b = clash(database, world)
    found, owner_unit = only(database, world), unit(database, world)

    def bad(code, **changes):
        decision = {**merge(found, a[0], unit=owner_unit), **changes}
        return error(EvidenceInvalid, code, resolve, database, world, found, decision)

    message = bad("definition_incomplete", definition={})
    for label in ("معادلة القياس", "مصدر البيانات", "دورية القياس", "المالك"):
        assert label in message
    full = {**METHOD, "frequency": "annual", "owner_unit_id": owner_unit}
    assert "2025" in bad("values_incomplete", values=[])
    bad("values_incomplete", values=[{"period": "2024", "value": "85"}])
    bad("value_not_in_series", values=[{"period": "2025", "value": "82.5"}])  # متوسط: لا يُخترع
    bad("value_not_in_series", values=[{"period": "2025", "value": "80"}])
    bad("duplicate_period", values=[{"period": "2025", "value": "85"}] * 2)
    bad("invalid_values", values="85")
    bad("invalid_adopted_series", adopted_series_id=str(uuid.uuid4()))
    bad("invalid_adopted_series_id", adopted_series_id=None)
    bad("invalid_definition", definition=[])
    bad("invalid_frequency", definition={**full, "frequency": "أحياناً"})
    bad("one_owner", definition={**full, "owner_position_id": str(uuid.uuid4())})
    bad("invalid_owner", definition={**full, "owner_unit_id": str(uuid.uuid4())})
    bad("invalid_owner", definition={k: v for k, v in full.items() if k != "owner_unit_id"}
        | {"owner_position_id": str(uuid.uuid4())})  # fmt: skip
    bad("unknown_field", definition={**full, "owner_person": "اسم"})
    bad("unknown_field", names=[])
    bad("unknown_field", extra=1)
    bad("invalid_reason_ar", reason_ar=" ")
    bad("invalid_reason_ar", reason_ar="لا")
    bad("invalid_outcome", outcome="اختر لي")
    assert only(database, world)["state"] == "open" and entry(database, world, b[1])["disputed"]


def test_the_documented_method_fills_the_form_and_a_position_may_own(database, world):
    a = series(database, world, {"2025": "85"}, methodology=METHOD)
    series(database, world, {"2025": "80"}, code="1.2.1")
    with database.app_scope(world["org"].id) as conn:
        position = str(conn.execute("SELECT id FROM organization.positions").fetchone()[0])
    found = only(database, world)
    definition = {"frequency": "quarterly", "owner_position_id": position}
    done = resolve(database, world, found, merge(found, a[0], definition=definition))
    decision = done["conflict"]["decision"]
    assert decision["definition"]["source_ar"] == METHOD["source_ar"]
    assert decision["owner"] == {"unit_id": None, "position_id": position}


# --- (ب) مؤشران مختلفان: تسمية ---


def test_rename_makes_both_count_again_and_keeps_both_names(database, world):
    a, b = clash(database, world)
    found, new = only(database, world), "رضا المتعاملين عن القنوات الرقمية"
    done = resolve(database, world, found, rename(found, **{b[0]: new}))
    decision = done["conflict"]["decision"]
    assert decision["renames"] == [{"series_id": b[0], "old_name_ar": NAME, "new_name_ar": new}]
    assert decision["owner"] is None and done["opened"] == []
    for item in (a[1], b[1]):
        got = entry(database, world, item)
        assert got["counted"] and not got["disputed"] and not got["not_adopted"]
    renamed = entry(database, world, b[1])
    assert renamed["kpi_series"]["name_ar"] == new and renamed["evidence"]["title_ar"] == new
    validate("kpi-series", renamed["kpi_series"])
    with database.app_scope(world["org"].id) as conn:  # الصف الأصلي كما كُتب
        kept = conn.execute("SELECT name_ar FROM evidence.kpi_series WHERE id = %s", (b[0],))
        assert kept.fetchone()[0] == NAME
    assert codes(database, world, a[1]) == codes(database, world, b[1], "80") == ([], "")
    seen = []
    drafted(database, world, lambda c: seen.append(c) or output(c), code="1.2.1")
    [kpi] = [e["kpi"] for e in seen[0]["approved_evidence"] if e["kpi"]]
    assert kpi["name_ar"] == new and NAME not in {
        e["title_ar"] for e in seen[0]["approved_evidence"]
    }
    [event] = audits(database, world["org"], "evidence.conflict_resolved")
    assert event[1]["renamed"] == [b[0]]


def test_a_name_that_can_still_be_confused_is_refused(database, world):
    a, b = clash(database, world)
    series(database, world, {"2025": "7"}, name="زمن الانتظار", unit="days")
    found = only(database, world)

    def bad(code, names):
        decision = {**rename(found), "names": names}
        return error(EvidenceInvalid, code, resolve, database, world, found, decision)

    one = {"series_id": b[0]}
    bad("name_taken", [{**one, "name_ar": "رضا  المتعاملين"}])  # كتابة أخرى للاسم نفسه
    bad("name_taken", [{**one, "name_ar": "زمن الإنتظار"}])
    same = "رضا الزوار"
    bad("name_taken", [{**one, "name_ar": same}, {"series_id": a[0], "name_ar": same}])
    bad("invalid_names", [])
    bad("invalid_names", [{**one, "name_ar": "أ"}, {**one, "name_ar": "ب"}])
    bad("invalid_names", [{"series_id": str(uuid.uuid4()), "name_ar": "أ"}])
    bad("invalid_name_ar", [{**one, "name_ar": " "}])
    bad("unknown_field", [{**one, "name_ar": "أ", "value": "9"}])


def test_renaming_one_of_three_leaves_the_other_two_in_a_new_conflict(database, world):
    a, b = clash(database, world)
    c = series(database, world, {"2025": "70"})
    found = only(database, world)
    done = resolve(database, world, found, rename(found, **{c[0]: "رضا الموردين"}))
    [opened] = done["opened"]
    again = only(database, world)
    assert again["id"] == opened != found["id"] and again["reopens"] == found["id"]
    assert entry(database, world, c[1])["counted"]
    assert entry(database, world, a[1])["disputed"] and entry(database, world, b[1])["disputed"]


# --- إعادة الفتح ---


def test_new_evidence_against_a_resolved_value_opens_a_new_conflict(database, world):
    a, b = clash(database, world)
    first, owner_unit = only(database, world), unit(database, world)
    resolve(database, world, first, merge(first, a[0], unit=owner_unit))
    world["svc"]._clock = lambda: T0 + timedelta(hours=1)
    c = series(database, world, {"2025": "90"})
    second = only(database, world)
    assert second["id"] != first["id"] and second["reopens"] == first["id"]
    assert entry(database, world, a[1])["disputed"] and entry(database, world, c[1])["disputed"]
    assert entry(database, world, b[1])["not_adopted"]  # القرار السابق قائم في التاريخ
    [old] = listed(database, world, state="resolved")["items"]
    assert old["decision"]["adopted_evidence_id"] == str(a[1])
    resolve(database, world, second, merge(second, c[0], "90", unit=owner_unit))
    assert entry(database, world, c[1])["counted"]
    assert entry(database, world, a[1])["not_adopted"]
    assert listed(database, world, state="all")["total"] == 2
    agree = series(database, world, {"2025": "90"})
    assert entry(database, world, agree[1])["counted"] and listed(database, world)["total"] == 0


def test_a_corrected_replacement_joins_and_a_human_still_decides(database, world):
    a, b = clash(database, world)
    fixed = series(database, world, {"2025": "85"}, code="1.2.1")
    with database.owner_conn() as conn:
        conn.execute("ALTER TABLE evidence.items DISABLE TRIGGER USER")
        conn.execute("UPDATE evidence.items SET superseded_by = %s WHERE id = %s", (fixed[1], b[1]))
        conn.execute("ALTER TABLE evidence.items ENABLE TRIGGER USER")
    found = only(database, world)
    assert entry(database, world, fixed[1])["disputed"]
    owner_unit = unit(database, world)
    error(EvidenceInvalid, "invalid_adopted_series", resolve, database, world, found,
          merge(found, b[0], "80", unit=owner_unit))  # fmt: skip
    resolve(database, world, found, merge(found, a[0], unit=owner_unit))
    assert entry(database, world, a[1])["counted"]


# --- المسودات القائمة ---


def test_existing_drafts_are_flagged_with_the_reason(database, world):
    a = series(database, world, {"2025": "85"})
    service, view, who = drafted(database, world)
    assert view["draft"]["status"] == "awaiting_review" and view["flag_reasons"] == []
    _, by_file, _ = drafted(database, world, lambda c: output(
        c, text_ar=f"سجل المؤشر القيمة 85 [[EV:{a[2]}]]."))  # fmt: skip
    _, untouched, _ = drafted(database, world, lambda c: output(
        c, text_ar="تتوفر وثيقة للبند [[CL:C1]].",
        claims=[{**output(c)["claims"][0], "evidence": [str(a[2])]}],
        reasoning=[{"text_ar": "الدليل المرفق وثيقة للبند", "refs": ["CL:C1"]}]))  # fmt: skip
    b = series(database, world, {"2025": "80"}, code="1.2.1")

    def read(v):
        return run(database, service.get, who, draft_id(v))

    seen = read(view)
    assert seen["draft"]["flags"] == ["evidence_changed"]
    why = {r["evidence_item_id"]: r["reason"] for r in seen["flag_reasons"]}
    assert why == {str(a[1]): "disputed", str(a[2]): "disputed"}  # السلسلة، وملفها الذي يحمل الرقم
    assert read(by_file)["draft"]["flags"] == ["evidence_changed"]
    assert {r["evidence_item_id"] for r in read(by_file)["flag_reasons"]} >= {str(a[2])}
    assert read(untouched)["draft"]["flags"] == []  # يستند إلى الملف بلا الرقم
    message = error(Exception, "stale", decide, database, service, reviewer(world), view)
    assert "محل تعارض" in message
    found = only(database, world)
    resolve(database, world, found, merge(found, b[0], "80", unit=unit(database, world)))
    assert {r["reason"] for r in read(view)["flag_reasons"]} == {"not_adopted"}
    refused("stale", decide, database, service, reviewer(world), view)


def test_the_adopted_number_clears_its_draft_and_a_rename_flags_it(database, world):
    a = series(database, world, {"2025": "85"})
    service, view, who = drafted(database, world)
    b = series(database, world, {"2025": "80"}, code="1.2.1")
    found = only(database, world)
    resolve(database, world, found, merge(found, a[0], unit=unit(database, world)))
    seen = run(database, service.get, who, draft_id(view))
    assert seen["draft"]["flags"] == [] and seen["flag_reasons"] == []
    world["svc"]._clock = lambda: T0 + timedelta(hours=1)
    c = series(database, world, {"2025": "70"}, code="1.2.1")
    again = only(database, world)
    names = {a[0]: "رضا المتعاملين العام", c[0]: "رضا المتعاملين الرقمي"}
    resolve(database, world, again, rename(again, **names))
    seen = run(database, service.get, who, draft_id(view))
    [why] = seen["flag_reasons"]
    assert why["reason"] == "renamed" and names[a[0]] in why["message_ar"]
    assert entry(database, world, b[1])["not_adopted"]


# --- الفجوات والفهرس والدروس ---


def test_coverage_shows_the_effect_and_who_must_decide(database, world):
    req = str(world["nodes"]["1.1.1"].requirements[0].id)
    a = series(database, world, {"2025": "85"}, requirement_id=req)
    before = detect(database, world)
    assert before["suspension"] is None
    ticks = itertools.count(1)
    world["gaps"]._clock = lambda: T0 + timedelta(minutes=next(ticks))
    b = series(database, world, {"2025": "80"}, code="1.2.1")
    told = detect(database, world)["suspension"]
    full, low = before["coverage"]["coverage"], told["coverage"]["counted"]
    assert float(low) < float(full) and told["coverage"]["with_suspended"] == full
    items = {i["evidence_id"]: i for i in told["items"]}
    assert set(items) == {str(a[1]), str(b[1])}
    entry_ = items[str(a[1])]
    assert entry_["reason"] == "disputed" and entry_["conflict_ids"] == [
        only(database, world)["id"]
    ]
    assert entry_["reviewers"]["action"] == "evidence.conflict.resolve"
    assert "محل تعارض" in told["message_ar"] and "تغيّر نص بنودها" not in told["message_ar"]
    ready = run(database, world["svc"].readiness, owner(world), world["framework_id"])
    [node] = [n for n in ready["nodes"] if n["code"] == "1.1.1"]
    assert (node["requirements"][0]["approved"], node["requirements"][0]["suspended"]) == (0, 1)
    found = only(database, world)
    resolve(database, world, found, merge(found, b[0], "80", unit=unit(database, world)))
    after = detect(database, world)
    assert after["suspension"] is None and after["coverage"]["coverage"] == low
    with database.app_scope(world["org"].id) as conn:
        index = EvidenceIndex.load(conn, world["svc"].settings.index)
    rows = {r["id"]: r for r in index.frame.to_dicts()}
    assert not rows[str(a[1])]["current"] and rows[str(b[1])]["counted"]


def test_a_lesson_cannot_rest_on_a_disputed_or_losing_number(database, world):
    a, b = clash(database, world)
    knowledge = KnowledgeService.__new__(KnowledgeService)
    knowledge.ledger = world["svc"]

    def cite(item):
        with database.app_conn() as conn:
            knowledge._cited(conn, judge(world), {"source_evidence_item_id": str(item)}, None,
                             approved=True)  # fmt: skip

    def code(item):
        with pytest.raises(KnowledgeConflict) as err:
            cite(item)
        return err.value.code

    assert code(a[1]) == "source_disputed"
    found = only(database, world)
    resolve(database, world, found, merge(found, a[0], unit=unit(database, world)))
    cite(a[1])
    assert code(b[1]) == "source_not_adopted"
    refused_ = run(database, world["svc"].list_items, judge(world), {"disputed": "1"})
    assert refused_["total"] == 0


# --- من يقرر ---


def test_a_submitter_of_either_number_and_the_system_cannot_decide(database, world):
    users = [person(world["org"], Role.EVIDENCE_CONTRIBUTOR) for _ in range(2)]
    a = series(database, world, {"2025": "85"}, who=users[0])
    series(database, world, {"2025": "80"}, code="1.2.1", who=users[1])
    found, owner_unit = only(database, world), unit(database, world)
    decision = merge(found, a[0], unit=owner_unit)
    for u in users:
        same = person(world["org"], Role.REVIEWER, user=u.user_id)
        with pytest.raises(PermissionDenied) as err:
            resolve(database, world, found, decision, same)
        assert "فصل المهام" in err.value.decision.reason
        seen = run(database, world["svc"].get_conflict, same, uuid.UUID(found["id"]))
        assert seen["decider"]["can_decide"] is False
    system = Subject.for_system(world["org"].id, ACTIVE)
    for who in (system, owner(world), world["org"].admin(), judge(world, KEY)):
        with pytest.raises(PermissionDenied):
            resolve(database, world, found, decision, who)
    assert only(database, world)["state"] == "open"


def test_the_database_itself_refuses_what_the_code_refuses(database, world):
    contributor = person(world["org"], Role.EVIDENCE_CONTRIBUTOR, user=world["org"].admin_id)
    a = series(database, world, {"2025": "85"}, who=contributor)
    b = series(database, world, {"2025": "80"}, code="1.2.1")
    c = series(database, world, {"2025": "5"}, name="زمن الانتظار", unit="days")
    found, tenant = only(database, world), world["org"].id
    insert = ("INSERT INTO evidence.conflict_decisions (tenant_id, conflict_id, outcome, reason_ar,"
              " decided_by, decided_at) VALUES (%s, %s, 'rename', 'سبب', %s, now())")  # fmt: skip

    def refuses(error_, sql, params=()):
        with pytest.raises(error_), database.app_scope(tenant) as conn:
            conn.execute(sql, params)

    submitter = world["org"].admin_id
    refuses(psycopg.errors.RestrictViolation, insert, (tenant, found["id"], submitter))
    for nobody in (uuid.UUID(int=0), uuid.uuid4()):  # فاعل النظام، ومن ليس مستخدماً
        refuses(psycopg.errors.ForeignKeyViolation, insert, (tenant, found["id"], nobody))
    source = ("INSERT INTO evidence.conflict_sources SELECT tenant_id, conflict_id, %s, %s, origin,"
              " '2030', name_ar, unit, value, canonical, cited_evidence_id, submitters, added_at"
              " FROM evidence.conflict_sources WHERE evidence_id = %s")  # fmt: skip
    refuses(psycopg.errors.RestrictViolation, source, (a[2], a[0], a[1]))  # ليس سلسلة معتمدة
    renames = ("INSERT INTO evidence.kpi_renames (tenant_id, conflict_id, series_id, old_name_ar,"
               " new_name_ar) VALUES (%s, %s, %s, 'أ', 'ب')")  # fmt: skip
    refuses(psycopg.errors.RestrictViolation, renames, (tenant, found["id"], a[0]))
    for table in ("conflicts", "conflict_sources", "conflict_decisions", "kpi_renames"):
        for sql in (
            f"DELETE FROM evidence.{table}",  # noqa: S608
            f"UPDATE evidence.{table} SET tenant_id = tenant_id",  # noqa: S608
        ):
            refuses(psycopg.errors.InsufficientPrivilege, sql)
    assert b and c


def test_nothing_is_decided_before_the_audit_contract(database, world, without_conflicts):
    a, _ = clash(database, world)
    found = only(database, world)  # التجميد لا ينتظر العقد
    assert entry(database, world, a[1])["disputed"]
    error(EvidenceConflict, "contract_pending", resolve, database, world, found,
          merge(found, a[0], unit=unit(database, world)))  # fmt: skip
    assert audits(database, world["org"], "evidence.conflict_opened") == []


def test_two_simultaneous_decisions_leave_one(database, world):
    a, b = clash(database, world)
    found, owner_unit = only(database, world), unit(database, world)
    choices = [merge(found, a[0], unit=owner_unit), merge(found, b[0], "80", unit=owner_unit)]
    gate, out = threading.Barrier(2), []

    def go(decision):
        gate.wait()
        try:
            out.append(resolve(database, world, found, decision)["conflict"]["state"])
        except EvidenceConflict as exc:
            out.append(exc.code)

    threads = [threading.Thread(target=go, args=(c,)) for c in choices]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(out) == ["already_decided", "resolved"]
    assert len(audits(database, world["org"], "evidence.conflict_resolved")) == 1
    counted = [entry(database, world, i)["counted"] for i in (a[1], b[1])]
    assert sorted(counted) == [False, True]


def test_two_simultaneous_approvals_cannot_hide_a_conflict(database, world):
    svc, who = world["svc"], person(world["org"], Role.EVIDENCE_CONTRIBUTOR)
    items = [series(database, world, {"2025": v}, code=c, approve=False)[1]
             for v, c in (("85", "1.1.1"), ("80", "1.2.1"))]  # fmt: skip
    for i in items:
        run(database, svc.submit, who, i)
    gate, errors = threading.Barrier(2), []

    def go(item):
        gate.wait()
        try:
            run(database, svc.approve, reviewer(world), item)
        except Exception as exc:  # noqa: BLE001 - يُعرض في التأكيد
            errors.append(exc)

    threads = [threading.Thread(target=go, args=(i,)) for i in items]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == [] and all(entry(database, world, i)["disputed"] for i in items)


# --- (ج) دور × عملية × نطاق، والعزل ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_role_by_operation_by_scope(database, world, http, role, scope):
    a, _ = clash(database, world)
    found, owner_unit = only(database, world), unit(database, world)
    who = person(world["org"], role, SCOPES[scope], user=world["org"].admin_id)
    _as(http, who)
    base = f"/evidence/conflicts/{found['id']}"
    reads = role in (Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER)
    sees = reads and scope != "department"  # المعياران طرفان، ولا وحدة لأي من الدليلين
    whole = reads and scope == "tenant"
    page = http.get("/evidence/conflicts")
    assert page.status_code == 200 and page.json()["total"] == int(sees)
    one = http.get(base)
    assert one.status_code == (200 if sees else 403), one.text
    if sees:
        doc = one.json()
        assert doc["hidden_sources"] == (0 if whole else 1)
        shown = {x["criterion_key"] for p in doc["periods"] for v in p["values"]
                 for x in v["sources"]}  # fmt: skip
        assert shown == ({KEY, OTHER_KEY} if whole else {SCOPES[scope]})
        if not whole:  # رقم الإدارة الأخرى لا يظهر لمن هو خارج نطاقها
            raws = {x["raw"] for p in doc["periods"] for v in p["values"] for x in v["sources"]}
            assert raws == {"85" if scope == "criterion" else "80"}
    done = http.post(f"{base}/decision", json=merge(found, a[0], unit=owner_unit))
    may = role is Role.REVIEWER and scope == "tenant"
    assert done.status_code == (200 if may else 403), done.text


def test_a_partial_reader_learns_the_outcome_but_not_the_reason(database, world, http):
    a, _ = clash(database, world)
    found = only(database, world)
    resolve(database, world, found, merge(found, a[0], unit=unit(database, world)))
    _as(http, person(world["org"], Role.EVIDENCE_CONTRIBUTOR, OTHER_KEY))
    decision = http.get(f"/evidence/conflicts/{found['id']}").json()["decision"]
    assert set(decision) == {"outcome", "decided_at", "complete"} and not decision["complete"]
    _as(http, person(world["org"], Role.EVIDENCE_CONTRIBUTOR))
    whole = http.get(f"/evidence/conflicts/{found['id']}").json()["decision"]
    assert whole["reason_ar"] == "القياس نفسه" and whole["decided_by"] == "***"


def test_the_api_answers_in_arabic_with_the_right_codes(database, world, http):
    a, _ = clash(database, world)
    found = only(database, world)
    _as(http, judge(world))
    path = f"/evidence/conflicts/{found['id']}/decision"
    bad = http.post(path, json=merge(found, a[0]))
    assert bad.status_code == 422 and "المالك" in bad.json()["detail"]["message"]
    old = http.post(path, json={**merge(found, a[0]), "revision": 1})
    assert old.status_code == 409 and old.json()["detail"]["code"] == "conflict_changed"
    assert http.get("/evidence/conflicts", params={"state": "x"}).status_code == 422
    assert http.get("/evidence/conflicts", params={"limit": 0}).status_code == 422


def test_another_tenant_learns_and_changes_nothing(database, world, http):
    a, _ = clash(database, world)
    found = only(database, world)
    stranger = person(world["other"], Role.REVIEWER, user=world["other"].admin_id)
    _as(http, stranger)
    assert http.get("/evidence/conflicts", params={"state": "all"}).json()["total"] == 0
    assert http.get(f"/evidence/conflicts/{found['id']}").status_code == 404
    path = f"/evidence/conflicts/{found['id']}/decision"
    assert http.post(path, json=merge(found, a[0])).status_code == 404
    with pytest.raises(EvidenceNotFound):
        resolve(database, world, found, merge(found, a[0]), stranger)
    # المؤشر نفسه برقم آخر في مستأجر آخر ليس تعارضاً، والجداول معزولة
    with database.app_scope(world["other"].id) as conn:
        for table in ("conflicts", "conflict_sources", "conflict_decisions", "kpi_renames"):
            sql = f"SELECT count(*) FROM evidence.{table}"  # noqa: S608
            assert conn.execute(sql).fetchone()[0] == 0


# --- صندوق الاعتماد (T-211) ---


def test_the_inbox_offers_a_conflict_to_who_reads_all_of_it(database, world):
    maker = person(world["org"], Role.EVIDENCE_CONTRIBUTOR)
    clash(database, world, who=maker)
    found = only(database, world)

    def waiting(who):
        groups = run(database, CockpitService(Ports(evidence=world["svc"])).inbox, who)["groups"]
        return next(g for g in groups if g["kind"] == "evidence_conflict")

    [item] = waiting(judge(world))["items"]
    assert item["id"] == found["id"] and item["title_ar"] == NAME
    assert waiting(judge(world, KEY))["total"] == 0  # لا يرى كل مصادره
    assert waiting(person(world["org"], Role.CRITERION_OWNER))["total"] == 0
    author = person(world["org"], Role.REVIEWER, user=maker.user_id)
    mine = waiting(author)  # قدّم رقماً في التعارض، فيحسمه غيره
    assert (mine["items"], mine["own"]) == ([], 1)

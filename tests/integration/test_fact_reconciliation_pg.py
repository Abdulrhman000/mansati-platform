# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-116 على PostgreSQL حقيقي: ``POST /org/reconciliation`` على سجل أدلة فيه تعارضات مزروعة بين
سلاسل المؤشرات وأدلة الملفات، ومصفوفة الصلاحيات، وعزل المستأجر (C35؛ DS-02.R003، G-07)."""

from __future__ import annotations

import itertools
import uuid

import pytest

from app.organization import reconciliation as rec
from app.policy.api import Role
from app.shared.tenancy import tenant_scope
from tests import file_samples as s
from tests.evidence_helpers import (
    KEY,
    OTHER_KEY,
    person,
    proposed_evidence_audit,  # noqa: F401 - مثبّت
)
from tests.integration.test_evidence_api_pg import ROLES, SCOPES, _as, send, setup  # noqa: F401
from tests.proposed_contracts import evidence_cont  # noqa: F401 - مثبّت

PATH = "/org/reconciliation"


def upload(setup, code="1.1.1", decision="approve", **fields):
    http, org = setup["http"], setup["org"]
    _as(http, person(org, Role.EVIDENCE_CONTRIBUTOR))
    node = str(setup["nodes"][code].id)
    r = send(http, "/evidence", s.png(), "a.png", subcriterion_id=node, title_ar="دليل", **fields)
    assert r.status_code == 201, r.json()
    if decision:
        decide(setup, r.json()["id"], decision)
    return r.json()["id"]


def decide(setup, item, decision="approve", submitter=Role.EVIDENCE_CONTRIBUTOR):
    http, org = setup["http"], setup["org"]
    _as(http, person(org, submitter))
    assert http.post(f"/evidence/{item}/submit").status_code == 200
    _as(http, person(org, Role.REVIEWER))
    body = {"reason_ar": "غير مطابق"} if decision == "reject" else None
    assert http.post(f"/evidence/{item}/{decision}", json=body).status_code == 200


def series(setup, source, name, values, code="1.1.1", unit="percent", decision=None, **fields):
    http = setup["http"]
    _as(http, person(setup["org"], Role.EVIDENCE_CONTRIBUTOR))
    body = {"subcriterion_id": str(setup["nodes"][code].id), "name_ar": name, "unit": unit,
            "direction": "higher_is_better", **fields}  # fmt: skip
    made = http.post("/kpi-series", json=body)
    assert made.status_code == 201, made.json()
    rows = [{"period": p, "value": v, "source_evidence_item_id": source} for p, v in values.items()]
    added = http.post(f"/kpi-series/{made.json()['id']}/values", json={"values": rows})
    assert added.status_code < 300, added.json()
    if decision:
        decide(setup, made.json()["evidence_id"], decision)
    return made.json()["evidence_id"]


def claim(item, value, fact="عدد الموظفين", kind="number", **fields):
    extra = {"unit": "count", "period": "2025"} if kind == "number" else {}
    return {"fact_ar": fact, "kind": kind, "value": value, "source_evidence_item_id": item,
            **extra, **fields}  # fmt: skip


def check(setup, *claims, who=None):
    _as(setup["http"], who or person(setup["org"], Role.REVIEWER))
    return setup["http"].post(PATH, json={"claims": list(claims)})


def test_all_planted_conflicts_and_only_them_are_found(setup):
    a, b = upload(setup), upload(setup, "1.2.1")
    planning = series(
        setup, a, "نسبة الإنجاز", {"2024": "70", "2025": "85", "2025-Q1": "20"},
        decision="approve", evidence_date="2025-12-01",
    )  # fmt: skip
    finance = series(
        setup, b, "نسبة الانجاز", {"2024": "0.70", "2025": "0.40", "2025-Q2": "0.30"},
        code="1.2.1", unit="ratio",
    )  # fmt: skip
    series(setup, a, "عدد الموظفين", {"2025": "1250"}, unit="count")
    rejected = series(setup, a, "نسبة الإنجاز", {"2025": "99"}, decision="reject")

    response = check(
        setup,
        claim(b, "١٬٢٥٠", period="٢٠٢٥"),  # كتابة أخرى للرقم نفسه في السلسلة
        claim(a, "40", fact="عدد الفروع"),
        claim(b, "٤٢", fact="عدد الفروع"),
        claim(a, "2025-03-01", fact="تاريخ الإطلاق", kind="date", subject_ar="مشروع أ"),
        claim(b, "١ مارس ٢٠٢٥", fact="تاريخ الإطلاق", kind="date", subject_ar="مشروع أ"),
        claim(a, "2025-03-01", fact="تاريخ الإغلاق", kind="date", subject_ar="مشروع أ"),
        claim(b, "2/3/2025", fact="تاريخ الإغلاق", kind="date", subject_ar="مشروع أ"),
        claim(a, "إدارة التخطيط", fact="اسم الوحدة", kind="text"),
        claim(b, "إدارة الاستراتيجية", fact="اسم الوحدة", kind="text"),
    )
    assert response.status_code == 200, response.json()
    out = response.json()
    assert out["status"] == "conflicts" and out["scope"] == "visible_to_actor"
    found = {(c["fact_ar"], c["period"]): c for c in out["conflicts"]}
    assert set(found) == {
        ("نسبة الإنجاز", "2025"),
        ("عدد الفروع", "2025"),
        ("تاريخ الإغلاق", None),
        ("اسم الوحدة", None),
    }
    kpi = found[("نسبة الإنجاز", "2025")]
    assert [(v["value"], v["unit"]) for v in kpi["values"]] == [
        ("40", "percent"),
        ("85", "percent"),
    ]
    (low,), (high,) = (v["sources"] for v in kpi["values"])
    assert (low["evidence_item_id"], low["cited_evidence_id"], low["raw"]) == (finance, b, "0.40")
    assert (low["status"], low["counted"], low["criterion_key"]) == ("draft", False, OTHER_KEY)
    assert (high["evidence_item_id"], high["status"], high["counted"]) == (
        planning,
        "approved",
        True,
    )
    assert kpi["latest_approved"]["value"] == "85" and kpi["decision_required"] is True
    assert rejected not in response.text
    assert out["facts"] == 9 and out["agreeing"] == 3 and out["single_source"] == 2
    assert check(setup).json()["conflicts"] == [kpi]  # السجل وحده، وبالنتيجة نفسها


def test_baseline_is_compared_with_values(setup):
    a = upload(setup)
    base = {"period": "2023", "value": "71", "source_evidence_item_id": a}
    series(setup, a, "الرضا", {"2024": "80"}, baseline=base)
    series(setup, a, "الرضا", {"2023": "70"})
    (found,) = check(setup).json()["conflicts"]
    assert found["period"] == "2023"
    assert {x["origin"] for v in found["values"] for x in v["sources"]} == {
        "kpi_value",
        "kpi_baseline",
    }


def test_replaced_evidence_no_longer_conflicts_and_is_refused_as_a_source(setup):
    a = upload(setup)
    b = upload(setup)
    assert len(check(setup, claim(a, "10"), claim(b, "12")).json()["conflicts"]) == 1
    _as(setup["http"], person(setup["org"], Role.CRITERION_OWNER))
    new = send(setup["http"], f"/evidence/{a}/replace", s.webp(), "c.webp", title_ar="بديل").json()
    decide(setup, new["id"], submitter=Role.CRITERION_OWNER)
    refused = check(setup, claim(b, "12"), claim(a, "10"))
    assert refused.status_code == 422
    (error,) = refused.json()["detail"]["errors"]
    assert (error["claim"], error["code"]) == (2, "invalid_source")


def test_kpi_evidence_is_not_a_claim_source(setup):
    kpi = series(setup, upload(setup), "م", {"2025": "1"})
    assert check(setup, claim(kpi, "1")).status_code == 422


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(setup, role, scope):
    a, b = upload(setup), upload(setup, "1.2.1")
    series(setup, a, "مؤشر", {"2025": "1"})
    series(setup, b, "مؤشر", {"2025": "2"}, code="1.2.1")
    who = person(setup["org"], role, SCOPES[scope])
    reader = role not in (None, Role.SYSTEM_ADMIN)
    sees = {"tenant": {KEY, OTHER_KEY}, "criterion": {KEY}, "other_criterion": {OTHER_KEY},
            "department": set()}[scope] if reader else set()  # fmt: skip
    out = check(setup, who=who)
    assert out.status_code == 200 and out.json()["claims"] == len(sees)
    expected = {2: "conflicts", 1: "none_found", 0: "nothing_checked"}[len(sees)]
    assert out.json()["status"] == expected
    for item, key in ((a, KEY), (b, OTHER_KEY)):
        status = check(setup, claim(item, "5"), who=who).status_code
        assert status == (200 if key in sees else 403)


def test_another_tenant_sees_nothing(setup):
    a = upload(setup)
    series(setup, a, "مؤشر", {"2025": "1"})
    foreign = person(setup["other"], Role.REVIEWER)
    assert check(setup, who=foreign).json()["status"] == "nothing_checked"
    assert check(setup, claim(a, "1"), who=foreign).status_code == 404


BAD = [
    ({"value": "1,5"}, "invalid_value"),
    ({"value": 5}, "invalid_value"),
    ({"unit": "kg"}, "invalid_unit"),
    ({"unit": None}, "invalid_unit"),
    ({"period": None}, "invalid_period"),
    ({"period": "1446"}, "invalid_period"),
    ({"kind": "money"}, "invalid_kind"),
    ({"kind": "text"}, "invalid_claim"),
    ({"fact_ar": " "}, "invalid_fact_ar"),
    ({"subject_ar": ""}, "invalid_subject_ar"),
    ({"source_evidence_item_id": "x"}, "invalid_source"),
    ({"source_evidence_item_id": None}, "invalid_source"),
    ({"note": "x"}, "invalid_claim"),
]


def test_bad_claims_are_refused_whole_with_arabic_errors(setup, monkeypatch):
    good = claim(str(uuid.uuid4()), "5")
    response = check(setup, good, *({**good, **change} for change, _ in BAD), "x")
    assert response.status_code == 422
    errors = response.json()["detail"]["errors"]
    assert [(e["claim"], e["code"]) for e in errors] == [
        (i, code) for i, code in enumerate([*(c for _, c in BAD), "invalid_claim"], start=2)
    ]
    assert all(any("\u0600" <= ch <= "\u06ff" for ch in e["message"]) for e in errors)
    for body in ({"claims": {}}, {"claim": []}):
        assert setup["http"].post(PATH, json=body).status_code == 422
    many = check(setup, *[good] * 201)
    assert many.json()["detail"]["code"] == "too_many_claims"


def test_limits_paging_and_a_moving_ledger_never_give_a_partial_answer(setup, monkeypatch):
    a = upload(setup)
    for value in ("1", "2", "3"):
        series(setup, a, "مؤشر", {"2025": value})
    ledger = setup["http"].app.state.evidence
    reviewer = person(setup["org"], Role.REVIEWER)
    object.__setattr__(ledger.settings, "default_limit", 1)
    object.__setattr__(ledger.settings, "max_limit", 1)
    (found,) = check(setup, who=reviewer).json()["conflicts"]
    assert len(found["values"]) == 3

    read = ledger.list_items

    def moving(conn, subject, query, limit, offset, ip):
        page = read(conn, subject, query, limit, offset, ip)
        return {**page, "total": page["total"] + (offset > 0)}

    monkeypatch.setattr(ledger, "list_items", moving)
    changed = check(setup, who=reviewer)
    assert changed.status_code == 409 and changed.json()["detail"]["code"] == "ledger_changed"
    monkeypatch.setattr(ledger, "list_items", read)
    monkeypatch.setattr(
        rec.ReconciliationSettings, "from_defaults", classmethod(lambda cls: cls(1, 2))
    )
    assert check(setup).json()["detail"]["code"] == "too_many_series"


def test_the_check_writes_nothing_to_the_ledger(setup, database):
    a, b = upload(setup), upload(setup)

    def rows():
        with database.app_conn() as conn, tenant_scope(conn, setup["org"].id):
            return conn.execute(
                "SELECT id, status, superseded_by FROM evidence.items ORDER BY id"
            ).fetchall()

    before = rows()
    assert check(setup, claim(a, "1"), claim(b, "2")).json()["status"] == "conflicts"
    assert rows() == before


def test_no_service_is_503(setup):
    setup["http"].app.state.evidence = None
    assert check(setup).status_code == 503

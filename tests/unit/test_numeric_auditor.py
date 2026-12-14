"""T-109: المدقق الرقمي وواجهة البوابات لخط الصياغة (C7؛ CLAUDE.md §3.1، DS-01.R004، DS-10.R018)."""

import random
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.drafting import api
from app.drafting.text_gate.numbers import canonical, find_numbers, mask_markers
from app.drafting.text_gate.provenance import EvidenceFacts, NumericAuditor
from app.shared.config import load_defaults
from app.shared.contracts import validate

TENANT = UUID("11111111-1111-4111-8111-111111111111")
OTHER = UUID("22222222-2222-4222-8222-222222222222")
KPI = UUID("0f000000-0000-4000-8000-000000000001")  # سلسلة مؤشر: قيم مهيكلة
FILE = UUID("0f000000-0000-4000-8000-000000000002")  # ملف معتمد بلا قيم
DRAFT = UUID("0f000000-0000-4000-8000-000000000003")
FOREIGN = UUID("0f000000-0000-4000-8000-000000000004")


class Ledger:
    """منفذ الأدلة في الذاكرة: لكل مستأجر أدلته وحده، كما سيقدمه C4 (T-106)."""

    def __init__(self) -> None:
        self.rows = {
            (TENANT, KPI): EvidenceFacts(KPI, "approved", frozenset({"86", "55000", "12.5"})),
            (TENANT, FILE): EvidenceFacts(FILE, "approved"),
            (TENANT, DRAFT): EvidenceFacts(DRAFT, "submitted", frozenset({"86"})),
            (OTHER, FOREIGN): EvidenceFacts(FOREIGN, "approved", frozenset({"86"})),
        }
        self.calls: list[set[UUID]] = []

    def facts(self, tenant_id, ids):
        self.calls.append(set(ids))
        return {i: self.rows[(tenant_id, i)] for i in ids if (tenant_id, i) in self.rows}


class Markets:
    """منفذ سوق المستأجر في الذاكرة (``app.identity.api.TenantMarkets`` في التشغيل، Q-242)."""

    def __init__(self, market: str | None) -> None:
        self.value = market
        self.asked: list[UUID] = []

    def market(self, tenant_id: UUID) -> str | None:
        self.asked.append(tenant_id)
        return self.value


AE, SA = Markets("ae"), Markets("sa")


def ev(evidence: UUID) -> str:
    return f"[[EV:{evidence}]]"


def audit(text: str, gap: int = 40):
    return NumericAuditor(Ledger(), gap).audit(TENANT, text)


def codes(text: str, gap: int = 40) -> list[str]:
    return [f.code for f in audit(text, gap).findings]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ارتفع الرضا إلى 86%", [("86%", "percent", "86")]),
        ("بلغ ٪٨٦ و٨٦٫٠ ٪", [("٪٨٦", "percent", "86"), ("٨٦٫٠ ٪", "percent", "86")]),
        ("كلف 55,000 درهم و٥٥٬٠٠٠", [("55,000", "number", "55000"), ("٥٥٬٠٠٠", "number", "55000")]),
        ("نُشر في 30 ديسمبر 2015", [("30 ديسمبر 2015", "date", "2015-12-30")]),
        (
            "في 11/12/2026 و2026-12-11",
            [("11/12/2026", "date", "2026-12-11"), ("2026-12-11", "date", "2026-12-11")],
        ),  # fmt: skip
        ("1. البند\n  2) بند", [("1.", "list_marker", ""), ("2)", "list_marker", "")]),
        ("القيمة 3.10 و۱۲", [("3.10", "number", "3.1"), ("۱۲", "number", "12")]),
        (f"لا رقم في الوسم {ev(KPI)}", []),
    ],
)
def test_numbers_are_detected(text, expected):
    assert [(t.text, t.kind, t.value) for t in find_numbers(text)] == expected


def test_canonical_and_masking():
    assert canonical("100") == "100" and canonical("0.50") == "0.5"
    marked = f"أ {ev(KPI)} ب"
    assert len(mask_markers(marked)) == len(marked) and "0" not in mask_markers(marked)


def test_cited_kpi_number_is_verified():
    report = audit(f"ارتفع الرضا إلى 86% {ev(KPI)} في الربع الثالث.")
    assert report.findings == ()
    assert [(c.number_text, c.evidence_item_id, c.verified) for c in report.citations] == [
        ("86%", KPI, True)
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ارتفع الرضا إلى 86%.", ["PC-001"]),
        (f"ارتفع من 40% إلى 86% {ev(KPI)}", ["PC-001"]),  # كل رقم بوسمه
        (f"ارتفع 86%. {ev(KPI)}", ["PC-001"]),  # الوسم بعد نهاية الجملة
        (f"86 {'ـ' * 41}{ev(KPI)}", ["PC-001"]),  # أبعد من الحد
        ("86 [[EV:not-a-uuid]]", ["PC-002"]),
        (f"86 [[EV:{str(KPI).upper()}]]", []),  # حالة الأحرف لا تغيّر المعرّف
        (f"86 {ev(uuid4())}", ["PC-003"]),
        (f"86 {ev(FOREIGN)}", ["PC-003"]),  # دليل مستأجر آخر لا يُرى
        (f"86 {ev(DRAFT)}", ["PC-004"]),
        (f"87 {ev(KPI)}", ["PC-006"]),
        (f"86 {ev(FILE)}", ["PC-005"]),
        (f"86 {ev(KPI)}{ev(DRAFT)}", ["PC-004"]),  # كل الوسوم المتتالية معتمدة
        (f"86 {ev(KPI)} {ev(FILE)}", ["PC-005"]),
        (f"86 [[DR:{uuid4()}]]", ["PC-001"]),  # قرار لا يكفي لإسناد رقم
        (f"5 أيام {ev(KPI)}", ["PC-006"]),
        (f"1. البند الأول {ev(FILE)}", []),
        (f"86 {ev(KPI)} نص {ev(DRAFT)}", []),  # وسم بعد نص ليس للرقم نفسه
    ],
)
def test_attribution_findings(text, expected):
    assert codes(text) == expected


def test_review_finding_does_not_block():
    report = audit(f"86 {ev(FILE)}")
    assert not report.blocked and report.findings[0].needs_review
    assert report.citations[0].verified


def test_lookup_is_called_once_and_only_with_cited_ids():
    ledger = Ledger()
    NumericAuditor(ledger, 40).audit(TENANT, f"86 {ev(KPI)} و 55,000 {ev(KPI)}")
    NumericAuditor(ledger, 40).audit(TENANT, "بلا أرقام")
    assert ledger.calls == [{KPI}]


def test_gap_setting_comes_from_config():
    auditor = NumericAuditor.from_defaults(Ledger())
    assert load_defaults()["text_gate.citation_max_gap_chars"].value == 40
    assert auditor.audit(TENANT, f"86 {'ـ' * 39}{ev(KPI)}").findings == ()
    with pytest.raises(ValueError):
        NumericAuditor(Ledger(), -1)


def _fabricated(rng: random.Random, index: int) -> str:
    """فقرة بأرقام مختلقة: بلا وسم، أو بدليل مجهول، أو غير معتمد، أو لمستأجر آخر، أو بقيمة أخرى."""
    number = rng.choice(["73%", "٪٩١", "1,250", "٤٫٧", "18 يوماً", "2026/03/01", "12 مارس 2025"])
    marker = [
        "",
        ev(uuid4()),
        ev(DRAFT),
        ev(FOREIGN),
        "[[EV:x]]",
        f"[[DR:{uuid4()}]]",
        ev(KPI),  # قيمة لا تطابق قيم السلسلة
    ][index % 7]
    lead = rng.choice(["حققت الإدارة", "ارتفع المؤشر إلى", "انخفضت المدة إلى"])
    return f"{lead} {number} {marker} خلال العام، وفق تقرير الأداء الربعي."


def test_one_hundred_fabricated_paragraphs_never_pass():
    """قبول C7: 100 فقرة بأرقام مختلقة ← لا تمرير."""
    rng = random.Random(109)  # noqa: S311 - بيانات اختبار حتمية
    outcomes = [audit(_fabricated(rng, i)) for i in range(100)]
    assert all(o.blocked for o in outcomes)
    assert not any(c.verified for o in outcomes for c in o.citations)


def _draft(outcome, text):
    return {
        "id": str(uuid4()), "tenant_id": str(TENANT), "subcriterion_id": str(uuid4()),
        "status": outcome.next_state, "kind": "llm_assisted", "text_ar": text,
        "evidence_item_ids": [str(KPI)], "citations": outcome.citations(),
        "gate_findings": outcome.gate_findings(), "review_rule_ids": outcome.review_rule_ids(),
        "requested_by": str(uuid4()),
        "created_at": datetime.now(UTC).isoformat(),
    }  # fmt: skip


@pytest.mark.parametrize(
    ("text", "state"),
    [
        (f"ارتفع رضا المتعاملين إلى 86% {ev(KPI)} في الربع الثالث.", "awaiting_review"),
        (f"مما لا شك فيه أن الرضا بلغ 86% {ev(KPI)}.", "gate_failed"),
        ("ارتفع رضا المتعاملين إلى 86% في الربع الثالث.", "provenance_failed"),
    ],
)
def test_run_gates_gives_the_next_state_in_contract_shape(text, state):
    outcome = api.run_gates(TENANT, text, Ledger(), AE)
    assert outcome.next_state == state
    validate("draft-section", _draft(outcome, text))
    review = [f for f in outcome.gate_findings() if f["rule_id"] == "TG-005"]
    assert review and review[0]["severity"] == "warn" and review[0]["offset"] is None


def test_messages_are_arabic_and_bounded():
    text = "مما لا شك فيه أن " + "ـ" * 600 + " 86"
    outcome = api.run_gates(TENANT, text, Ledger(), AE)
    messages = [f["message_ar"] for f in outcome.gate_findings()]
    assert all(len(m) <= 500 for m in messages)
    assert "عبارة محظورة في حزمة الأسلوب: «مما لا شك فيه أن»" in messages
    assert any(m.startswith("رقم بلا وسم إسناد") for m in messages)


def test_check_text_is_the_gate_alone():
    assert api.check_text(TENANT, "بالتأكيد! 86", AE).blocked
    assert api.check_text(TENANT, "ارتفع الرضا 86", SA).findings == ()


def test_no_review_item_when_every_rule_is_deterministic():
    from app.drafting.text_gate.gate import TextGate
    from app.drafting.text_gate.ruleset import load_ruleset

    full = load_ruleset()
    ruleset = type(full)(full.version, full.categories, full.rules[:1], full.glossary)
    outcome = api.GateOutcome(TextGate(ruleset, "ae").check("نص"), audit("نص"))
    assert outcome.gate_findings() == [] and outcome.next_state == "awaiting_review"

"""T-109-cont2: البوابة تقرأ سوق المستأجر من إعداده، ولا يمرره أحد يدوياً
(C7، C1؛ Q-242؛ DS-05.R003).

والمسودة تحمل ``market`` و ``ruleset_version`` اللذين فُحصت بهما (``draft-section`` 1.2.0 المقترح،
خلف العقد بمثبّت ``proposed_draft``).
"""

import inspect
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.drafting import api
from app.drafting.text_gate.machine import load_machine
from app.drafting.text_gate.numeric_names import load_names
from app.drafting.text_gate.ruleset import load_ruleset
from app.shared.contracts import ContractError, validate
from tests.proposed_contracts import proposed_draft  # noqa: F401
from tests.unit.test_numeric_auditor import KPI, OTHER, TENANT, Ledger, Markets, ev

SAUDI_ONLY = "تحسنت خدمة العملاء"  # M02: بند سعودي (Q-230)


def test_public_gate_api_takes_no_market_argument():
    """قبول T-109-cont2: لا مسار في الواجهة العامة لسوق يمرره المستدعي."""
    for fn in (api.run_gates, api.check_text):
        assert "market" not in inspect.signature(fn).parameters


def test_the_gate_asks_the_tenant_setting_for_each_call():
    markets = Markets("ae")
    outcome = api.run_gates(TENANT, SAUDI_ONLY, Ledger(), markets)
    assert markets.asked == [TENANT] and outcome.market == "ae"
    assert outcome.text.findings == ()  # M02 لا يُطبَّق على مستأجر إماراتي
    api.check_text(OTHER, SAUDI_ONLY, markets)
    assert markets.asked == [TENANT, OTHER]


def test_changing_the_setting_changes_what_the_gate_applies():
    markets = Markets("ae")
    assert not api.check_text(TENANT, SAUDI_ONLY, markets).blocked
    markets.value = "sa"  # كما يغيّره مدير النظام بـ settings.manage
    report = api.check_text(TENANT, SAUDI_ONLY, markets)
    assert report.blocked and report.market == "sa"
    assert [f.rule_id for f in report.findings] == ["M02"]


@pytest.mark.parametrize("value", [None, "", "eg", "AE", "all"])
def test_tenant_without_a_known_market_fails_closed(value):
    ledger = Ledger()
    with pytest.raises(api.MarketNotSet, match="سوق المستأجر غير مضبوط"):
        api.run_gates(TENANT, f"بلغ 86 {ev(KPI)}", ledger, Markets(value))
    assert ledger.calls == []  # لا قراءة أدلة قبل معرفة السوق
    with pytest.raises(api.MarketNotSet):
        api.check_text(TENANT, "نص", Markets(value))


def test_ruleset_version_names_every_rule_source():
    outcome = api.run_gates(TENANT, "نص", Ledger(), Markets("sa"))
    expected = (
        f"{load_ruleset().version}+machine-v{load_machine().version}+names-v{load_names().version}"
    )
    assert outcome.ruleset_version == expected == "style-pack-v3+claims-v1+machine-v1+names-v1"


def test_ruleset_version_without_names_is_the_gate_version():
    report = api.check_text(TENANT, "نص", Markets("ae"))
    assert api.GateOutcome(report, api.ProvenanceReport((), (), ())).ruleset_version == (
        report.ruleset_version
    )


def _draft(outcome, text, **extra):
    return {
        "id": str(uuid4()), "tenant_id": str(TENANT), "subcriterion_id": str(uuid4()),
        "status": outcome.next_state, "kind": "llm_assisted", "text_ar": text,
        "evidence_item_ids": [str(KPI)], "citations": outcome.citations(),
        "gate_findings": outcome.gate_findings(), "review_rule_ids": outcome.review_rule_ids(),
        "requested_by": str(uuid4()), "created_at": datetime.now(UTC).isoformat(), **extra,
    }  # fmt: skip


def test_draft_fields_follow_the_applied_contract():
    """draft-section 1.2.0 مطبَّق: الحقلان يُكتبان من إعداد المستأجر ويتحقق منهما العقد."""
    text = f"بلغ الرضا 86% {ev(KPI)}."
    outcome = api.run_gates(TENANT, text, Ledger(), Markets("ae"))
    fields = outcome.draft_fields()
    assert fields["market"] == "ae" and fields["ruleset_version"]
    validate("draft-section", _draft(outcome, text, **fields))
    with pytest.raises(ContractError):
        validate("draft-section", _draft(outcome, text, market="eg"))


@pytest.mark.parametrize("market", ["ae", "sa"])
def test_draft_carries_market_and_ruleset_version_under_1_2_0(proposed_draft, market):  # noqa: F811
    text = f"بلغ الرضا 86% {ev(KPI)}."
    outcome = api.run_gates(TENANT, text, Ledger(), Markets(market))
    fields = outcome.draft_fields()
    assert fields == {
        "market": market,
        "ruleset_version": "style-pack-v3+claims-v1+machine-v1+names-v1",
    }
    validate("draft-section", _draft(outcome, text, **fields))
    with pytest.raises(ContractError):
        validate("draft-section", _draft(outcome, text, market="eg"))

"""T-109-cont: سوق المستأجر والمسرد الموحد كاملاً في البوابة (C7؛ Q-230، Q-234؛ DS-05.R003)."""

import json
from pathlib import Path

import pytest

from app.drafting.text_gate.gate import TextGate, default_gate
from app.drafting.text_gate.ruleset import load_ruleset

ROOT = Path(__file__).resolve().parents[2]
PACK = json.loads((ROOT / "config/text_gate/style-pack-v3.json").read_text(encoding="utf-8"))
OTHER = {"ae": "sa", "sa": "ae"}


def _hits(text: str, market: str) -> list[tuple[str, str, str, str]]:
    return [
        (f.rule_id, f.code, f.text, f.alternative)
        for f in default_gate(market).check(text).findings
    ]


@pytest.mark.parametrize("market", ["ae", "sa"])
def test_items_of_one_market_never_apply_to_the_other(market):
    """بند سعودي لا يُطبَّق على مستأجر إماراتي، ولا العكس (Q-230)."""
    gate = default_gate(OTHER[market])
    own = [r for r in PACK["rules"] if r["market"] == market]
    assert own and not {r["id"] for r in own} & {r.id for r in gate.ruleset.rules}
    for rule in own:
        for pattern in rule["patterns"]:
            assert rule["id"] not in [f.rule_id for f in gate.check(f"أ {pattern} ب").findings]
    terms = [t["term_en"] for t in PACK["glossary"] if t["market"] == market]
    assert not set(terms) & {t.term_en for t in gate.ruleset.glossary}


def test_m02_never_applies_to_a_uae_tenant():
    assert _hits("تحسنت خدمة العملاء", "ae") == []
    assert _hits("تحسنت خدمة العملاء", "sa") == [("M02", "TG-001", "خدمة العملاء", "المستفيد")]
    assert ("M01", "TG-001", "الزبون", "المتعامل") in _hits("ثقة الزبون", "ae")
    assert "M01" not in [h[0] for h in _hits("ثقة الزبون", "sa")]


def test_glossary_rule_suggests_the_market_equivalent():
    assert ("Q01", "TG-001", "الزبون", "المتعامل") in _hits("ثقة الزبون", "ae")
    assert ("Q01", "TG-001", "الزبون", "المستفيد") in _hits("ثقة الزبون", "sa")


def test_report_names_its_market_and_unknown_market_is_rejected():
    assert default_gate("sa").check("نص").market == "sa"
    with pytest.raises(ValueError):
        TextGate(load_ruleset(), "eg")  # type: ignore[arg-type]


def test_the_whole_glossary_is_loaded_with_one_equivalent_per_market():
    """109 مصطلحاً (Q-234): لكل مصطلح مقابل واحد في كل سوق يخصه."""
    ruleset = load_ruleset()
    assert len(ruleset.glossary) == 109
    for term in ruleset.glossary:
        assert term.preferred("ae") == term.preferred_ae and "،" not in term.preferred_ae
        assert term.preferred("sa") == (term.preferred_sa if term.market == "all" else None)
    assert sum(t.market == "all" for t in ruleset.glossary) == 46


def test_every_avoided_variant_is_flagged_or_listed():
    """كل مقابل متجنب يرصده بند Q أو مفتاح المسرد، أو يُدرج لحكم بشري لأنه معتمد لمصطلح آخر."""
    keys = {r["glossary_term"]: set(r["patterns"]) for r in PACK["rules"] if r["glossary_term"]}
    for term in PACK["glossary"]:
        flagged = keys.get(term["term_en"], set()) | set(term["patterns"])
        listed = {u["variant"] for u in term["unmatched"]}
        for raw in term["avoid"]:
            variants = [v.strip() for v in raw.split("(")[0].split("/")]
            assert raw in flagged or all(v in flagged | listed for v in variants), raw


@pytest.mark.parametrize(
    "term",
    [t for t in PACK["glossary"] if t["patterns"]],
    ids=lambda t: t["term_en"],
)
def test_every_glossary_key_flags_itself_for_review(term):
    market = "sa" if term["market"] == "sa" else "ae"
    for pattern in term["patterns"]:
        report = default_gate(market).check(f"أ {pattern} ب")
        hits = [f for f in report.findings if f.term_en == term["term_en"]]
        assert hits, pattern
        finding = hits[0]
        assert finding.rule_id == term["rule_id"] and finding.category == "Q"
        assert finding.severity == "warn" and finding.needs_review
        assert finding.alternative == term["preferred_ae"]


@pytest.mark.parametrize(
    ("text", "market", "expected"),
    [
        ("رضا العميل مرتفع", "ae", [("Q01", "TG-006", "العميل", "المتعامل")]),
        ("رضا العميل مرتفع", "sa", [("M02", "TG-001", "رضا العميل", "المستفيد")]),  # البند يغطيه
        (
            "تحسنت تجربة العميل",
            "ae",
            [
                ("M01", "TG-001", "تجربة العميل", "المتعامل"),
                ("Q02", "TG-001", "تجربة العميل", "تجربة المتعامل"),
            ],
        ),  # fmt: skip
        ("قال: «العميل أولاً»", "ae", [("Q01", "TG-004", "العميل", "المتعامل")]),
        ("العميلة", "ae", [("Q01", "TG-003", "العميل", "المتعامل")]),
        ("المحفزات", "sa", []),  # مصطلح إماراتي
        ("المخرجات", "ae", []),  # معتمد لمصطلح آخر: لا مطابقة آلية
    ],
)
def test_glossary_findings(text, market, expected):
    assert _hits(text, market) == expected

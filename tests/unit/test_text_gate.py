"""T-109: البوابة الحتمية بقواعد حزمة الأسلوب v3 (C7؛ DS-05.R002، DS-05.R003، DS-01.R004)."""

import json
from pathlib import Path

import pytest

from app.drafting.text_gate import ruleset as rs
from app.drafting.text_gate.gate import TextGate, default_gate, quoted_ranges
from app.drafting.text_gate.matcher import compile_pattern
from app.drafting.text_gate.normalize import normalize

ROOT = Path(__file__).resolve().parents[2]
PACK = json.loads((ROOT / "config/text_gate/style-pack-v3.json").read_text(encoding="utf-8"))


def _hits(text: str) -> list[tuple[str, str, str]]:
    return [(f.rule_id, f.code, f.text) for f in default_gate("ae").check(text).findings]


# حالة واحدة على الأقل لكل فئة A–R، منقولة من الحزمة (العبارة أو مثال «قبل»)
CATEGORY_CASES = [
    ("A", "مما لا شك فيه أن الخدمات الرقمية ضرورة.", "A04", "TG-001"),
    ("B", "تجدر الإشارة إلى أن الجهة أطلقت الخدمة.", "B01", "TG-001"),
    ("C", "في نهاية المطاف ارتفع الرضا.", "C02", "TG-001"),
    ("D", "يتمّ إعداد التقرير شهرياً.", "D01", "TG-001"),
    ("E", "حققت المبادرة نقلة نوعية في الخدمة.", "E04", "TG-001"),
    ("F", "أطلقت الجهة المنصة مما يسهم في تعزيز الرضا.", "F01", "TG-001"),
    ("G", "بالتأكيد! إليك التقرير.", "G01", "TG-001"),
    ("H", "القيمة المستهدفة: To Be Confirmed", "H02", "TG-001"),
    ("I", "كان يُسمى سابقاً مركز الخدمة.", "I06", "TG-001"),
    ("J", "Prepared a 30-slide deck for the award.", "J06", "TG-001"),
    ("K", "We leverage the data to improve services.", "K02", "TG-001"),
    ("L", "يُرسل إلى [اسم الجهة] قبل الموعد.", "L01", "TG-001"),
    ("M", "ارتفعت ثقة الزبون بالقناة.", "M01", "TG-001"),
    ("N", "افتُتح المركز في أبو ظبي.", "N02", "TG-001"),
    ("O", "للأسف لم يتحقق المستهدف.", "O01", "TG-001"),
    ("P", "نوقشت نقاط الألم في الورشة.", "P22", "TG-001"),
    ("Q", "تتولى الإدارة العناية بالمساجد.", "Q89", "TG-001"),
    ("R", "كما طلبتم، أعددنا الخريطة.", "R01", "TG-001"),
]


def test_every_pack_category_has_a_case():
    assert sorted(c for c, *_ in CATEGORY_CASES) == [c["id"] for c in PACK["categories"]]


@pytest.mark.parametrize(("category", "text", "rule_id", "code"), CATEGORY_CASES)
def test_pack_category_is_detected(category, text, rule_id, code):
    report = default_gate("ae").check(text)
    assert (rule_id, code) in [(f.rule_id, f.code) for f in report.findings]
    finding = next(f for f in report.findings if f.rule_id == rule_id)
    assert finding.category == category
    assert text[finding.start : finding.end] == finding.text
    assert finding.alternative
    assert report.blocked and report.verdict == "blocked"


@pytest.mark.parametrize(
    "rule",
    [r for r in PACK["rules"] if r["patterns"]],
    ids=lambda r: r["id"],
)
def test_every_search_key_matches_itself_exactly(rule):
    """كل مفتاح في الحزمة يطابقه المطابق الحتمي مطابقة تامة حين يرد كما هو، في سوق البند."""
    gate = default_gate("sa" if rule["market"] == "sa" else "ae")
    for pattern in rule["patterns"]:
        findings = gate.check(f"أ {pattern} ب").findings
        assert any(f.rule_id == rule["id"] and f.match == "exact" for f in findings), pattern


def test_gate_never_rewrites_the_text():
    text = "مما لا شك فيه أن العمل على تعزيز وتطوير وتحسين الأداء جيد"
    report = default_gate("ae").check(text)
    assert [f.text for f in report.findings] == [text[f.start : f.end] for f in report.findings]


def test_conditional_phrase_needs_review_without_blocking():
    report = default_gate("ae").check("ارتفع الرضا بعبارة أخرى.")
    assert [(f.rule_id, f.code, f.severity, f.needs_review) for f in report.findings] == [
        ("B08", "TG-002", "warn", True)
    ]
    assert report.verdict == "needs_review"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("وتم اعتماد الخطة", [("D02", "TG-002", "وتم")]),  # واو العطف سابقة تامة
        ("للدروس المتعلمة", [("Q57", "TG-001", "للدروس المتعلمة")]),  # لام مع أداة التعريف
        ("اليتم", [("D01", "TG-003", "اليتم")]),  # أداة تعريف مضافة: جزئية
        ("الجهة الرائدة", [("E06", "TG-003", "الرائد")]),
        ("Nonetheless", [("H05", "TG-003", "None")]),
        ("الخاص بالجهة", [("P07", "TG-001", "الخاص بال")]),  # المفتاح يطلب ما يلتصق به
        ("أعدّها كيف هويتها", []),  # «كيف هو » بمسافة في الحزمة: نهاية كلمة شرط
        ("نُفِّذَتْ الخِدْمَةُ الوِقَائِيَّةُ", [("Q05", "TG-001", "الخِدْمَةُ الوِقَائِيَّةُ")]),
        ("الخدمة الإستباقية", []),
        ("في عـالم يتسم بالتطور المتسارع", [("A01", "TG-001", "في عـالم يتسم بالتطور المتسارع")]),
        ("كيف ؟", [("N13", "TG-001", " ؟")]),
        ("تم‌حذف", []),
        ("يعنون القضية", [("P28", "TG-001", "يعنون")]),
    ],
)
def test_arabic_aware_matching(text, expected):
    assert _hits(text) == expected


def test_orthographic_rules_are_not_normalized_away():
    assert _hits("أبوظبي وإسم") == [("N11", "TG-001", "وإسم")]
    assert _hits("ابوظبي") == [("N02", "TG-001", "ابوظبي")]
    assert _hits("الشؤون") == []
    assert _hits("الشئون") == [("N08", "TG-001", "الشئون")]


def test_quoted_phrase_is_flagged_for_review_not_blocked():
    report = default_gate("ae").check("قال المدير: «تجدر الإشارة إلى أن المبادرة نجحت»")
    assert [(f.code, f.match, f.severity) for f in report.findings] == [
        ("TG-004", "quoted", "warn")
    ]
    assert not report.blocked


@pytest.mark.parametrize(
    "text",
    [
        "نتائج مضمونة",  # claims-check: allow
        "دقة 100% في الحساب",  # claims-check: allow
        "Results are guaranteed",  # claims-check: allow
        "النظام متوافق",  # claims-check: allow
    ],
)
def test_absolute_claims_block(text):
    report = default_gate("ae").check(text)
    assert any(f.code == "TG-010" and f.category == "ABS" for f in report.findings)
    assert report.blocked


def test_quotes_do_not_exempt_absolute_claims():
    report = default_gate("ae").check("«نتائج مضمونة»")  # claims-check: allow
    assert [f.code for f in report.findings] == ["TG-010"]


def test_content_word_is_only_a_review_item():
    report = default_gate("ae").check("المضمون واضح")  # claims-check: allow
    assert [(f.code, f.severity) for f in report.findings] == [("TG-003", "warn")]


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("( قوس", ["TG-020"]),
        ("قوس )", ["TG-020"]),
        ("[أ (ب] ج)", ["TG-020", "TG-020"]),
        ("«نص» (و [ب])", []),
        ("نص‮مقلوب", ["TG-021"]),
        ("نص⁧معزول⁩", ["TG-021", "TG-021"]),
        ("نص‏بعلامة", []),
    ],
)
def test_structural_checks(text, codes):
    findings = [f for f in default_gate("ae").check(text).findings if f.category == "STRUCT"]
    assert [f.code for f in findings] == codes
    assert all(f.severity == "block" for f in findings)


def test_rules_without_search_key_are_listed_for_review():
    gate = default_gate("ae")
    keyless = [r["id"] for r in PACK["rules"] if not r["patterns"] and r["market"] != "sa"]
    assert gate.review_rules == tuple(keyless)
    assert len(keyless) == 46  # 47 في الحزمة، منها M23 السعودي
    report = gate.check("نص سليم.")
    assert report.findings == () and report.verdict == "needs_review"


def test_clear_verdict_when_every_rule_is_deterministic():
    ruleset = rs.parse_ruleset({**PACK, "rules": [PACK["rules"][0]]}, _claims([]))
    assert TextGate(ruleset, "ae").check("نص سليم.").verdict == "clear"


def test_quoted_ranges():
    assert quoted_ranges('«أ «ب» ج» "د" "هـ') == [(3, 6), (0, 9), (10, 13)]
    assert quoted_ranges("“أ”") == [(0, 3)]


def test_normalize_maps_back_to_original_offsets():
    view = normalize("أَ  إبـــة", loose=True)
    assert view.text == "ا ابه"
    assert view.span(2, 5) == (4, 10)
    with pytest.raises(ValueError):
        view.span(1, 1)
    assert normalize("أة", loose=False).text == "أة"


def test_empty_key_is_rejected():
    with pytest.raises(ValueError):
        compile_pattern("َ ", loose=True)


def _claims(rules):
    return {"format_version": 1, "version": 1, "category": "ABS", "rules": rules}


RULE = {
    "id": "X01", "category": "A", "phrase": "ع", "status": "banned",
    "alternative": "ب", "reason": "س", "patterns": ["ع"],
}  # fmt: skip


@pytest.mark.parametrize(
    ("pack", "claims"),
    [
        ({**PACK, "format_version": 1}, _claims([])),
        (PACK, {"format_version": 2}),
        ({**PACK, "pack": None}, _claims([])),
        ({**PACK, "rules": [RULE, RULE]}, _claims([])),
        ({**PACK, "rules": ["x"]}, _claims([])),
        ({**PACK, "rules": [{**RULE, "status": "x"}]}, _claims([])),
        ({**PACK, "rules": [{**RULE, "category": "Z"}]}, _claims([])),
        ({**PACK, "rules": [{**RULE, "patterns": [" "]}]}, _claims([])),
        ({**PACK, "rules": [{**RULE, "phrase": 3}]}, _claims([])),
        ({**PACK, "glossary": ["x"]}, _claims([])),
        ({**PACK, "rules": [{**PACK["rules"][0], "market": "eg"}]}, _claims([])),
        ({**PACK, "rules": [{**PACK["rules"][0], "glossary_term": 3}]}, _claims([])),
        ({**PACK, "rules": [{**PACK["rules"][0], "glossary_term": "Unknown"}]}, _claims([])),
        ({**PACK, "glossary": [PACK["glossary"][0]] * 2}, _claims([])),
        ({**PACK, "glossary": [{**PACK["glossary"][0], "preferred_ae": "أ، ب"}]}, _claims([])),
        ({**PACK, "glossary": [{**PACK["glossary"][0], "avoid": "أ"}]}, _claims([])),
    ],
)
def test_invalid_ruleset_is_rejected(pack, claims):
    with pytest.raises(rs.RulesetError):
        rs.parse_ruleset(pack, claims)


def test_duplicate_keys_are_rejected(tmp_path):
    pack = tmp_path / "p.json"
    pack.write_text('{"a": 1, "a": 2}', encoding="utf-8")
    claims = tmp_path / "c.yaml"
    claims.write_text("a: 1\na: 2\n", encoding="utf-8")
    with pytest.raises(rs.RulesetError):
        rs.load_ruleset.__wrapped__(pack, rs.CLAIMS_PATH)
    with pytest.raises(rs.RulesetError):
        rs.load_ruleset.__wrapped__(rs.PACK_PATH, claims)


def test_glossary_gives_one_preferred_term_per_market():
    ruleset = rs.load_ruleset()
    assert ruleset.preferred_term("customer", "ae") == "المتعامل"
    assert ruleset.preferred_term("Customer", "sa") == "المستفيد"
    assert ruleset.preferred_term("Service bundle", "ae") == "باقة الخدمات"
    assert ruleset.preferred_term("Service bundle", "sa") is None  # مصطلح إماراتي
    assert ruleset.preferred_term("Unknown", "ae") is None
    assert ruleset.version == "style-pack-v3+claims-v1"


def test_key_space_next_to_punctuation_is_literal():
    pattern = compile_pattern("ص: ", loose=True)
    assert [k for *_, k in pattern.finditer("ص: نص")] == ["exact"]
    assert list(pattern.finditer("ص:نص")) == []

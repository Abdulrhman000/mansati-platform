"""T-109: محوّل حزمة الأسلوب v3 إلى قواعد بوابة النص (DS-05.R002، DS-05.R003)."""

import json
import shutil
from pathlib import Path

import pytest

from scripts.ci import style_pack
from tests.file_samples import xlsx

ROOT = Path(__file__).resolve().parents[2]


def _document() -> dict:
    return json.loads((ROOT / style_pack.TARGET).read_text(encoding="utf-8"))


def test_committed_ruleset_matches_the_workbook():
    assert style_pack.main(["--check"]) == 0


def test_conversion_is_deterministic():
    data = (ROOT / style_pack.SOURCE).read_bytes()
    assert style_pack.render(style_pack.convert(data)) == style_pack.render(
        style_pack.convert(data)
    )


def test_ruleset_keeps_every_pack_entry():
    doc = _document()
    rules = doc["rules"]
    assert doc["pack"]["version"] == 3
    assert [c["id"] for c in doc["categories"]] == [chr(c) for c in range(ord("A"), ord("S"))]
    assert len(rules) == 341
    assert sum(r["status"] == "banned" for r in rules) == 218
    assert sum(r["status"] == "conditional" for r in rules) == 123
    assert sum(r["category"] == "Q" for r in rules) == 89
    q89 = next(r for r in rules if r["id"] == "Q89")
    assert q89["patterns"] == ["العناية بالمساجد"]
    assert q89["alternative"] and q89["reason"] is not None
    i08 = next(r for r in rules if r["id"] == "I08")
    assert i08["patterns"] == []  # بلا مفتاح بحث: يحتاج حكماً بشرياً


def test_glossary_has_one_preferred_term_per_entry():
    glossary = _document()["glossary"]
    assert len(glossary) == 109
    customer = glossary[0]
    assert customer["term_en"] == "Customer"
    assert customer["preferred_ae"] == "المتعامل"
    assert customer["preferred_sa"] == "المستفيد"
    assert customer["avoid"] == ["العميل", "الزبون"]
    assert all("،" not in g["preferred_ae"] for g in glossary)
    assert sum(bool(g["rule_id"]) for g in glossary) == 89  # بند Q لكل مصطلح له ما يُتجنب
    assert customer["rule_id"] == "Q01" and customer["patterns"] == ["العميل"]


def _by_id(items, key="id"):
    return {item[key]: item for item in items}


@pytest.mark.parametrize(
    ("rule_id", "market", "basis"),
    [
        ("M01", "ae", "phrase"),  # «في جهة حكومية إماراتية»
        ("M02", "sa", "phrase"),  # «في جهة حكومية سعودية»
        ("M24", "sa", "phrase"),
        ("M03", "all", "alternative"),  # «المتعامل (الإمارات) / المستفيد (السعودية)»
        ("N02", "ae", "category"),  # «قواعد الكتابة الرسمية في الإمارات»
        ("M05", "ae", "reference"),  # كود الإمارات
        ("M25", "all", "ambiguous"),  # فئة M بمرجع لا يسمي سوقاً
        ("Q01", "all", "glossary"),  # Customer: مقابل لكل سوق
        ("Q89", "ae", "glossary"),  # Mosque care: عمود السعودية فارغ
        ("A04", "all", "default"),
    ],
)
def test_every_rule_carries_a_derived_market(rule_id, market, basis):
    rule = _by_id(_document()["rules"])[rule_id]
    assert (rule["market"], rule["market_basis"]) == (market, basis)


def test_market_counts():
    doc = _document()
    rules = [(r["market"], r["market_basis"]) for r in doc["rules"]]
    terms = [(t["market"], t["market_basis"]) for t in doc["glossary"]]
    assert [sum(m == x for m, _ in rules) for x in ("ae", "sa", "all")] == [105, 3, 233]
    assert [r["id"] for r in doc["rules"] if r["market_basis"] == "ambiguous"] == ["M25", "M26"]
    assert [sum(m == x for m, _ in terms) for x in ("ae", "sa", "all")] == [63, 0, 46]
    assert sum(b == "ambiguous" for _, b in terms) == 4


def test_variant_approved_elsewhere_is_listed_not_matched():
    terms = _by_id(_document()["glossary"], "term_en")
    drivers = terms["Drivers / Accelerators / Outcomes"]
    assert drivers["patterns"] == ["المحفزات", "المعجلات"]
    assert drivers["unmatched"] == [{"variant": "المخرجات", "approved_for": "Outcome / Output"}]
    assert terms["Effectiveness"]["patterns"] == ["الفاعلية"]  # بلا ملاحظة القوسين


def test_check_reports_drift(tmp_path, capsys):
    (tmp_path / style_pack.SOURCE).parent.mkdir(parents=True)
    shutil.copy(ROOT / style_pack.SOURCE, tmp_path / style_pack.SOURCE)
    assert style_pack.main(["--check"], root=tmp_path) == 1
    assert style_pack.main([], root=tmp_path) == 0
    assert style_pack.main(["--check"], root=tmp_path) == 0
    (tmp_path / style_pack.TARGET).write_text("{}", encoding="utf-8")
    assert style_pack.main(["--check"], root=tmp_path) == 1
    assert "style-pack-v3.json" in capsys.readouterr().out


RULE_HEADER = list(style_pack.RULE_HEADER)
GLOSSARY_HEADER = list(style_pack.GLOSSARY_HEADER)
LISTS = [
    ["رمز الفئة", "اسم الفئة", "الوصف"],
    ["A", "افتتاحيات", "وصف"],
    [""],
    ["المستوى", "المعنى"],
    ["محظور", "يُستبدل"],
    ["يُراجع", "يُراجع في سياقه"],
]
RULE = ["A01", "A", "عبارة", "AR", "محظور", "احذف", "سبب", "", "", "مرجع", "مفتاح", "", "0", ""]
TERM = ["Customer", "المتعامل", "العميل، الزبون", "", "", "مرجع"]
LISTS_Q = [*LISTS[:2], ["Q", "مقابلات", "وصف"], *LISTS[2:]]
Q_RULE = ["Q01", "Q", "الزبون", "AR", "محظور", "المتعامل", "مقابل «Customer» المعتمد.", "", "",
          "مرجع", "الزبون", "", "0", ""]  # fmt: skip


def _book(lists=None, rules=None, glossary=None, drop=None) -> bytes:
    sheets = {
        style_pack.RULES_SHEET: [RULE_HEADER, *(rules if rules is not None else [RULE])],
        style_pack.CATEGORIES_SHEET: lists if lists is not None else LISTS,
        style_pack.GLOSSARY_SHEET: [["عنوان"], GLOSSARY_HEADER, *(glossary or [TERM])],
    }
    if drop:
        del sheets[drop]
    return xlsx(sheets)


def test_minimal_workbook_converts():
    doc = style_pack.convert(_book(rules=[RULE, [""]], glossary=[TERM, [""]]))
    assert doc["rules"][0]["patterns"] == ["مفتاح"]
    assert (doc["rules"][0]["market"], doc["rules"][0]["market_basis"]) == ("all", "default")
    assert doc["glossary"][0]["preferred_sa"] is None
    assert doc["glossary"][0]["market"] == "ae"
    assert doc["glossary"][0]["patterns"] == ["العميل", "الزبون"]


def test_glossary_rule_takes_its_term_market():
    saudi = ["Customer", "المتعامل", "العميل، الزبون", "المستفيد", "", "مرجع"]
    doc = style_pack.convert(_book(lists=LISTS_Q, rules=[Q_RULE], glossary=[saudi]))
    assert doc["rules"][0]["glossary_term"] == "Customer"
    assert (doc["rules"][0]["market"], doc["rules"][0]["market_basis"]) == ("all", "glossary")
    assert doc["glossary"][0]["rule_id"] == "Q01"
    assert doc["glossary"][0]["patterns"] == ["العميل"]  # «الزبون» يرصده البند


def test_mentioned_but_unresolved_market_is_ambiguous():
    mentioned = [*RULE[:6], "كما في السعودية.", *RULE[7:]]
    doc = style_pack.convert(_book(rules=[mentioned]))
    assert (doc["rules"][0]["market"], doc["rules"][0]["market_basis"]) == ("all", "ambiguous")


@pytest.mark.parametrize(
    "book",
    [
        _book(drop=style_pack.GLOSSARY_SHEET),
        _book(rules=[RULE, RULE]),
        _book(rules=[["B01", *RULE[1:]]]),
        _book(rules=[[*RULE[:4], "مقبول", *RULE[5:]]]),
        _book(rules=[[*RULE[:3], "FR", *RULE[4:]]]),
        _book(glossary=[["Customer", "المتعامل، العميل", "", "", "", ""]]),
        _book(glossary=[TERM, TERM]),
        _book(lists=LISTS[:3]),
        _book(lists=[*LISTS, ["مقبول", "؟"]]),
        _book(lists=LISTS_Q, rules=[[*Q_RULE[:6], "بلا ربط", *Q_RULE[7:]]]),
        _book(lists=LISTS_Q, rules=[[*Q_RULE[:6], "مقابل «Other» المعتمد.", *Q_RULE[7:]]]),
        _book(lists=LISTS_Q, rules=[Q_RULE, ["Q02", *Q_RULE[1:]]]),
        xlsx(
            {
                style_pack.RULES_SHEET: [["رأس آخر"]],
                style_pack.CATEGORIES_SHEET: LISTS,
                style_pack.GLOSSARY_SHEET: [GLOSSARY_HEADER],
            }
        ),
    ],
)
def test_malformed_workbook_is_rejected(book):
    with pytest.raises(style_pack.PackError):
        style_pack.convert(book)

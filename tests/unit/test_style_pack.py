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
    assert doc["glossary"][0]["preferred_sa"] is None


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

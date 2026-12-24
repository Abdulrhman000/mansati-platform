"""T-203: قراءة ملف أداة التصفير إلى قواعد، وقبول «لا فقد قواعد» (C25، DS-04.R003، DS-04.R006).

العدّ هنا بقراءة مستقلة للملف (``tests/zb_tool_samples.py``)، لا بكود المستورد."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from functools import lru_cache
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from app.engines.api import PATTERNS, STEP_PATTERNS, RuleSet, v1_hub
from app.integration.api import FileRejected, ImportLimits, read_book
from app.shared import contracts
from app.zero_bureaucracy.tool_file import read_tool, tool_map, wanted_sheets
from app.zero_bureaucracy.tool_import import _report, changes
from app.zero_bureaucracy.triage import PLATFORM_RULES, platform_rules
from tests import zb_tool_samples as f
from tests import zb_triage_samples as t
from tests.file_samples import xlsx
from tests.proposed_contracts import ruleset_block, ruleset_contracts  # noqa: F401

LIMITS = ImportLimits.from_defaults()
P, S = f.PATTERNS, f.SETTINGS
V1_SHA256 = "61136370049f39202181f36f78b5e4591999a2cb41b0b8eba7b08040bdd8e378"
V1 = json.loads((PLATFORM_RULES.parent / "ruleset-v1.json").read_text(encoding="utf-8"))


def read(data, base=None, platform=None):
    book = read_book(data, f.NAME, LIMITS, wanted_sheets())
    return read_tool(book, base or platform_rules(), platform)


@lru_cache(maxsize=1)
def source():
    return read(f.source(), V1)


def in_area(area, status=None):
    return [i for i in source().items if i["area"] == area and status in (None, i["status"])]


def places(area, sheet=None):
    return {i["cell"] for i in in_area(area) if sheet in (None, i["sheet"])}


def column(sheet, letter, first=1, last=10**6):
    """أرقام أسطر العمود التي فيها نص أو معادلة."""
    refs = (re.fullmatch(rf"{letter}(\d+)", ref) for ref in f.cells(sheet))
    return {int(m[1]) for m in refs if m and first <= int(m[1]) <= last}


# --- لا فقد ---


def test_every_pattern_and_threshold_is_imported():
    rows = {r for r in column(P, "A") if f.cells(P)[f"A{r}"][0] in PATTERNS and r < 20}
    assert len(rows) == 14
    content = {p["code"]: p for p in source().content["patterns"]}
    for r in rows:
        code, name, limit = (f.cells(P)[f"{c}{r}"][0] for c in "ABD")
        assert content[code]["name_ar"] == name
        assert float(content[code]["threshold"]["value"]) == float(limit)
        assert f"{P}!D{r}" in content[code]["threshold"]["source_ar"]
    assert len(in_area("patterns", "imported")) == 28
    assert len(in_area("patterns", "not_imported")) == 14  # النص الإرشادي لكل نمط محفوظ بسببه


def test_every_phrase_is_imported_in_the_order_of_the_tool():
    rows = sorted(column(P, "A", 24, 83) & column(P, "B", 24, 83))
    assert len(rows) == 53
    expected = [(f.cells(P)[f"B{r}"][0], f.cells(P)[f"A{r}"][0], r) for r in rows]
    found = sorted(source().content["dictionary"], key=lambda p: p["priority"])
    assert [(p["phrase"], p["pattern"], p["priority"]) for p in found] == expected
    assert {i["cell"] for i in in_area("dictionary", "imported")} == {f"B{r}" for r in rows}


def test_every_setting_list_value_and_criterion_is_accounted_for():
    settings = {f"B{r}" for r in column(S, "B") if r > 4}
    assert len(settings) == 100 and places("settings") == settings | {"B49"}  # اسم نموذج بلا قيمة
    lists = "01_Lists_Settings"
    assert (
        places("lists") == {f"B{r}" for r in column(lists, "B", 6)} and len(places("lists")) > 200
    )
    coded = {
        sheet: {r for r in column(sheet, "A")
                if re.fullmatch(r"[A-Z]+-\d+", f.cells(sheet)[f"A{r}"][0])}
        for sheet in ("22_Masters", "05_ZB_AI_Matrix")
    }  # fmt: skip
    assert [len(rows) for rows in coded.values()] == [30, 17]
    for sheet, rows in coded.items():
        assert {f"A{r}:K{r}" for r in rows} <= places("criteria", sheet)
    assert len(places("human_act")) == 3


def test_every_rule_formula_is_accounted_for():
    for sheet in tool_map()["formulas"]:
        rules = {ref for ref, (_, formula) in f.cells(sheet).items()
                 if formula and re.fullmatch(r"[A-Z]+6", ref)}  # fmt: skip
        assert rules and rules == places("formulas", sheet)
    assert places("formulas", "19_Exec_Dashboard") == {"A55"}


def test_every_sheet_and_item_has_a_known_state_and_reason():
    assert [s["sheet"] for s in source().sheets] == list(f.paths())
    reasons = tool_map()["reasons"]
    for row in (*source().items, *source().sheets):
        assert row["reason"] is None or reasons[row["reason"]].strip()
        assert row["reason"] not in ("unknown", "unknown_sheet")
    for item in source().items:
        assert (item["status"] == "imported") == (item["target"] is not None)
        assert item["status"] == "imported" or item["reason"]


def test_every_imported_target_is_in_the_ruleset():
    content = source().content
    named = {"dictionary": "phrase", "patterns": "code", "ranking": "key"}
    for item in in_area("settings", "imported") + in_area("patterns", "imported"):
        part, key, *rest = item["target"].split(".")
        node = content[part]
        row = next(r for r in node if r[named[part]] == key) if part in named else node[key]
        assert not rest or row[rest[0]]
        if part == "thresholds" or rest == ["threshold"]:
            stated = row["threshold"] if rest else row
            assert float(stated["value"]) == float(item["value"])
            assert f"{item['sheet']}!{item['cell']}" in stated["source_ar"]


# --- نسخة المنصة ---


def test_the_platform_ruleset_is_the_import_of_the_owner_file():
    made = RuleSet.model_validate(source().content).model_dump(mode="json")
    assert made == platform_rules()
    assert source().tool_version == "2.0"


def test_v2_confirms_the_five_estimates_and_keeps_what_the_file_does_not_say():
    old, new = (RuleSet.model_validate(r) for r in (V1, platform_rules()))
    guessed = [p.code for p in old.patterns if p.threshold.basis == "estimated"]
    assert guessed == ["WP-09", "WP-11", "WP-12", "WP-13", "WP-14"]
    values = {p.code: p.threshold for p in new.patterns}
    assert all((values[c].value, values[c].basis) == (1, "sourced") for c in guessed)
    assert new.waste_source_ar == old.waste_source_ar and "[تقدير]" in new.waste_source_ar
    assert [(p.code, p.waste, p.drives) for p in new.patterns] == [
        (p.code, p.waste, p.drives) for p in old.patterns]  # fmt: skip
    assert {c.key for c in new.ranking if c.weight is None} == {
        "digital_readiness", "risk", "regulatory_dependency"}  # fmt: skip


def test_v1_stays_as_published_and_its_records_replay():
    """بصمة v1 كما نُشرت في T-202: سجل قديم يحمل محتواها يُعاد كما كان."""
    raw = (PLATFORM_RULES.parent / "ruleset-v1.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == V1_SHA256
    engine = v1_hub()
    assert "triage.ladder" in {e["engine_id"] for e in engine.catalog()}
    assert RuleSet.model_validate(V1).model_dump(mode="json")["dictionary"] != (
        platform_rules()["dictionary"])  # fmt: skip


# --- المملكة ---


def test_saudi_content_is_flagged_and_never_enters_the_rules():
    flagged = [i for i in source().items if i["ksa"]]
    assert {i["label"] for i in flagged} >= {"C_Currency", "AgenticStageList"}
    assert all(i["status"] == "not_imported" for i in flagged)
    sheets = {s["sheet"] for s in source().sheets if s["ksa"]}
    assert {"14_Payment_Sadad", "00_Country_Profile_Bilingual"} <= sheets
    assert not re.search(
        tool_map()["ksa_pattern"], json.dumps(source().content, ensure_ascii=False)
    )
    assert "إماراتي" in tool_map()["ksa_notice_ar"]


# --- ملف الجهة ---


def test_an_entity_file_calibrates_and_keeps_what_it_does_not_say():
    base = platform_rules()
    risk = next(c for c in base["ranking"] if c["key"] == "risk")
    risk.update(weight="10", source_ar="محضر معايرة")
    data = f.edited((P, "D14", "0.34999999999999998"), (S, "B89", "9000"),
                    (P, "A77", "WP-10"), (P, "B77", "مراجعة ثانية"))  # fmt: skip
    made = read(data, base, platform_rules())
    assert made.problems == []
    nine = next(p for p in made.content["patterns"] if p["code"] == "WP-09")["threshold"]
    assert (nine["value"], nine["basis"]) == ("0.35", "calibrated")
    volume = made.content["thresholds"]["agent_volume"]
    assert (volume["value"], volume["basis"]) == ("9000", "calibrated")
    assert made.content["thresholds"]["auto_readiness"]["basis"] == "sourced"
    kept = next(c for c in made.content["ranking"] if c["key"] == "risk")
    assert (kept["weight"], kept["source_ar"]) == ("10", "محضر معايرة")
    new = RuleSet.model_validate(made.content).model_dump(mode="json")
    found = {c["field"]: (c["before"], c["after"]) for c in changes(base, new)}
    assert found == {
        "patterns.WP-09.threshold.value": ("1", "0.35"),
        "patterns.WP-09.threshold.basis": ("sourced", "calibrated"),
        "thresholds.agent_volume.value": ("5000", "9000"),
        "thresholds.agent_volume.basis": ("sourced", "calibrated"),
        "dictionary.مراجعة ثانية.phrase": (None, "مراجعة ثانية"),
        "dictionary.مراجعة ثانية.pattern": (None, "WP-10"),
        "dictionary.مراجعة ثانية.priority": (None, "77"),
    }


def test_a_removed_pattern_returns_and_a_second_name_hides_nothing():
    base = platform_rules()
    base["patterns"] = base["patterns"][:3]
    alias = "<definedName name=\"AAA\">'01B_Settings_Engine'!$B$89</definedName><definedName "
    data = f.edited(
        (S, "B89", "9000"), rename={"<definedNames><definedName ": "<definedNames>" + alias}
    )
    made = read(data, base, platform_rules())
    assert made.problems == []
    assert [p["code"] for p in made.content["patterns"]] == list(PATTERNS)
    assert made.content["thresholds"]["agent_volume"]["value"] == "9000"


def test_a_setting_name_moved_to_another_column_or_cell_is_refused():
    with ZipFile(f.SOURCE) as file:
        book = file.read("xl/workbook.xml").decode()
    [old] = re.findall(r'name="AG_MinVolume"[^>]*>[^<]*', book)
    for cell in ("$C$89", "$B$34"):  # عمود آخر، وخلية إعداد آخر
        data = f.edited(rename={old: old.replace("$B$89", cell)})
        assert "missing_setting" in {p["code"] for p in read(data).problems}


def test_logic_numbers_come_from_the_formulas():
    k6 = next(x for x in (_formula("47_Digital_Complexity", "K6"),))
    data = f.edited(
        ("47_Digital_Complexity", "K6", "=" + k6.replace("MIN(20,$D6*4)", "MIN(25,$D6*3)")),
        ("51_Agentic_Candidacy", "F6",
         "=" + _formula("51_Agentic_Candidacy", "F6").replace(">=4", ">=3")),
    )  # fmt: skip
    made = read(data, None, platform_rules())
    screens = next(c for c in made.content["complexity"] if c["field"] == "screens")
    assert (screens["cap"], screens["multiplier"], screens["offset"]) == ("25", "3", "0")
    assert made.content["thresholds"]["agent_data_readiness"]["value"] == "3"


def test_unknown_content_is_listed_not_dropped():
    data = f.edited((S, "B400", "7"), (P, "A77", "WP-11"), (P, "B77", "بنتيجة"),
                    ("22_Masters", "A60", "معيار جديد"), ("01_Lists_Settings", "A400", "NewList"),
                    ("01_Lists_Settings", "B400", "قيمة"),
                    ("44_Procedure_Registry", "ZZ6", "=1+1"),
                    rename={'name="23_AI_Prompt_Library"': 'name="ورقة جديدة"'})  # fmt: skip
    made = read(data, None, platform_rules())
    reasons = {(i["sheet"], i["cell"]): i["reason"] for i in made.items}
    assert reasons[S, "B400"] == reasons["22_Masters", "A60:K60"] == "unknown"
    assert reasons["01_Lists_Settings", "B400"] == "unknown"
    assert reasons["44_Procedure_Registry", "ZZ6"] == "unknown"
    assert reasons[P, "B77"] == "repeated_phrase"
    assert len(made.content["dictionary"]) == 53
    assert {"sheet": "ورقة جديدة", "reason": "unknown_sheet", "ksa": False} in made.sheets


# --- الرفض ---


def _formula(sheet, ref):
    with ZipFile(f.SOURCE) as file:
        root = ET.fromstring(file.read(f.paths()[sheet]))  # noqa: S314 - ملف المستودع
    return next(c for c in root.iter(f"{f.M}c") if c.get("r") == ref).find(f"{f.M}f").text


@pytest.mark.parametrize(
    ("change", "place", "code"),
    [
        ((P, "D14", None), (P, "D14"), "invalid_value"),
        ((P, "D14", "واحد"), (P, "D14"), "invalid_value"),
        ((P, "D14", "-1"), (P, "D14"), "invalid_value"),
        ((P, "D14", "1e99"), (P, "D14"), "invalid_value"),
        ((P, "C14", "س" * 2001), (P, "C14:I14"), "text_too_long"),
        ((P, "D14", "=1+1"), (P, "D14"), "invalid_value"),
        ((P, "B14", "=B13"), (P, "B14"), "invalid_value"),
        ((P, "A14", "WP-15"), (P, "A14"), "unknown_pattern"),
        ((P, "A14", "WP-08"), (P, "A14"), "unknown_pattern"),
        ((P, "B40", None), (P, "A40"), "invalid_phrase"),
        ((P, "A40", "WP-01"), (P, "A40"), "invalid_phrase"),
        ((P, "B40", "=A1"), (P, "B40"), "invalid_value"),
        ((P, "D5", "حد"), (P, "A5"), "not_the_tool"),
        ((P, "A21", "قاموس آخر"), (P, "A5"), "not_the_tool"),
        ((S, "B89", ""), (S, "B89"), "invalid_value"),
        ((S, "B121", "=30"), (S, "B121"), "invalid_value"),
        (("44_Procedure_Registry", "X6", "=1"), ("44_Procedure_Registry", "X6"), "changed_logic"),
        (("50_Treatment_Engine", "G6", None), ("50_Treatment_Engine", "G6"), "changed_logic"),
        (("47_Digital_Complexity", "K6", "=1"), ("47_Digital_Complexity", "K6"), "changed_logic"),
        (("51_Agentic_Candidacy", "F6", "=4"), ("51_Agentic_Candidacy", "F6"), "changed_logic"),
        (("19_Exec_Dashboard", "A55", None), ("19_Exec_Dashboard", "A55"), "changed_logic"),
    ],
)  # fmt: skip
def test_a_malformed_file_yields_problems_and_no_rules(change, place, code):
    made = read(f.edited(change), None, platform_rules())
    assert made.content is None and made.items == [] and made.sheets == []
    assert (*place, code) in {(p["sheet"], p["cell"], p["code"]) for p in made.problems}
    assert all(re.search("[ء-ي]", p["message"]) for p in made.problems)


def test_a_complexity_term_of_another_shape_is_refused():
    text = _formula("47_Digital_Complexity", "K6")
    for new in ("MIN(20,$E6/0)", "MIN(20,$E6+2)", "MIN(20,$D6*4)"):
        change = ("47_Digital_Complexity", "K6", "=" + text.replace("MIN(20,$E6/2)", new))
        assert [p["code"] for p in read(f.edited(change)).problems] == ["changed_logic"]


def test_a_missing_sheet_setting_or_moved_name_is_refused():
    made = read(xlsx({"أخرى": [["1"]]}))
    assert {p["code"] for p in made.problems} == {"missing_sheet"}
    assert len(made.problems) == len(wanted_sheets())
    for old, code in (('name="AG_MinVolume"', "missing_setting"), ('name="PAT_T9"', "moved_name")):
        made = read(f.edited(rename={old: 'name="Other"'}), None, platform_rules())
        assert made.content is None and code in {p["code"] for p in made.problems}


def test_the_file_is_checked_before_it_is_read():
    for data, name, code in (
        (b"", f.NAME, "empty"),
        (b"A,B\n1,2\n", "tool.csv", "unsupported_type"),
        (f.source(), "tool.pdf", "extension_mismatch"),
    ):
        with pytest.raises(FileRejected) as caught:
            read_book(data, name, LIMITS, wanted_sheets())
        assert caught.value.code == code
    small = replace(LIMITS, max_rows=10)
    with pytest.raises(FileRejected) as caught:
        read_book(f.source(), f.NAME, small, wanted_sheets())
    assert caught.value.code == "table_limits"


def test_the_patterns_of_a_phrase_are_the_step_patterns():
    assert {p["pattern"] for p in source().content["dictionary"]} == set(STEP_PATTERNS)


# --- العقد المقترح ---


def document(**changes_):
    base = ruleset_block("valid-saved")
    return {**base, "import": ruleset_block("valid-import"), **changes_}


def test_the_proposed_contract_accepts_real_output(ruleset_contracts):  # noqa: F811
    contracts.validate("zb-ruleset", ruleset_block("valid-saved"))
    contracts.validate("zb-ruleset", document())
    made = read(f.source(), None, platform_rules())
    report = _report(made, changes(V1, platform_rules()), True)
    real = {**ruleset_block("valid-import"), **report}
    contracts.validate("zb-ruleset", document(content=platform_rules(), **{"import": real}))
    contracts.validate("zb-ruleset", {
        **ruleset_block("valid-saved"),
        "content": RuleSet.model_validate(t.rules()).model_dump(mode="json")})  # fmt: skip


def test_the_proposed_contract_refuses_its_invalid_examples(ruleset_contracts):  # noqa: F811
    examples = ruleset_block("invalid-changes")
    assert len(examples) == 3
    for example in examples.values():
        body = document()
        for path, value in example["set"].items():
            node, *keys = body, *path.split(".")
            for key in keys[:-1]:
                node = node[int(key) if isinstance(node, list) else key]
            node[keys[-1]] = value
        with pytest.raises(contracts.ContractError, match=example["text"]):
            contracts.validate("zb-ruleset", body)

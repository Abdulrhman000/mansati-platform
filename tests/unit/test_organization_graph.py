"""T-101b: قراءة ملف الهيكل وفحصه صافياً (DS-02.R008): الأوراق والرؤوس العربية والإنجليزية،
وأخطاء السطر برقمه، والمكرر، والمراجع، والمستويات، والدورات، والدمج بالرمز."""

from __future__ import annotations

import pytest

from app.integration.api import ImportLimits, Table, read_tables
from app.organization.graph import (
    Graph,
    Link,
    Person,
    Position,
    Unit,
    changed,
    merge,
    parse,
)
from tests import org_samples as o

LIMITS = ImportLimits.from_defaults()
UNITS = o.UNITS_HEADER


def table(name, *rows):
    return Table(name, tuple(tuple(r) for r in rows))


def codes(issues):
    return [(i.sheet, i.line, i.code) for i in issues]


EMPTY = Graph()


def run(*tables, existing=EMPTY, entity="units"):
    parsed, issues = parse(tables, entity)
    if issues:
        return parsed, None, issues
    graph, issues = merge(existing, parsed)
    return parsed, graph, issues


def test_generated_500_units_parse_and_merge_cleanly():
    tables = read_tables(o.org_xlsx(), "هيكل.xlsx", LIMITS)
    parsed, graph, issues = run(*tables)
    assert issues == []
    assert (len(graph.units), len(graph.positions), len(graph.people)) == (500, 500, 500)
    assert len(graph.links) == 5 * 8
    assert graph.units["S1.D1"] == Unit("S1.D1", "الإدارة 1-1", "department", "Unit S1.D1", "S1")
    assert graph.positions["P-S1.D1"].reports_to_code == "P-S1"
    assert graph.people["E-S1"].leadership_level == "top_leadership"
    assert Link("S1.D2", "depends_on", "S1.D1") in graph.links
    assert parsed.ignored_sheets == ()


def test_english_headers_and_values_csv():
    rows = [["code", "name_ar", "level", "parent_code"], ["A", "أ", "sector", ""],
            ["B", "ب", "Department", "A"]]  # fmt: skip
    tables = read_tables(o.s.csv_file(rows), "units.csv", LIMITS)
    _, graph, issues = run(*tables)
    assert issues == [] and graph.units["B"].level == "department"


def test_csv_entity_selects_sheet():
    _, graph, issues = run(table("", ["code", "title_ar", "unit_code"], ["P1", "رئيس", "A"]),
                           existing=Graph(units={"A": Unit("A", "أ", "sector")}),
                           entity="positions")  # fmt: skip
    assert issues == [] and graph.positions["P1"].unit_code == "A"


def test_unknown_sheets_are_reported_not_read_and_blank_rows_skipped():
    parsed, _, issues = run(
        table("تعليمات", ["اقرأ أولاً"]),
        table("الوحدات", ["", ""], UNITS, ["A", "أ", "", "قطاع", ""], ["", "", "", "", ""]),
    )
    assert issues == [] and parsed.ignored_sheets == ("تعليمات",)
    # رقم السطر الحقيقي في الملف، والحالة غير المذكورة None (يبقى المحفوظ، Q-237)
    assert parsed.units == ((3, Unit("A", "أ", "sector", status=None)),)


def test_no_known_sheet_and_empty_file():
    assert codes(run(table("x", ["a"]))[2]) == [("الملف", 1, "no_known_sheet")]
    assert codes(run(table("الوحدات", UNITS))[2]) == [("الملف", 1, "empty")]


def test_header_errors():
    issues = run(table("الوحدات", ["الرمز", "code", "الاسم"]))[2]
    assert codes(issues) == [("الوحدات", 1, "duplicate_column"), ("الوحدات", 1, "missing_column")]
    assert issues[1].as_dict()["message"] == "الوحدات، السطر 1: العمود الإلزامي المستوى غير موجود"


@pytest.mark.parametrize(
    ("row", "code"),
    [
        (["", "أ", "", "قطاع", ""], "required"),
        (["رمز عربي", "أ", "", "قطاع", ""], "invalid_code"),
        (["A", "أ" * 201, "", "قطاع", ""], "too_long"),
        (["A", "أ", "", "مديرية", ""], "invalid_level"),
        (["A", "أ", "", "قسم", "B C"], "invalid_code"),
    ],
)
def test_row_errors_carry_line_numbers(row, code):
    issues = run(table("الوحدات", UNITS, ["OK", "سليم", "", "قطاع", ""], row))[2]
    assert codes(issues) == [("الوحدات", 3, code)]
    assert issues[0].message


def test_row_errors_stop_before_references():
    issues = run(table("الوحدات", UNITS, ["", "أ", "", "قطاع", ""], ["B", "ب", "", "قسم", "Z"]))[2]
    assert codes(issues) == [("الوحدات", 2, "required")]


def test_other_value_tables():
    issues = run(
        table("الأشخاص", o.PEOPLE_HEADER, ["E1", "س", "", "رئيس"]),
        table("العلاقات", o.LINKS_HEADER, ["A", "يجاور", "B"]),
    )[2]
    assert codes(issues) == [("الأشخاص", 2, "invalid_leadership"), ("العلاقات", 2, "invalid_kind")]


def test_duplicates_in_file():
    issues = run(
        table("الوحدات", UNITS, ["A", "أ", "", "قطاع", ""], ["A", "أ2", "", "قطاع", ""]),
        table("العلاقات", o.LINKS_HEADER, ["A", "يعتمد على", "B"], ["A", "depends_on", "B"]),
    )[2]
    assert codes(issues) == [("الوحدات", 3, "duplicate"), ("العلاقات", 3, "duplicate")]
    assert "السطر 2" in issues[0].message


def test_second_sheet_of_same_entity_is_ignored():
    parsed, _, _ = run(table("units", UNITS, ["A", "أ", "", "قطاع", ""]), table("الوحدات", ["x"]))
    assert parsed.ignored_sheets == ("الوحدات",)


def test_reference_and_level_errors():
    issues = run(
        table("الوحدات", UNITS,
              ["S", "قطاع", "", "قطاع", ""],
              ["X", "قطاع تابع", "", "قطاع", "S"],
              ["D", "إدارة يتيمة", "", "إدارة", ""],
              ["E", "إدارة", "", "إدارة", "NOPE"],
              ["C", "قسم", "", "قسم", "S"],
              ["F", "إدارة تحت قسم", "", "إدارة", "C"]),
        table("الوظائف", o.POSITIONS_HEADER, ["P1", "رئيس", "NOPE", "P9"]),
        table("الأشخاص", o.PEOPLE_HEADER, ["E1", "س", "P9", ""]),
        table("العلاقات", o.LINKS_HEADER, ["S", "يعتمد على", "Z"], ["S", "يعتمد على", "S"]),
    )[2]  # fmt: skip
    assert codes(issues) == [
        ("الوحدات", 3, "sector_with_parent"), ("الوحدات", 4, "parent_required"),
        ("الوحدات", 5, "unknown_parent"), ("الوحدات", 7, "level_order"),
        ("الوظائف", 2, "unknown_position"), ("الوظائف", 2, "unknown_unit"),
        ("الأشخاص", 2, "unknown_position"),
        ("العلاقات", 2, "unknown_unit"), ("العلاقات", 3, "self_link"),
    ]  # fmt: skip


def test_department_under_department_is_allowed():
    rows = [
        ["S", "س", "", "قطاع", ""],
        ["D1", "د", "", "إدارة", "S"],
        ["D2", "د", "", "إدارة", "D1"],
    ]
    assert run(table("الوحدات", UNITS, *rows))[2] == []


def test_unit_cycle_reported_once_on_first_file_line():
    issues = run(table("الوحدات", UNITS, ["S", "س", "", "قطاع", ""], ["A", "أ", "", "إدارة", "B"],
                       ["B", "ب", "", "إدارة", "C"], ["C", "ج", "", "إدارة", "A"]))[2]  # fmt: skip
    assert codes(issues) == [("الوحدات", 3, "cycle")]
    assert "A ← B ← C ← A" in issues[0].message


def test_reporting_cycle_and_self_report():
    existing = Graph(units={"S": Unit("S", "س", "sector")})
    rows = [["P1", "ر", "S", "P2"], ["P2", "ر", "S", "P1"], ["P3", "ر", "S", "P3"]]
    issues = run(table("الوظائف", o.POSITIONS_HEADER, *rows), existing=existing)[2]
    assert codes(issues) == [("الوظائف", 2, "cycle"), ("الوظائف", 4, "cycle")]


def test_merge_updates_by_code_and_checks_against_existing():
    existing = Graph(
        units={"S": Unit("S", "س", "sector"), "D": Unit("D", "د", "department", None, "S")},
        positions={"P": Position("P", "ر", "D")},
        people={"E": Person("E", "م", None, "P")},
        links=frozenset({Link("S", "depends_on", "D")}),
    )
    _, graph, issues = run(table("الوحدات", UNITS, ["D", "د الجديدة", "", "إدارة", "S"],
                                 ["N", "ن", "", "قسم", "D"]), existing=existing)  # fmt: skip
    assert issues == []
    assert changed(existing.units, graph.units) == (["N"], ["D"])
    assert graph.positions == existing.positions and graph.links == existing.links


def test_merge_rejects_cycle_through_existing_units():
    existing = Graph(units={"S": Unit("S", "س", "sector"),
                            "A": Unit("A", "أ", "department", None, "S"),
                            "B": Unit("B", "ب", "department", None, "A")})  # fmt: skip
    issues = run(table("الوحدات", UNITS, ["A", "أ", "", "إدارة", "B"]), existing=existing)[2]
    assert codes(issues) == [("الوحدات", 2, "cycle")]


def test_level_change_that_lifts_an_existing_child_is_rejected():
    existing = Graph(units={"S": Unit("S", "س", "sector"),
                            "D": Unit("D", "د", "department", None, "S"),
                            "K": Unit("K", "ك", "department", None, "D")})  # fmt: skip
    issues = run(table("الوحدات", UNITS, ["D", "د", "", "قسم", "S"]), existing=existing)[2]
    assert codes(issues) == [("الوحدات", 2, "level_order")]
    assert "«K»" in issues[0].message

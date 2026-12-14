"""T-102b: أوراق الاختصاصات و SOP وخطواتها و RACI صافيةً (DS-02.R001، DS-02.R002): القراءة والقيم
العربية، والمراجع، و"رفض RACI ناقص" (02 C2)، والاستبدال لكل خطوة، وعلامات المراجعة بعد تغيّر
الهيكل."""

from __future__ import annotations

from app.integration.api import Table
from app.organization.duties import drop_steps, incomplete, merge_duties, review_marks
from app.organization.graph import Assignment, Graph, Step, merge, parse
from tests import org_samples as o


def tables(sheets):
    return [Table(name, tuple(tuple(r) for r in rows)) for name, rows in sheets.items()]


def run(sheets, existing=None):
    existing = existing or Graph()
    parsed, issues = parse(tables(sheets))
    assert issues == [], issues
    structure, issues = merge(existing, parsed)
    assert issues == [], issues
    return merge_duties(existing, structure, parsed)


def codes(issues):
    return [(i.sheet, i.line, i.code) for i in issues]


BASE, _ = run(o.full_rows())


def with_sheet(name, *rows):
    sheets = o.full_rows()
    sheets[name] = [sheets[name][0], *rows]
    return sheets


def test_full_file_reads_arabic_values_and_builds_the_matrix():
    graph, issues = BASE, []
    assert issues == []
    assert graph.mandates["M1"].unit_code == "S1.D1"
    assert graph.sops["SOP-1"].owner_position_code == "P-S1.D1.C1"
    assert [graph.steps[("SOP-1", n)].task_class for n in (1, 2)] == ["scheduled", "approval_gated"]
    roles = sorted((a.step_no, a.role, a.position_code) for a in graph.raci)
    assert roles == [(1, "A", "P-S1.D1"), (1, "I", "P-S1"), (1, "R", "P-S1.D1.C1"),
                     (2, "A", "P-S1.D1"), (2, "C", "P-S1.D2"), (2, "R", "P-S1.D1.C1")]  # fmt: skip


def test_english_sheet_and_column_names():
    header = ["sop_code", "step_no", "role", "position_code"]
    rows = [["SOP-1", "1", "r", "P-S1.D1.C1"], ["SOP-1", "1", "a", "P-S1.D2"]]
    sheets = {"raci": [header, *rows]}
    graph, issues = run(sheets, BASE)
    assert issues == []
    assert {(a.role, a.position_code) for a in graph.raci if a.step_no == 1} == {
        ("R", "P-S1.D1.C1"), ("A", "P-S1.D2")}  # fmt: skip


def test_row_errors_have_arabic_messages_and_lines():
    sheets = {
        "خطوات الإجراءات": [o.STEPS_HEADER, ["SOP-1", "0", "خطوة", "M1", "مجدولة"],
                             ["SOP-1", "x", "خطوة", "M1", "عاجلة"], ["SOP-1", "3", "", "M1", ""]],
        "مصفوفة RACI": [o.RACI_HEADER, ["SOP-1", "1", "Z", "P-S1"], ["SOP-1", "1", "R", "P-S1"],
                        ["SOP-1", "1", "R", "P-S1"]],
        "الاختصاصات": [o.MANDATES_HEADER, ["M9", "S1", "ن" * 2001]],
    }  # fmt: skip
    parsed, issues = parse(tables(sheets))
    assert codes(issues) == [
        ("خطوات الإجراءات", 2, "invalid_step_no"), ("خطوات الإجراءات", 3, "invalid_step_no"),
        ("خطوات الإجراءات", 3, "invalid_task_class"), ("خطوات الإجراءات", 4, "required"),
        ("خطوات الإجراءات", 4, "required"), ("مصفوفة RACI", 2, "invalid_role"),
        ("مصفوفة RACI", 4, "duplicate"), ("الاختصاصات", 2, "too_long"),
    ]  # fmt: skip
    assert issues[0].as_dict()["message"] == (
        "خطوات الإجراءات، السطر 2: رقم الخطوة عدد صحيح من 1 إلى 999")  # fmt: skip
    assert "مجدولة أو تتطلب اعتماداً" in issues[2].message


def test_references_are_checked_against_the_merged_graph():
    sheets = {
        "الاختصاصات": [o.MANDATES_HEADER, ["M9", "X9", "نص"]],
        "الإجراءات": [o.SOPS_HEADER, ["SOP-9", "عنوان", "X9", "P-X"]],
        "خطوات الإجراءات": [o.STEPS_HEADER, ["SOP-8", "1", "خطوة", "M8", "مجدولة"],
                             ["SOP-1", "3", "خطوة", "M2", "مجدولة"]],
        "مصفوفة RACI": [o.RACI_HEADER, ["SOP-7", "1", "R", "P-X"]],
    }  # fmt: skip
    _, issues = run(sheets, BASE)
    assert codes(issues) == [
        ("الاختصاصات", 2, "unknown_unit"), ("الإجراءات", 2, "unknown_position"),
        ("الإجراءات", 2, "unknown_unit"), ("خطوات الإجراءات", 2, "unknown_mandate"),
        ("خطوات الإجراءات", 2, "unknown_sop"), ("خطوات الإجراءات", 3, "mandate_outside_unit"),
        ("خطوات الإجراءات", 3, "raci_no_a"), ("خطوات الإجراءات", 3, "raci_no_r"),
        ("مصفوفة RACI", 2, "unknown_position"), ("مصفوفة RACI", 2, "unknown_step"),
    ]  # fmt: skip


def test_incomplete_raci_is_rejected():
    rows = o.duty_rows()["مصفوفة RACI"]
    cases = {
        "raci_no_r": [r for r in rows[1:] if not (r[1] == "1" and r[2] == "R")],
        "raci_many_r": [*rows[1:], ["SOP-1", "1", "R", "P-S1"]],
        "raci_no_a": [r for r in rows[1:] if not (r[1] == "1" and r[2] == "A")],
        "raci_r_is_a": [*rows[1:], ["SOP-1", "1", "A", "P-S1.D1.C1"]],
    }
    for code, body in cases.items():
        _, issues = run(with_sheet("مصفوفة RACI", *body))
        assert [(i.sheet, i.code) for i in issues] == [("مصفوفة RACI", code)], code
        assert "الخطوة 1 من الإجراء «SOP-1»" in issues[0].message


def test_a_new_step_without_any_raci_is_incomplete():
    sheets = {"خطوات الإجراءات": [o.STEPS_HEADER, ["SOP-1", "3", "أرشفة", "M1", "مجدولة"]]}
    _, issues = run(sheets, BASE)
    assert codes(issues) == [("خطوات الإجراءات", 2, "raci_no_a"),
                             ("خطوات الإجراءات", 2, "raci_no_r")]  # fmt: skip


def test_raci_rows_replace_the_step_matrix_only():
    sheets = {"مصفوفة RACI": [o.RACI_HEADER, ["SOP-1", "2", "R", "P-S1.D2"],
                              ["SOP-1", "2", "A", "P-S1"]]}  # fmt: skip
    graph, issues = run(sheets, BASE)
    assert issues == []
    assert {(a.role, a.position_code) for a in graph.raci if a.step_no == 2} == {
        ("R", "P-S1.D2"), ("A", "P-S1")}  # fmt: skip
    assert {a for a in graph.raci if a.step_no == 1} == {a for a in BASE.raci if a.step_no == 1}


def test_incomplete_reports_every_rule():
    step = Step("S", 1, "خطوة", "M", "scheduled")
    assert [c for c, _ in incomplete(step, [])] == ["raci_no_r", "raci_no_a"]
    same = [Assignment("S", 1, "R", "P"), Assignment("S", 1, "A", "P")]
    assert [c for c, _ in incomplete(step, same)] == ["raci_r_is_a"]


def _moved(sheet, index, column, value):
    sheets = {sheet: [list(r) for r in o.full_rows()[sheet]]}
    sheets[sheet][index][column] = value
    return sheets


def _marks(sheets, removed=frozenset()):
    parsed, _ = parse(tables(sheets))
    new, issues = run(sheets, BASE)
    assert issues == []
    new = drop_steps(new, removed)
    marked = review_marks(BASE, new, {a.step for _, a in parsed.raci}, removed)
    return {(a.step_no, a.role, a.position_code): r for a, r in marked.items()}


def test_review_marks_follow_structural_changes_only():
    """Q-249: الأصل والمستوى، ووحدة الوظيفة وخط رفعها، والاختصاص المرتبط، ووحدة الاختصاص أو
    الإجراء، وحذف الخطوة، وتعطيل الوحدة؛ إعادة التسمية وتعديل النص لا توسم."""
    assert _marks(o.full_rows()) == {}  # الملف نفسه: لا تغيّر ولا علامة
    for renamed in (_moved("الوحدات", 2, 1, "الإدارة الأولى"), _moved("الوحدات", 2, 2, "Dept"),
                    _moved("الوظائف", 3, 1, "مسمى جديد"),
                    _moved("خطوات الإجراءات", 2, 2, "عنوان جديد"),
                    _moved("الإجراءات", 1, 1, "عنوان جديد"),
                    _moved("الاختصاصات", 1, 2, "نص معدل")):  # fmt: skip
        assert _marks(renamed) == {}
    position = _marks(_moved("الوظائف", 3, 3, "P-S1.D2"))  # P-S1.D1.C1 يرفع إلى غير مديره
    assert position == {(1, "R", "P-S1.D1.C1"): "position_changed",
                        (2, "R", "P-S1.D1.C1"): "position_changed"}  # fmt: skip
    moved = _marks(_moved("الوظائف", 3, 2, "S1.D1"))  # وحدة الوظيفة
    assert set(moved.values()) == {"position_changed"}
    level = _marks(_moved("الوحدات", 3, 3, "إدارة"))  # S1.D1.C1 قسم ← إدارة (Q-236)
    assert set(level.values()) == {"unit_changed"} and len(level) == 6
    assert set(_marks(_moved("الإجراءات", 1, 2, "S1.D1")).values()) == {"sop_changed"}
    assert set(_marks(_moved("الاختصاصات", 1, 1, "S1")).values()) == {"mandate_changed"}
    linked = _moved("الاختصاصات", 1, 0, "M3")  # اختصاص جديد للإدارة نفسها، والخطوة 2 تنتقل إليه
    linked["الاختصاصات"].insert(1, ["M1", "S1.D1", "إعداد خطة الإدارة ومتابعتها"])
    linked["خطوات الإجراءات"] = [o.STEPS_HEADER, ["SOP-1", "2", "اعتماد الرد", "M3",
                                                  "تتطلب اعتماداً"]]  # fmt: skip
    step = _marks(linked)
    assert set(step) == {(2, "R", "P-S1.D1.C1"), (2, "A", "P-S1.D1"), (2, "C", "P-S1.D2")}
    assert set(step.values()) == {"step_changed"}


def test_task_class_change_marks_the_step_rows():
    """Q-255 (T-101-cont2): تغيير ``task_class`` بنيوي (يغيّر من يعتمد قبل البدء) فيوسم الخطوة."""
    rows = o.full_rows()["خطوات الإجراءات"]
    assert rows[2][4] != "مجدولة"
    marked = _marks(_moved("خطوات الإجراءات", 2, 4, "مجدولة"))
    assert marked == {(2, "R", "P-S1.D1.C1"): "step_changed", (2, "A", "P-S1.D1"): "step_changed",
                      (2, "C", "P-S1.D2"): "step_changed"}  # fmt: skip
    assert _marks(_moved("خطوات الإجراءات", 2, 4, rows[2][4])) == {}


def test_removed_step_marks_the_rest_of_its_sop():
    removed = _marks({"الإجراءات": o.full_rows()["الإجراءات"]}, frozenset({("SOP-1", 2)}))
    assert removed == {(1, "R", "P-S1.D1.C1"): "step_removed", (1, "A", "P-S1.D1"): "step_removed",
                       (1, "I", "P-S1"): "step_removed"}  # fmt: skip
    graph = drop_steps(BASE, frozenset({("SOP-1", 2)}))
    assert set(graph.steps) == {("SOP-1", 1)} and {a.step_no for a in graph.raci} == {1}
    assert drop_steps(BASE, frozenset()) is BASE


def test_dissolving_a_unit_marks_its_rows_as_unit_inactive():
    rows = [[*r, "الحالة" if i == 0 else ""] for i, r in enumerate(o.full_rows()["الوحدات"])]
    rows[4][-1] = rows[5][-1] = "غير نشطة"  # S1.D2 وقسمها
    assert _marks({"الوحدات": rows}) == {(2, "C", "P-S1.D2"): "unit_inactive"}
    rows[4][-1] = rows[5][-1] = "نشطة"
    assert _marks({"الوحدات": rows}) == {}


def test_resupplied_steps_are_not_marked():
    sheets = _moved("الوظائف", 3, 3, "P-S1.D2")
    sheets["مصفوفة RACI"] = [o.RACI_HEADER, *o.duty_rows()["مصفوفة RACI"][1:4]]  # الخطوة 1
    parsed, _ = parse(tables(sheets))
    new, issues = run(sheets, BASE)
    assert issues == []
    marked = review_marks(BASE, new, {a.step for _, a in parsed.raci})
    assert {(a.step_no, a.role) for a in marked} == {(2, "R")}

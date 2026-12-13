"""T-101-cont صافياً (C2؛ DS-02.R001، DS-02.R008): وسوم القيم العربية من مسرد الحزمة وبوابة النص
(Q-238)، وحالة الوحدة غير النشطة في الملف (Q-237)، والإخفاء (Q-235)، وأخطاء طلب الكتابة (Q-248)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.drafting.api import check_text
from app.integration.api import Table
from app.organization import labels
from app.organization.duties import merge_duties
from app.organization.graph import Graph, Issue, Unit, merge, parse
from app.organization.service import MASK, OrgWriteInvalid, _raci_table, _table, mask_personal
from app.shared.contracts import ContractError, validate
from tests import org_samples as o
from tests.proposed_contracts import SOP_FIXTURES, proposed  # noqa: F401
from tests.unit.test_numeric_auditor import AE, TENANT

PACK = Path(__file__).resolve().parents[2] / "config" / "text_gate" / "style-pack-v3.json"


def tables(sheets):
    return [Table(name, tuple(tuple(r) for r in rows)) for name, rows in sheets.items()]


def run(sheets, existing=None):
    existing = existing or Graph()
    parsed, issues = parse(tables(sheets))
    assert issues == [], issues
    structure, issues = merge(existing, parsed)
    if issues:
        return structure, issues
    return merge_duties(existing, structure, parsed)


BASE, _ = run(o.full_rows())


# --- Q-238 ---


def test_labels_follow_the_style_pack_glossary_where_a_term_exists():
    glossary = {t["term_en"]: t for t in json.loads(PACK.read_text(encoding="utf-8"))["glossary"]}
    assert labels.GLOSSARY, "قيمة واحدة على الأقل لها مصطلح في المسرد"
    for value, term_en in labels.GLOSSARY.items():
        term = glossary[term_en]
        label = labels.LEADERSHIP_AR.get(value) or labels.KIND_AR[value]
        assert label == term["preferred_ae"], (value, term_en)
        assert term["preferred_sa"] in (None, label)
        avoided = set(term["avoid"])
        assert not avoided & set(labels.accepted("leadership_level")), "مقابل يُتجنب لا يُقبل"


@pytest.mark.parametrize("field", sorted(labels.LABELS))
def test_every_label_passes_the_text_gate_for_the_ae_market(field):
    for label in labels.LABELS[field].values():
        report = check_text(TENANT, label, AE)
        assert not report.blocked and report.findings == (), (label, report.findings)
    assert check_text(TENANT, labels.hint(field), AE).findings == ()


def test_new_and_old_labels_are_accepted_in_the_file():
    rows = [list(r) for r in o.org_rows(1, 1, 0)["الأشخاص"]]
    rows[1][3] = "الإدارة العليا"
    old = [list(r) for r in rows]
    old[1][3] = "قيادة عليا"  # الوسم قبل Q-238 يبقى مقبولاً
    for people in (rows, old):
        parsed, issues = parse(tables({"الأشخاص": people}))
        assert issues == [] and parsed.people[0][1].leadership_level == "top_leadership"
    rows[1][3] = "قائد"
    _, issues = parse(tables({"الأشخاص": rows}))
    assert issues[0].message.endswith("استخدم الإدارة العليا أو مدير إدارة أو موظف تنفيذي")


# --- Q-237 ---


def _units(statuses):
    rows = [[*r, "الحالة" if i == 0 else statuses.get(r[0], "")]
            for i, r in enumerate(o.full_rows()["الوحدات"])]  # fmt: skip
    return {"الوحدات": rows}


def test_status_is_read_kept_when_absent_and_reactivated_explicitly():
    graph, issues = run(_units({"S1.D2": "غير نشطة", "S1.D2.C1": "منحلة"}), BASE)
    assert issues == []
    assert {c: u.status for c, u in graph.units.items() if u.status == "inactive"} == {
        "S1.D2": "inactive", "S1.D2.C1": "inactive"}  # fmt: skip
    renamed, issues = run({"الوحدات": [o.UNITS_HEADER, ["S1.D2", "اسم", "", "إدارة", "S1"]]},
                          graph)  # fmt: skip
    assert issues == [] and renamed.units["S1.D2"].status == "inactive"  # لم تُذكر: تبقى
    back, issues = run(_units({"S1.D2": "active", "S1.D2.C1": "نشطة"}), graph)
    assert issues == [] and back.units["S1.D2"].status == "active"


def test_inactive_rules_name_the_line():
    def codes(sheets, existing=BASE):
        return [(i.sheet, i.line, i.code) for i in run(sheets, existing)[1]]

    assert codes(_units({"S1.D2": "غير نشطة"})) == [("الوحدات", 6, "inactive_parent")]
    row = ["S1.D2", "إ", "", "إدارة", "S1", "غير نشطة"]
    alone = {"الوحدات": [[*o.UNITS_HEADER, "الحالة"], row]}
    assert codes(alone) == [("الوحدات", 2, "active_child")]  # قسمها المحفوظ ما زال نشطاً
    assert codes(_units({"S1.D2.C1": "غير نشطة"})) == []
    inactive, _ = run(_units({"S1.D2": "غير نشطة", "S1.D2.C1": "غير نشطة"}), BASE)
    child = {"الوحدات": [[*o.UNITS_HEADER, "الحالة"], ["S1.D2.C9", "قسم", "", "قسم", "S1.D2", ""]]}
    assert codes(child, inactive) == [("الوحدات", 2, "inactive_parent")]
    positions = {"الوظائف": [o.POSITIONS_HEADER, ["P-X", "وظيفة", "S1.D2", ""]]}
    assert codes(positions, inactive) == [("الوظائف", 2, "inactive_unit")]
    duties = {"الاختصاصات": [o.MANDATES_HEADER, ["M9", "S1.D2", "نص"]],
              "الإجراءات": [o.SOPS_HEADER, ["SOP-9", "عنوان", "S1.D2.C1", ""]]}  # fmt: skip
    assert codes(duties, inactive) == [("الاختصاصات", 2, "inactive_unit"),
                                       ("الإجراءات", 2, "inactive_unit")]  # fmt: skip
    _, issues = parse(tables(_units({"S1": "مؤقتة"})))
    assert [i.code for i in issues] == ["invalid_status"]


def test_units_built_in_code_default_to_active():
    assert Unit("S", "ق", "sector").status == "active"


# --- Q-235 ---


def test_mask_follows_the_person_profile_contract():
    doc = {"id": "x", "code": "E-1", "name_ar": "اسم", "name_en": None, "leadership_level": "x"}
    masked = mask_personal(doc)
    assert masked == {**doc, "name_ar": MASK} and doc["name_ar"] == "اسم"


# --- Q-248 ---


def test_write_requests_become_the_same_tables_as_the_file():
    sop = _table("sops", [{"code": "S", "title_ar": "ع", "unit_code": "U",
                           "owner_position_code": None}])  # fmt: skip
    assert sop.rows == (("code", "title_ar", "unit_code", "owner_position_code"),
                        ("S", "ع", "U", ""))  # fmt: skip
    steps = [{"step_no": 2, "raci": [{"role": "R", "position_code": "P"}]}, {"step_no": 3}]
    [raci] = _raci_table("S", steps)
    assert raci.rows[1:] == (("S", "2", "R", "P"),)
    assert _raci_table("S", [{"step_no": 1, "raci": None}]) == []


def test_write_errors_name_the_item_not_the_line():
    error = OrgWriteInvalid([Issue("الاختصاصات", 2, "unknown_unit", "الوحدة «X» غير موجودة")], 10)
    assert error.errors == [{"entity": "الاختصاصات", "item": 1, "code": "unknown_unit",
                             "message": "الاختصاصات، العنصر 1: الوحدة «X» غير موجودة"}]  # fmt: skip
    assert error.total == 1 and "لم يُكتب منه شيء" in error.message


# --- organization-sop 1.0.0 المقترح (Q-253) ---


def test_proposed_sop_fixtures(proposed):  # noqa: F811
    for path in sorted((SOP_FIXTURES / "valid").glob("*.json")):
        validate("organization-sop", json.loads(path.read_text(encoding="utf-8")))
    invalid = sorted((SOP_FIXTURES / "invalid").glob("*.json"))
    assert len(invalid) == 5
    for path in invalid:
        with pytest.raises(ContractError):
            validate("organization-sop", json.loads(path.read_text(encoding="utf-8")))

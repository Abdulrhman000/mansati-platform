"""T-104 صافٍ: قراءة ملف الإطار وفحصه، والمسطرة، والفروق، والبصمة (C3؛ DS-03.R027، DS-06.R002،
DS-06.R003، DS-06.R004)."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from app.framework import xlsx
from app.framework.model import (
    Draft,
    Node,
    check,
    check_structure,
    check_weights,
    dec,
    diff,
    review_pending,
)
from app.framework.rubric import Attribute, Band, Cap, Rubric, Star, apply_caps, band_for
from app.integration.api import Table
from tests import framework_samples as f

D = Decimal


def tables(sheets):
    return [Table(name, tuple(tuple(r) for r in rows)) for name, rows in sheets.items()]


def parse(sheets, depth=8):
    return xlsx.parse(tables(sheets), depth)


def messages(parsed):
    return [i.as_dict()["message"] for i in parsed.issues]


def test_abu_dhabi_shape_is_data():
    parsed = parse(f.abu_dhabi_rows())
    assert parsed.issues == [] and parsed.ignored_sheets == ("تعليمات",)
    assert (parsed.code, parsed.framework_type) == ("ADGPEM-SYN", "award")
    nodes = {n.code: n for n in parsed.draft.nodes}
    assert len(nodes) == 3 + 11 * 3 + 4
    assert sum(n.kind == "criterion" for n in nodes.values()) == 11
    assert nodes["2.1"].kind == "accelerator" and nodes["3.1"].kind == "outcome"
    assert nodes["3.1"].results_periods == ("2023", "2024", "2025")
    assert (
        nodes["3.1"].evidence[0].type == "kpi_series" and nodes["3.1"].evidence[0].requires_baseline
    )
    rubric = parsed.draft.rubric
    assert [a.code for a in rubric.attributes] == list("ABCDEFGHI")
    assert band_for(rubric, D(0)).code == "none" and band_for(rubric, D("24.5")).code == "some"
    assert band_for(rubric, D(85)).code == "all"
    capped = apply_caps(rubric, {c: D(90) for c in "ABCDEFGHI"} | {"A": D(30), "D": D(10)})
    assert (capped["B"], capped["C"], capped["E"], capped["I"], capped["A"]) == (30, 30, 10, 10, 30)
    assert nodes["1.1"].title_ar == "المحرك 1"  # كما أُدخل


def test_row_errors_carry_sheet_and_line():
    rows = f.abu_dhabi_rows()
    rows["البنود"][2][3] = "فصل"  # نوع غير معروف
    rows["البنود"][3][5] = "abc"
    rows["البنود"][4][0] = "1.1-x"
    rows["البنود"][5][1] = ""
    rows["متطلبات الأدلة"][1][4] = "ربما"
    got = messages(parse(rows))
    assert (
        "البنود، السطر 3: النوع «فصل»: قيمة غير معروفة؛ استخدم محور أو معيار أو معيار فرعي أو "
        "متطلب أو مسرّع أو نتيجة" in got
    )
    assert any(m.startswith("البنود، السطر 4: الوزن «abc»") for m in got)
    assert any(m.startswith("البنود، السطر 5: الرمز «1.1-x»") for m in got)
    assert "البنود، السطر 6: الحقل العنوان إلزامي" in got
    assert any(m.startswith("متطلبات الأدلة، السطر 2: خط أساس") for m in got)


def test_structure_weight_and_reference_errors():
    rows = f.abu_dhabi_rows()
    rows["البنود"][1][5] = "60"  # المستوى الأعلى 90
    rows["متطلبات الأدلة"].append(["9.9", "بلا بند", "100", "", ""])
    got = messages(parse(rows))
    assert got == ["متطلبات الأدلة، السطر 14: رمز البند 9.9 غير موجود في البنود"]
    del rows["متطلبات الأدلة"][-1]
    got = messages(parse(rows))
    assert got == ["البنود، السطر 2: مجموع أوزان المستوى الأعلى 90 لا 100"]
    rows["البنود"].append(["1.1", "مكرر", "", "معيار", "1V", "0", "", "", ""])
    rows["البنود"].append(["7.1", "يتيم", "", "معيار فرعي", "", "0", "", "", ""])
    rows["البنود"].append(["8", "أصل مفقود", "", "معيار", "Z", "0", "", "", ""])
    got = messages(parse(rows))
    assert "البنود، السطر 5: الرمز 1.1 مكرر" in got
    assert "البنود، السطر 43: المعيار الفرعي يتطلب رمز أصل" in got
    assert "البنود، السطر 44: رمز الأصل Z غير موجود" in got


def test_cycle_depth_and_missing_sheets():
    cyc = [Node("A", "أ", "criterion", "B", D(100)), Node("B", "ب", "criterion", "A", D(100)),
           Node("C", "ج", "criterion", "C", D(0))]  # fmt: skip
    codes = {i.code for i in check_structure(cyc, 8)}
    assert codes == {"cycle"}
    deep = [
        Node(str(i), "ع", "dimension", None if i == 0 else str(i - 1), D(100)) for i in range(4)
    ]
    assert [i.code for i in check_structure(deep, 3)] == ["too_deep"]
    assert check_structure(deep, 4) == []
    got = messages(parse({"أخرى": [["x"]]}))
    assert got == [
        "الإطار: الورقة «الإطار» إلزامية وبها سطر",
        "البنود: الورقة «البنود» إلزامية وبها سطر",
    ]
    rows = f.minimal_rows("M1")
    rows["الإطار"].append(["M2", "ثانٍ", "", "منهجية"])
    rows["البنود"][0] = ["الرمز", "العنوان", "الرمز"]
    got = messages(parse(rows))
    assert "البنود، السطر 1: العمود الرمز مكرر" in got
    assert "البنود، السطر 1: العمود الإلزامي النوع غير موجود" in got


def test_rubric_errors_and_star_rating():
    rows = f.minimal_rows("S1", "تصنيف نجوم")
    assert [i.code for i in parse(rows).issues] == ["star_scale_required"]
    rows["النجوم"] = f.STAR_ROWS
    assert parse(rows).issues == []
    rows["النجوم"] = [f.STARS_HEADER, ["", "3", "50", ""], ["", "2", "60", ""], ["", "9", "70", ""]]
    rows["نطاقات التغطية"] = [
        f.BANDS_HEADER,
        ["", "a", "أ", "10", "50"],
        ["", "b", "ب", "40", "90"],
        ["", "a", "ج", "95", "100"],
        ["1.1", "x", "س", "60", "20"],
    ]
    rows["الخصائص"] = [f.ATTRIBUTES_HEADER, ["", "A", "أ"], ["", "B", "ب"], ["7", "Q", "ق"]]
    rows["السقوف"] = [f.CAPS_HEADER, ["", "A", "Z"], ["", "B", "B"]]
    rows["المستويات"] = [f.LEVELS_HEADER, ["", "L1", "أول", "10", ""], ["", "L1", "ثانٍ", "20", ""]]
    got = messages(parse(rows))
    assert "الخصائص، السطر 4: رمز البند 7 غير موجود في البنود" in got
    del rows["الخصائص"][-1]
    got = set(messages(parse(rows)))
    assert {
        "النجوم، السطر 3: مستويات النجوم تصاعدية في العدد وأدنى الدرجة معاً",
        "النجوم، السطر 4: عدد النجوم من 0 إلى 7",
        "نطاقات التغطية، السطر 3: النطاق b يتداخل مع ما قبله أو لا يليه تصاعدياً",
        "نطاقات التغطية، السطر 4: الرمز a مكرر في نطاقات التغطية",
        "نطاقات التغطية، السطر 2: نطاقات التغطية تبدأ من 0 وتنتهي عند 100",
        "نطاقات التغطية، السطر 5: النطاق x: «من» و «إلى» بين 0 و 100 و «من» ≤ «إلى»",
        "السقوف، السطر 2: السقف A ← Z يشير إلى خاصية غير معرّفة",
        "السقوف، السطر 3: الخاصية B لا تحدّ نفسها",
        "المستويات، السطر 3: الرمز L1 مكرر في المستويات",
    } <= got


def test_cap_cycle_and_api_locations():
    rubric = Rubric((Attribute("A", "أ"), Attribute("B", "ب")), caps=(Cap("A", "B"), Cap("B", "A")))
    draft = Draft(
        "إطار", (Node("1", "م", "criterion", None, D(100), rubric=rubric),), rubric=rubric
    )
    got = [i.as_dict()["message"] for i in check("award", draft, 8)]
    assert got == ["السقوف: السقوف تكوّن دورة", "السقوف للبند 1: السقوف تكوّن دورة"]
    star = Rubric(stars=(Star(1, D(10)), Star(2, D(200))))
    assert [i.code for i in check("star_rating", Draft("س", rubric=star), 8)] == ["score_range"]
    assert [i.code for i in check("star_rating", Draft("س"), 8)] == ["star_scale_required"]
    assert star.star_scale() == {"max_stars": 2, "levels": [
        {"stars": 1, "min_score": "10", "label_ar": None},
        {"stars": 2, "min_score": "200", "label_ar": None}]}  # fmt: skip
    assert Rubric().star_scale() is None and Rubric().empty and band_for(Rubric(), D(5)) is None
    assert Rubric.from_dict(rubric.as_dict()) == rubric
    bands = Rubric(bands=(Band("a", "أ", D(0), D(100)),))
    assert Rubric.from_dict(bands.as_dict()) == bands


def test_weights_and_evidence_weights():
    nodes = [Node("1", "أ", "dimension", None, D("33.3333")), Node("2", "ب", "dimension", None,
             D("33.3333")), Node("3", "ج", "dimension", None, D("33.3334"))]  # fmt: skip
    assert check_weights(nodes) == []
    from app.framework.model import EvidenceRequirement

    nodes[0] = replace(nodes[0], evidence=(EvidenceRequirement("و", D(40)),))
    assert [i.as_dict()["message"] for i in check_weights(nodes)] == [
        "متطلبات الأدلة: مجموع أوزان متطلبات أدلة البند 1 40 لا 100"]  # fmt: skip
    assert dec(D("20.0000")) == "20" and dec(D("16.5000")) == "16.5" and dec(D(100)) == "100"


def test_diff_and_digest():
    old = parse(f.abu_dhabi_rows()).draft
    rows = f.abu_dhabi_rows(name="اسم جديد")
    by = {r[0]: r for r in rows["البنود"][1:]}
    by["1"][5], by["2"][5], by["3"][5] = "60", "20", "20"  # 1: 70←60، 2: 10←20
    by["1.11.1"][5] = "100"  # يحمل الوزن كله بعد حذف أخيه
    by["1.1"][1] = "المحرك الأول معدّل"
    rows["البنود"] = [r for r in rows["البنود"] if r[0] != "1.11.2"]
    rows["البنود"].append(["3.2", "نتيجة ثانية", "", "نتيجة", "3", "0", "", "", ""])
    new = parse(rows).draft
    assert parse(rows).issues == []
    d = diff(old, new)
    assert [n["code"] for n in d["added"]] == ["3.2"] and [n["code"] for n in d["removed"]] == [
        "1.11.2"
    ]
    assert {"code": "1", "from": "70", "to": "60"} in d["weight_changes"]
    assert {"code": "2", "from": "10", "to": "20"} in d["weight_changes"]
    assert {"code": "1.11.1", "from": "50", "to": "100"} in d["weight_changes"]
    titled = next(c for c in d["changed"] if c["code"] == "1.1")
    assert titled["fields"] == ["title_ar"] and titled["to"]["title_ar"] == "المحرك الأول معدّل"
    assert d["renamed"] == {"name_ar": {"from": "منظومة اصطناعية للأداء والتميز", "to": "اسم جديد"}}
    assert d["rubric_changed"] is False
    assert diff(old, old) == {"added": [], "removed": [], "changed": [], "weight_changes": [],
                              "rubric_changed": False, "renamed": {}}  # fmt: skip
    assert old.digest("award") == parse(f.abu_dhabi_rows()).draft.digest("award")
    assert old.digest("award") != new.digest("award") != old.digest("custom")


def test_review_pending_lists_unreviewed_model_nodes():
    nodes = [
        Node("1", "أ", "criterion", None, D(100), llm_assisted=True, review_status="pending"),
        Node("2", "ب", "criterion", None, D(0), llm_assisted=True, review_status="accepted"),
    ]
    assert [i.code for i in review_pending(nodes)] == ["review_pending"]


@pytest.mark.parametrize(
    "framework_type",
    ["جائزة", "جائزة داخلية", "تصفير البيروقراطية", "معيار أيزو", "منهجية", "مخصص", "custom"],
)
def test_every_framework_type_is_data(framework_type):
    rows = f.minimal_rows("T", framework_type)
    if framework_type == "معيار أيزو":  # بنوده تُطبَّق ولا تُوزن (T-105-cont2)
        assert {i.code for i in parse(rows).issues} == {"iso_weight"}
        for row in rows["البنود"][1:]:
            row[5] = ""
    assert parse(rows).issues == []


# --- نية المعيار والإلزام (T-108؛ CR-004 البند 2، framework-criterion 1.4.0) ---


def obligation_rows(value="إرشادي", intent="أن يرى المقيّم أثراً مقيساً"):
    rows = f.minimal_rows("OB")
    rows["البنود"] = [[*r, "", ""] for r in rows["البنود"]]
    rows["البنود"][0][-2:] = ["نية المعيار", "الإلزام"]
    rows["البنود"][2][-2:] = [intent, value]
    return rows


def test_intent_and_obligation_are_read_and_absent_means_unspecified():
    parsed = parse(obligation_rows())
    nodes = {n.code: n for n in parsed.draft.nodes}
    assert parsed.issues == []
    assert nodes["1.1"].obligation == "advisory" and nodes["1.1"].intent_ar.startswith("أن يرى")
    assert nodes["1.2"].obligation is None and nodes["1.2"].intent_ar is None
    assert "إلزامي أو إرشادي" in messages(parse(obligation_rows("ربما")))[0]
    assert "2000" in messages(parse(obligation_rows(intent="س" * 2001)))[0]


def test_unspecified_fields_stay_out_of_the_content_so_old_digests_hold():
    nodes = {n.code: n for n in parse(obligation_rows()).draft.nodes}
    assert not {"intent_ar", "obligation"} & set(nodes["1.2"].content())
    assert nodes["1.1"].content()["obligation"] == "advisory"
    plain = parse(f.minimal_rows("OB")).draft
    assert parse(obligation_rows("", "")).draft.digest("methodology") == plain.digest("methodology")
    assert parse(obligation_rows()).draft.digest("methodology") != plain.digest("methodology")

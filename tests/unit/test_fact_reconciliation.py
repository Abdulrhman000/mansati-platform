"""T-116: تطبيع الحقائق ومقارنتها (C35، DS-02.R003) على مجموعة تعارضات ولا تعارضات مزروعة."""

from __future__ import annotations

import random

import pytest

from app.organization.facts import (
    Claim,
    FactInvalid,
    Source,
    date_value,
    number,
    period_key,
    reconcile,
    text_value,
)
from app.organization.reconciliation import ReconciliationSettings


def claim(value, *, item="e1", fact="نسبة الإنجاز", subject=None, period="2025", raw="", **source):
    fields = {"status": "approved", "counted": True, "evidence_date": None, **source}
    return Claim(fact, subject, period, value, raw, Source(item, "claim", criterion_key="F:1",
                 unit_id=None, **fields))  # fmt: skip


def pair(a, b, **second):
    return reconcile([claim(a, item="e1"), claim(b, item="e2", **second)])


SAME_NUMBERS = [
    (("1250", "count"), ("١٢٥٠", "count")),
    (("1250", "count"), ("۱۲۵۰", "count")),
    (("1250", "count"), ("1,250", "count")),
    (("1250", "count"), ("١٬٢٥٠", "count")),
    (("1250000", "currency"), ("1 250\u00a0000.00", "currency")),
    (("1250", "count"), ("\u200f1250\u200e", "count")),
    (("85", "percent"), ("٨٥٫٠٪", None)),
    (("85", "percent"), ("٪ 85", "percent")),
    (("85", "percent"), ("0.85", "ratio")),
    (("85%", "ratio"), ("0.850", "ratio")),
    (("-0.0", "score"), ("0", "score")),
    (("-5", "count"), ("\u22125", "count")),
]
DIFFERENT_NUMBERS = [
    (("85", "percent"), ("40", "percent")),
    (("٨٥", "percent"), ("٨٤", "percent")),
    (("85", "percent"), ("85.4", "percent")),  # لا هامش تقريب
    (("85", "percent"), ("0.085", "ratio")),
    (("5", "count"), ("-5", "count")),
    (("1" + "0" * 40, "currency"), ("1" + "0" * 39 + "1", "currency")),  # بعد 28 خانة
    (("0.1", "ratio"), ("0.1" + "0" * 40 + "1", "ratio")),
]


@pytest.mark.parametrize(("a", "b"), SAME_NUMBERS)
def test_number_formatting_is_not_a_conflict(a, b):
    out = pair(number(*a), number(*b))
    assert out["conflicts"] == [] and out["agreeing"] == 1


@pytest.mark.parametrize(("a", "b"), DIFFERENT_NUMBERS)
def test_planted_number_conflicts_are_detected(a, b):
    (found,) = pair(number(*a), number(*b))["conflicts"]
    assert found["reason"] == "values_differ" and len(found["values"]) == 2
    assert found["decision_required"] is True


def test_incomparable_units_are_surfaced_not_converted():
    (found,) = pair(number("2", "days"), number("48", "hours"))["conflicts"]
    assert found["reason"] == "not_comparable"
    assert {(v["value"], v["unit"]) for v in found["values"]} == {("2", "days"), ("48", "hours")}


@pytest.mark.parametrize("raw", ["1,5", "1,25,000", "1,250 000", "12 موظفاً", "", "1.2.3", "10²",
                                 "1e5", "NaN", "٫5"])  # fmt: skip
def test_ambiguous_numbers_are_refused(raw):
    with pytest.raises(FactInvalid) as err:
        number(raw, "count")
    assert err.value.code == "invalid_value"


def test_units_are_never_guessed():
    for raw, unit, code in [("85%", "count", "unit_mismatch"), ("85", None, "invalid_unit")]:
        with pytest.raises(FactInvalid) as err:
            number(raw, unit)
        assert err.value.code == code


DATES = ["2025-03-01", "٢٠٢٥/٠٣/٠١", "1/3/2025", "01.03.2025", "١ مارس ٢٠٢٥", "1 مارس 2025م",
         "1 March 2025"]  # fmt: skip


def test_dates_in_any_format_agree_and_a_different_day_conflicts():
    same = [claim(date_value(d), item=f"e{i}", period=None) for i, d in enumerate(DATES)]
    assert reconcile(same)["conflicts"] == []
    (found,) = reconcile([*same, claim(date_value("2 أبريل 2025"), item="x", period=None)])[
        "conflicts"
    ]
    assert [v["value"] for v in found["values"]] == ["2025-03-01", "2025-04-02"]
    assert [len(v["sources"]) for v in found["values"]] == [len(DATES), 1]


@pytest.mark.parametrize(
    "raw", ["1446-09-01", "2025-02-30", "مارس 2025", "1/3-2025", "1 رمضان 2025"]
)
def test_unreadable_or_hijri_dates_are_refused(raw):
    with pytest.raises(FactInvalid) as err:
        date_value(raw)
    assert err.value.code == "invalid_date"


def test_unit_names_formatting_spelling_and_real_difference():
    name = text_value("إدارة  الموارد البشرية")
    assert pair(name, text_value("إِدارة المـــوارد البشرية"))["conflicts"] == []
    (spelling,) = pair(name, text_value("ادارة الموارد البشريه"))["conflicts"]
    assert spelling["reason"] == "spelling_differs"
    (real,) = pair(name, text_value("إدارة رأس المال البشري"))["conflicts"]
    assert real["reason"] == "values_differ"
    with pytest.raises(FactInvalid):
        text_value("ـــ")


@pytest.mark.parametrize(
    ("raw", "key"),
    [("2025", "2025"), ("٢٠٢٥", "2025"), ("2025-Q1", "2025-Q1"), ("q1 2025", "2025-Q1"),
     ("٢٠٢٥/Q1", "2025-Q1"), ("الربع الأول من عام 2025", "2025-Q1"),
     ("النصف الثاني 2025", "2025-H2"),
     ("2025-3", "2025-03"), ("03/2025", "2025-03")],
)  # fmt: skip
def test_period_formats(raw, key):
    assert period_key(raw) == key


@pytest.mark.parametrize(
    "raw",
    ["1446", "2025-Q5", "2025-13", "2025-00", "النصف الثالث 2025", "الربع الأخير 2025", "أمس"],
)
def test_unreadable_periods_are_refused(raw):
    with pytest.raises(FactInvalid) as err:
        period_key(raw)
    assert err.value.code == "invalid_period"


def test_other_period_subject_or_fact_is_another_fact():
    out = reconcile(
        [
            claim(number("85", "percent")),
            claim(number("40", "percent"), item="e2", period="2024"),
            claim(number("41", "percent"), item="e3", period="2025-Q1"),
            claim(number("42", "percent"), item="e4", subject="مشروع ب"),
            claim(number("43", "percent"), item="e5", fact="نسبة الصرف"),
        ]
    )
    assert out == {"facts": 5, "agreeing": 0, "single_source": 5, "conflicts": []}


def test_fact_names_match_across_spelling():
    out = pair(number("85", "percent"), number("40", "percent"), fact="نسبه  الانجاز")
    assert len(out["conflicts"]) == 1


def test_result_does_not_depend_on_input_order_or_repetition():
    claims = [
        claim(number(v, "count"), item=f"e{i}", fact=f, raw=v)
        for f in ("عدد الموظفين", "عدد الفروع", "عدد المراكز")
        for i, v in enumerate(["120", "١٢٠", "125"])
    ]
    expected = reconcile(claims)
    assert len(expected["conflicts"]) == 3
    rng = random.Random(116)  # noqa: S311
    for _ in range(10):
        rng.shuffle(claims)
        assert reconcile([*claims, claims[0]]) == expected
    raws = [s["raw"] for v in expected["conflicts"][0]["values"] for s in v["sources"]]
    assert sorted(raws) == sorted(["120", "١٢٠", "125"])


def test_latest_approved_is_information_and_never_hides_the_conflict():
    old = claim(number("40", "percent"), item="old", evidence_date="2025-01-01")
    new = claim(number("85", "percent"), item="new", evidence_date="2025-06-01")
    draft = claim(number("90", "percent"), item="draft", evidence_date="2025-09-01",
                  status="draft", counted=False)  # fmt: skip
    (found,) = reconcile([old, new, draft])["conflicts"]
    assert found["latest_approved"] == {"value": "85", "unit": "percent",
        "evidence_date": "2025-06-01", "evidence_item_ids": ["new"]}  # fmt: skip
    assert len(found["values"]) == 3 and found["decision_required"] is True
    tie = claim(number("50", "percent"), item="tie", evidence_date="2025-06-01")
    (tied,) = reconcile([old, new, tie])["conflicts"]
    assert tied["latest_approved"] is None
    (undated,) = pair(number("1", "count"), number("2", "count"))["conflicts"]
    assert undated["latest_approved"] is None


def test_nothing_to_compare_and_settings():
    assert reconcile([]) == {"facts": 0, "agreeing": 0, "single_source": 0, "conflicts": []}
    assert ReconciliationSettings.from_defaults().max_claims > 0
    with pytest.raises(ValueError):
        ReconciliationSettings(0, 1)

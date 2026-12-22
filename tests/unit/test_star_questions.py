"""أسئلة دليل النجوم وقنواتها كما في الدليل نفسه (T-105-cont3): يعاد الاستخراج من ملف PDF المودع."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from scripts import star_questions as source

DOC = json.loads(source.OUTPUT.read_text(encoding="utf-8"))
ROWS = {q["number"]: q for a in DOC["axes"] for s in a["sub_axes"] for q in s["questions"]}
ALL = list(source.CHANNELS)


def test_the_file_is_exactly_what_the_guide_shows(capsys):
    assert source.main([]) == 0
    assert "مطابق للدليل" in capsys.readouterr().out


def test_a_changed_file_is_reported(tmp_path, monkeypatch, capsys):
    path = tmp_path / "questions.json"
    monkeypatch.setattr(source, "OUTPUT", path)
    monkeypatch.setattr(source, "extract", lambda: DOC)
    assert source.main([]) == 1 and "لا يطابق" in capsys.readouterr().out
    assert source.main(["--write"]) == 0 and source.main([]) == 0
    assert path.read_bytes() == source.OUTPUT.read_bytes()


def test_counts_of_the_guide():
    """8 محاور و 35 محوراً فرعياً و 315 معياراً (ص 4)، وتوزيعها في خريطة المراجع."""
    assert list(ROWS) == list(range(1, 316))
    assert [sum(len(s["questions"]) for s in a["sub_axes"]) for a in DOC["axes"]] == [
        31, 25, 55, 75, 28, 34, 28, 39]  # fmt: skip
    assert sum(len(a["sub_axes"]) for a in DOC["axes"]) == 35
    assert Counter(c for q in ROWS.values() for c in q["channels"]) == {
        "customer_happiness_centre": 181, "call_centre": 176, "website": 195, "mobile_app": 197,
        "smart_centre": 240, "shared_centre": 191, "outsourced_centre": 195}  # fmt: skip


@pytest.mark.parametrize(
    ("number", "page", "channels"),
    [
        (6, 13, ALL),
        (7, 13, ["outsourced_centre"]),
        (96, 43, ["customer_happiness_centre", "call_centre", "outsourced_centre"]),
        (97, 43, ["shared_centre", "outsourced_centre"]),
        (98, 43, ["shared_centre"]),
        (150, 61, ["website", "mobile_app", "smart_centre"]),
        (152, 61, ["website", "mobile_app"]),
        (200, 80, ["mobile_app", "smart_centre"]),
        (238, 93, ALL),
        (314, 119, ALL),
        (315, 119, ["smart_centre"]),
    ],
)
def test_sample_read_by_eye_from_the_rendered_pages(number, page, channels):
    assert ROWS[number] == {"number": number, "page": page, "channels": channels}


def test_no_question_or_stage_text_is_copied():
    for axis in DOC["axes"]:
        assert set(axis) == {"code", "title_ar", "page", "sub_axes"}
        for sub in axis["sub_axes"]:
            assert set(sub) == {"code", "title_ar", "page", "questions"}
            assert len(sub["title_ar"]) < 60 and "؟" not in sub["title_ar"]
    assert all(set(q) == {"number", "page", "channels"} for q in ROWS.values())


def test_a_mark_that_is_not_certain_stops_the_reading():
    with pytest.raises(source.Unreadable, match="موضع"):
        source._slot(300.0)
    assert source._slot(88.2) == (False, "outsourced_centre")
    assert source._slot(903.2) == (True, "customer_happiness_centre")

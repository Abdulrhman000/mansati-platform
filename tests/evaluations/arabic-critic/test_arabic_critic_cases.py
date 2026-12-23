"""مجموعة تقييم الناقد التحريري العربي (T-112): سلامة الحالات، وصمت الملاحظات الحتمية عن السليم.

قياس الناقد نفسه بنموذج لغوي يجري مع بوابة G2، لا هنا."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.drafting.text_gate.editorial import check_editorial

SET = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
PLANTED = [c for c in SET["cases"] if c["planted"]]
SOUND = [c for c in SET["cases"] if not c["planted"]]
SCHEMA = Path("docs/architecture/03-data-contracts/editorial-critique.schema.json")


def test_the_set_is_whole_and_its_kinds_are_the_critics_kinds():
    assert len({c["id"] for c in SET["cases"]}) == len(SET["cases"])
    note = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]["notes"]["items"]
    assert {c["kind"] for c in PLANTED} <= set(note["properties"]["kind"]["enum"])
    limits = SET["thresholds"]
    assert 0 < limits["planted_found_min"] <= len(PLANTED)
    assert 0 <= limits["sound_flagged_max"] < len(SOUND)
    assert limits["changed_number_or_evidence_max"] == 0


@pytest.mark.parametrize("case", SOUND, ids=lambda c: c["id"])
def test_the_deterministic_notes_leave_sound_arabic_alone(case):
    assert check_editorial(case["text_ar"]) == []


@pytest.mark.parametrize("case", PLANTED, ids=lambda c: c["id"])
def test_the_example_fix_is_itself_clean(case):
    assert check_editorial(case["example_fix_ar"]) == []

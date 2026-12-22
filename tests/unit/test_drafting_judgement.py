"""T-111: بوابة جملة الحكم (CR-004 البند 3؛ DS-01.R004، DS-05.R008)."""

from __future__ import annotations

import uuid

import pytest

from app.drafting.text_gate.judgement import (
    ClaimBasis,
    References,
    check_judgement,
    load_terms,
    parse_terms,
    split_sentences,
)
from app.drafting.text_gate.numbers import find_numbers
from app.drafting.text_gate.ruleset import RulesetError

E1, D1 = uuid.UUID(int=0xE1), uuid.UUID(int=0xD1)
EXISTS, APPLIED, RESULTS, NONE = (uuid.UUID(int=i) for i in (0xC1, 0xC2, 0xC3, 0xC4))
REFS = References(
    {EXISTS: ClaimBasis("exists"), APPLIED: ClaimBasis("applied"),
     RESULTS: ClaimBasis("results", entity_covered=True), NONE: ClaimBasis(None)},
    frozenset({E1}), frozenset({D1}),
)  # fmt: skip


def codes(text, **kw):
    return [f.code for f in check_judgement(text, REFS, **kw).findings]


def cl(claim):
    return f"[[CL:{claim}]]"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("السياسة مطبقة.", ["TG-030"]),
        ("اجتمع الفريق في المقر.", ["TG-030"]),  # بلا أي إسناد: فشل مغلق
        (f"السياسة مطبقة [[EV:{E1}]].", ["TG-030"]),  # الدليل وحده لا يكفي حكماً
        (f"صدرت السياسة عن الإدارة [[EV:{E1}]].", ["TG-035"]),
        (f"السجل يذكر البند [[DR:{D1}]].", ["TG-035"]),
        ("# السياق", ["TG-035"]),
        ("# السياسة فعالة", ["TG-030"]),
        (f"السياسة مطبقة {cl(APPLIED)}.", []),
        (f"السياسة مطبقة. {cl(APPLIED)}", []),
        (f"السياسة مطبقة {cl(EXISTS)}.", ["TG-032"]),
        (f"السياسة مطبقة {cl(RESULTS)}{cl(EXISTS)}.", ["TG-032"]),  # أضعف ادعاء يحكم
        (f"السياسة أدت إلى خفض الزمن {cl(RESULTS)}.", ["TG-032"]),
        (f"السياسة مطبقة على مستوى الجهة {cl(APPLIED)}.", ["TG-033"]),
        (f"السياسة مطبقة في جميع الإدارات {cl(RESULTS)}.", []),
        (f"نص عام {cl(uuid.UUID(int=9))}.", ["TG-031"]),
        ("نص عام [[CL:C7]].", ["TG-031", "TG-030"]),
        (f"نص عام {cl(NONE)}.", ["TG-036"]),
        (f"نص عام [[EV:{D1}]].", ["TG-034", "TG-035"]),
        (f"نص عام {cl(EXISTS)}[[DR:{E1}]].", ["TG-034"]),
        ("نص عام [[XX:1]].", ["TG-034", "TG-030"]),
    ],
)  # fmt: skip
def test_verdict_per_sentence(text, expected):
    assert codes(text) == expected


def test_only_the_fact_note_is_a_warning():
    report = check_judgement(f"صدرت السياسة [[EV:{E1}]].", REFS)
    assert not report.blocked and report.sentences[0].kind == "fact"
    assert check_judgement("السياسة مطبقة.", REFS).blocked


def test_a_partial_match_needs_a_claim_but_only_warns_on_degree():
    [finding] = check_judgement(f"المطبقات متاحة {cl(EXISTS)}.", REFS).findings
    assert (finding.code, finding.severity) == ("TG-032", "warn")


def test_a_recommendation_needs_no_claim_but_its_markers_are_checked():
    assert codes("ينصح بأن تطبق السياسة.", require_claim=False) == []
    assert codes("ينصح [[CL:C7]].", require_claim=False) == ["TG-031"]


def test_a_term_broken_across_lines_is_still_a_judgement():
    assert codes(f"النتائج أدت\nإلى خفض [[EV:{E1}]].") == ["TG-030", "TG-030"]


def test_sentences_keep_decimals_lists_and_trailing_markers():
    text = f"القيمة 3.5 هنا. {cl(EXISTS)} ثم أخرى؟\n1. بند أول.\n\n— \n"
    parts = [text[a:b] for a, b in split_sentences(text)]
    assert parts == [f"القيمة 3.5 هنا. {cl(EXISTS)}", "ثم أخرى؟", "1. بند أول."]


def test_claim_marker_digits_are_not_numbers():
    assert find_numbers(f"نص {cl(EXISTS)}") == []


REACHED, IMPROVED = uuid.UUID(int=0xC5), uuid.UUID(int=0xC6)
TREND = References({REACHED: ClaimBasis("results"), APPLIED: ClaimBasis("applied"),
                    IMPROVED: ClaimBasis("effective", improved=True)})  # fmt: skip


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        *((f"{word} النتيجة {cl(REACHED)}.", [("TG-037", "block")])
          for word in ("تحسنت", "تحسّن", "وتحسنت", "يتحسن", "تتحسن", "شهدت تحسنًا", "التحسن في")),
        (f"تحسنها ظاهر {cl(REACHED)}.", [("TG-037", "warn")]),  # مطابقة جزئية
        (f"تحسنت النتيجة {cl(IMPROVED)}.", []),
        (f"تحسنت النتيجة {cl(IMPROVED)}{cl(REACHED)}.", [("TG-037", "block")]),  # الأضعف يحكم
        (f"تحسنت النتيجة {cl(APPLIED)}.", [("TG-032", "block")]),  # الدرجة أولاً، بلا تكرار
        (f"بلغت المستهدف {cl(REACHED)}.", []),
        (f"السياسة فعالة {cl(REACHED)}.", []),
    ],
)  # fmt: skip
def test_improvement_wording_needs_measured_improvement(text, expected):
    """Q-297: بلوغ المستهدف فاعلية، ولا يُكتب عنه «تحسن»."""
    found = check_judgement(text, TREND).findings
    assert [(f.code, f.severity) for f in found] == expected


@pytest.mark.parametrize(
    "document",
    [
        None,
        {"format_version": 2},
        {"format_version": 1, "version": 1, "terms": []},
        {"format_version": 1, "version": 1, "terms": [{"degree": "exists"}]},
        {"format_version": 1, "version": 1,
         "terms": [{"degree": "sure", "entity_wide": False, "patterns": ["س"]}]},
        {"format_version": 1, "version": 1,
         "terms": [{"degree": "exists", "entity_wide": False, "patterns": "س"}]},
        {"format_version": 1, "version": 1,
         "terms": [{"degree": "effective", "entity_wide": False, "patterns": ["س"],
                    "measured_improvement": "yes"}]},
    ],
)  # fmt: skip
def test_a_malformed_terms_file_is_refused(document):
    with pytest.raises(RulesetError):
        parse_terms(document)


def test_the_shipped_terms_cover_every_degree():
    assert {t.degree for t in load_terms().items} == {
        "exists", "applied", "effective", "results", "attributed_impact"
    }  # fmt: skip

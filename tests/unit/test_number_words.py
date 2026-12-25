"""T-214-cont (Q-352؛ DS-01.R004): العدد المكتوب بالحروف، وصور العرض العربية.

لا يثبت: رصد المثنى بلا عدد ولا العامية كلها ولا أعداد اللغات الأخرى (انظر ``number_words.py``)."""

from __future__ import annotations

import json
import time
import unicodedata
from uuid import UUID

import pytest

from app.drafting import api
from app.drafting.critique import _numbers
from app.drafting.text_gate.gate import default_gate
from app.drafting.text_gate.normalize import normalize
from app.drafting.text_gate.numbers import find_number_words, find_numbers
from app.drafting.text_gate.numeric_names import load_names
from app.drafting.text_gate.provenance import EvidenceFacts, NumericAuditor
from app.drafting.text_gate.ruleset import CONFIG_DIR

TENANT = UUID("11111111-1111-4111-8111-111111111111")
KPI = UUID("0f000000-0000-4000-8000-000000000001")
FILE = UUID("0f000000-0000-4000-8000-000000000002")


class Ledger:
    def facts(self, tenant_id, ids):
        rows = {KPI: EvidenceFacts(KPI, "approved", frozenset({"95", "3"})),
                FILE: EvidenceFacts(FILE, "approved")}  # fmt: skip
        return {i: rows[i] for i in ids if i in rows}


def audit(text):
    return NumericAuditor.from_defaults(Ledger()).audit(TENANT, text)


def shaped(text):
    """النص بصور العرض المنفصلة كما ينسخه ملف PDF."""
    table = {}
    for code in (*range(0xFB50, 0xFDD0), *range(0xFE80, 0xFEF5)):
        plain = unicodedata.normalize("NFKC", chr(code))
        if len(plain) == 1:
            table.setdefault(plain, chr(code))
    return "".join(table.get(c, c) for c in text)


PERCENTS = [
    ("تسعة وتسعون في المئة", "99"), ("خمسة وتسعون بالمائة", "95"),
    ("وخمسةٍ وتسعين في المائة", "95"), ("خمسه و تسعون بالمئه", "95"), ("تسعون بالميه", "90"),
    ("مئة بالمئة", "100"), ("مائتان في المئة", "200"), ("ألفان ومئتان بالمئة", "2200"),
    ("ثلاثمئة وخمسة وعشرون بالمئة", "325"), ("ثلاث مائة وخمسة في المئة", "305"),
    ("أحد عشر في المئة", "11"), ("إحدى عشرة بالمئة", "11"), ("اثنا عشر في المئة", "12"),
    ("واحد في المئة", "1"), ("واحد وعشرون في المئة", "21"), ("صفر في المئة", "0"),
    ("تسعون فاصلة خمسة في المئة", "90.5"), ("تسعون ونصف في المئة", "90.5"),
    ("نصف في المئة", "0.5"), ("خمس نقاط مئوية", "5"), ("تسعون ٪", "90"), ("تسعون%", "90"),
    ("تسعون (في المئة", "90"), ("تِسْعُون فـي المـئة", "90"), ("تسعون\nفي المئة", "90"),
    ("ninety-nine percent", "99"), ("Two hundred and five per cent", "205"),
    ("one percentage point", "1"), ("ninety point five percent", "90.5"),
    # تركيب لا يُقرأ عدداً واحداً: يُحجب بلا قيمة تطابق دليلاً
    ("خمسة أربعة في المئة", ""), ("ثلاثة أرباع في المئة", ""), ("تسعون فاصلة بالمئة", ""),
    ("آلاف في المئة", ""), ("مليون ونصف في المئة", ""),
]  # fmt: skip


@pytest.mark.parametrize(("text", "value"), PERCENTS)
def test_a_percentage_in_words_blocks_like_a_numeral(text, value):
    found = [t for t in find_numbers(f"ارتفع الرضا {text}.") if t.kind == "percent"]
    assert [t.value for t in found] == [value]
    assert f"ارتفع الرضا {text}."[found[0].start : found[0].end] == text
    [finding] = [f for f in audit(f"ارتفع الرضا {text}.").findings if f.severity == "block"]
    assert finding.code == "PC-001"


def test_a_percentage_in_words_is_proved_by_its_evidence_like_a_numeral():
    text = "بلغ الرضا خمسة وتسعين في المئة [[EV:%s]]."
    report = audit(text % KPI)
    assert report.findings == () and report.citations[0].verified
    assert [f.code for f in audit(text % FILE).findings] == ["PC-005"]
    wrong = audit(f"بلغ الرضا تسعين في المئة [[EV:{KPI}]].")
    assert wrong.blocked and [f.code for f in wrong.findings] == ["PC-006"]
    long = "مئتان وخمسة وتسعون ألفاً وثلاثمئة وسبعة وثمانون في المئة"
    [citation] = audit(f"{long} [[EV:{KPI}]].").citations
    assert len(citation.number_text) == 50  # حد العقد


@pytest.mark.parametrize(
    ("text", "words", "value"),
    [
        ("ثلاثة محاور", "ثلاثة", "3"),
        ("في خمسة عشر ألف طلب", "خمسة عشر ألف", "15000"),
        ("ولثلاث جهات", "ولثلاث", "3"),
        ("المحاور الثمانية", "الثمانية", "8"),
        ("ثلاثة ملايين ومئتا ألف وخمسون", "ثلاثة ملايين ومئتا ألف وخمسون", "3200050"),
        ("مئات المعاملات", "مئات", ""),
        ("مليون ونصف", "مليون ونصف", ""),
        ("ألفا موظف", "ألفا", ""),
        ("ثلاثة أرباع العاملين", "ثلاثة أرباع", ""),
        ("تسعن في المئة", "في المئة", ""),
        ("نقطتان مئويتان", "نقطتان مئويتان", ""),
        ("three pillars", "three", "3"),
    ],
)
def test_other_number_words_warn_the_reviewer_and_do_not_block(text, words, value):
    assert [(t.text, t.value) for t in find_number_words(text)] == [(words, value)]
    report = audit(text)
    assert not report.blocked
    [finding] = report.findings
    assert (finding.code, finding.severity, finding.needs_review) == ("PC-007", "warn", True)


def test_a_number_word_with_matching_evidence_needs_no_warning():
    assert audit(f"أُطلقت ثلاث خدمات [[EV:{KPI}]].").findings == ()
    for other in (f"أُطلقت أربع خدمات [[EV:{KPI}]].", f"أُطلقت ثلاث خدمات [[EV:{FILE}]].",
                  "أُطلقت ثلاث خدمات [[EV:x]]."):  # fmt: skip
        assert [f.code for f in audit(other).findings] == ["PC-007"]


@pytest.mark.parametrize(
    "text",
    [
        "أحد المحاور وواحد منها وإحدى الجهات", "أول بند وأولى الخطوات والثاني والثالثة",
        "المادة الثانية عشرة والقرن الحادي والعشرون", "يوم الاثنين القادم", "الربع الأول",
        "تقرير نصف سنوي وربع سنوي", "في الربع", "صفر بيروقراطية", "Zero Bureaucracy",
        "لست وحدك", "one of the teams", "95 في المئة", "95% من الطلبات", "النسبة المئوية",
        "السنة والستار والعشيرة والمئزر", "نقطة التحول",
    ],
)  # fmt: skip
def test_ordinary_words_do_not_reach_the_reviewer(text):
    assert find_number_words(text) == []
    assert not [t for t in find_numbers(text) if t.kind == "percent" and "%" not in t.text]


def test_the_two_day_name_joined_to_tens_is_a_number():
    assert [t.value for t in find_number_words("البنود الاثنين والعشرين")] == ["22"]


def test_the_warning_rate_on_the_style_pack_texts_stays_low():
    """حد تراجع على نصوص الحزمة: لا يُغرق المراجع. القياس الكامل في وصف الدمج."""

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict | list):
            for v in value.values() if isinstance(value, dict) else value:
                yield from strings(v)

    pack = json.loads((CONFIG_DIR / "style-pack-v3.json").read_text(encoding="utf-8"))
    texts = [s for s in strings(pack) if len(s.split()) >= 6]
    assert len(texts) > 300
    assert sum(bool(find_number_words(s)) for s in texts) / len(texts) < 0.03
    assert not [t for s in texts for t in find_numbers(s)
                if t.kind == "percent" and not any(c.isdigit() for c in t.text)]  # fmt: skip


def test_the_warning_reaches_the_reviewer_and_the_critic_may_not_change_it():
    class Markets:
        def market(self, tenant_id):
            return "ae"

    found = api.run_gates(TENANT, "أُطلقت ثلاث خدمات.", Ledger(), Markets()).gate_findings()
    [item] = [f for f in found if f["rule_id"] == "PC-007"]
    assert item["severity"] == "warn" and "بالحروف" in item["message_ar"]
    assert _numbers("ثلاث خدمات") != _numbers("أربع خدمات")
    assert _numbers("مئات") != _numbers("آلاف")


def test_a_long_text_is_scanned_in_linear_time():
    for text in (
        " " * 200_000,
        "ثلاثة وعشرون " * 15_000,
        "تسعون في المئة " * 5_000,
    ):
        started = time.perf_counter()
        find_number_words(text)
        assert time.perf_counter() - started < 20


# --- صور العرض العربية ---


def test_presentation_forms_do_not_hide_a_phrase_or_a_number():
    plain = "الحل مضمون مئة بالمئة"  # claims-check: allow
    text = shaped(plain)
    assert text != plain and normalize(text, loose=True).text == normalize(plain, loose=True).text
    [token] = [t for t in find_numbers(text) if t.kind == "percent"]
    assert text[token.start : token.end] == shaped("مئة بالمئة") and token.value == "100"
    gate = default_gate("ae")
    want = [(f.code, f.rule_id, f.start, f.end) for f in gate.check(plain).findings]
    assert want and [(f.code, f.rule_id, f.start, f.end) for f in gate.check(text).findings] == want


def test_ligatures_and_shaped_marks_keep_offsets_on_the_original():
    text = "قال ﻻ ﱠثم ﺗﻢﹶ"  # لام ألف بمحرف واحد، وحركات مرسومة وحدها
    view = normalize(text, loose=False)
    assert view.text == "قال لا ثم تم"
    assert text[slice(*view.span(4, 6))] == "ﻻ"
    assert text[slice(*view.span(10, 12))] == "ﺗﻢﹶ"
    date = f"في 30 {shaped('ديسمبر')} 2015"
    [token] = find_numbers(date)
    assert (token.kind, token.value) == ("date", "2015-12-30")
    assert date[token.start : token.end] == date[3:]
    name = shaped("رؤية") + " 2030"
    assert [name[a:b] for a, b in load_names().spans(name)] == [name]


@pytest.mark.parametrize("sign", ["ﷺ", "ﷲ", "﷽", "ﷻ", "﷼", "﴾", "﴿"])
def test_legitimate_signs_are_neither_blocked_nor_flagged(sign):
    text = f"قال النبي {sign} في الحديث."
    plain = default_gate("ae").check("قال النبي في الحديث.").findings
    assert len(default_gate("ae").check(text).findings) == len(plain)
    assert audit(text).findings == ()


def test_dropped_marks_never_join_two_numerals():
    found = find_numbers("9\u200f9 و 5ـ6")
    assert [(t.text, t.value) for t in found] == [(v, v) for v in ("9", "9", "5", "6")]

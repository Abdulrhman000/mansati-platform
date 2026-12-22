"""T-120-cont: الترتيب المنطقي لأسطر PDF العربية. النصوص مخترعة، والملفات تُرسم كما ترسمها برامج PDF:
قطع من اليسار إلى اليمين بمواضعها."""

from __future__ import annotations

import dataclasses
import re
from collections import Counter

import pytest

from app.integration import pdf_lines
from app.integration.api import FileRejected, ImportLimits, pdf_page_texts
from tests.library_samples import pdf, pdf_of, visual

LIMITS = ImportLimits.from_defaults()
UP = (1, 0, 0, 1)


def drawn(*pieces, own_block=True) -> str:
    """``(النص كما يُرسم، x، y[، دوران])`` لكل قطعة؛ ``own_block`` يضع كلاً منها في كتلة ``BT``."""

    def content(codes):
        shown = []
        for text, x, y, *turn in pieces:
            matrix = " ".join(str(n) for n in (*(turn[0] if turn else UP), x, y))
            hexed = "".join(f"{codes[c]:02X}" for c in text)
            shown.append(f"/F1 12 Tf {matrix} Tm <{hexed}> Tj")
        if own_block:
            return " ".join(f"BT {s} ET" for s in shown).encode()
        body = " ".join(s.removeprefix("/F1 12 Tf ") for s in shown)
        return f"BT /F1 12 Tf {body} ET".encode()

    letters = "".join(p[0] for p in pieces)
    [text] = pdf_page_texts(pdf_of([letters], [content]), LIMITS)
    return text


def row(*pieces, own_block=True, gap=0) -> str:
    placed, x = [], 50
    for text in pieces:
        placed.append((text, x, 700))
        x += 3 * len(text) + gap  # أضيق من عرض الحرف، فلا يحسبها pypdf فجوة
    return drawn(*placed, own_block=own_block)


def ar(text: str) -> str:
    return text[::-1]


@pytest.mark.parametrize("own_block", [True, False])
def test_a_number_and_its_brackets_return_to_their_place(own_block):
    assert row(ar("): الهدف"), "2", "( ", ar("المادة "), own_block=own_block) == "المادة (2): الهدف"


@pytest.mark.parametrize("pieces,want", [
    ((")", "G2C", "( ", ar("الأفراد")), "الأفراد (G2C)"),
    (("(G2C)", " ", ar("الأفراد")), "الأفراد (G2C)"),
    ((ar(" يوماً"), "18", ar("إلى")), "إلى 18 يوماً"),
    (("86", ar("س")), "س86"),
    ((ar(" قائمة"), "ISO", " ", "9001", " ", ar("معيار")), "معيار ISO 9001 قائمة"),
    ((ar(" جديد"), "ISO (9001) v2", ar("دليل ")), "دليل ISO (9001) v2 جديد"),
    ((")", "3", "( )", "2", "( ", ar("البنود")), "البنود (2) (3)"),
    ((ar("خدمة"), " ", "3", ar("، "), "2", " ", ar("البند")), "البند 2، 3 خدمة"),
    (("%25", " ", ar("نسبة")), "نسبة 25%"), (("25%", " ", ar("نسبة")), "نسبة 25%"),
    ((ar("نص"), " .", "1"), "1. نص"), (("8", ".", "5", " ", ar("البند")), "البند 8.5"),
    (("٢٠٢٦", " ", ar("عام")), "عام ٢٠٢٦"), (("٨٫٥٫٦", " ", ar("البند")), "البند ٨٫٥٫٦"),
])  # fmt: skip
def test_mixed_lines(pieces, want):
    assert row(*pieces) == want
    assert row("".join(pieces)) == want.replace("إلى 18", "إلى18")  # أمر رسم واحد: لا فصل داخله


@pytest.mark.parametrize("line", [
    "المادة (2): الهدف", "8.5.6 نقل الخلايا", "بند (أ) ثم [ب]", "تقرير Annual Report 2026 المعتمد",
    "عام ٢٠٢٦ في ١٢/٠٣", "1) نص", "أصلًا كان", "جدول 10 20 30",
])  # fmt: skip
def test_a_whole_line_in_one_piece(line):
    assert pdf_page_texts(pdf([line]), LIMITS) == [line + "\n"]


def test_columns_and_paragraphs_keep_the_order_of_the_file():
    """عمودان متوازيان رُسم كل منهما كاملاً: لا يُخلط سطر من هذا بسطر من ذاك."""
    text = drawn((ar("يمين أول"), 300, 700), (ar("يمين ثان"), 300, 680),
                 (ar("يسار أول"), 50, 700), (ar("يسار ثان"), 50, 680))  # fmt: skip
    assert text.split("\n") == ["يمين أول", "يمين ثان", "يسار أول", "يسار ثان"]


def test_a_table_row_reads_from_the_right_and_an_english_row_does_not_move():
    text = drawn(("20", 50, 700.5), ("10", 200, 700), (ar("المؤشر"), 400, 701),
                 ("Unit", 300, 680), ("Name", 50, 680))  # fmt: skip
    first, second = text.split("\n")
    assert first.split() == ["المؤشر", "20", "10"]
    assert second == "UnitName"  # كما يعيده pypdf: لا ترتيب ولا مسافة


def test_english_and_rotated_text_are_exactly_what_the_library_returns(monkeypatch):
    english = "Contents\n2 (b) 1.1 Scope ( odd )spacing(\n8.5.6 Moving"
    page = pdf([english])
    assert pdf_page_texts(page, LIMITS) == [english + "\n"]
    turned = drawn((ar("مدور "), 100, 300, (0, 1, -1, 0)), ("7", 100, 340, (0, 1, -1, 0)),
                   ("(", 100, 350, (0, 1, -1, 0)), (ar("سطر قائم"), 50, 700))  # fmt: skip
    monkeypatch.setattr(pdf_lines, "_is_arabic", lambda _: False)
    plain = drawn((ar("مدور "), 100, 300, (0, 1, -1, 0)), ("7", 100, 340, (0, 1, -1, 0)),
                  ("(", 100, 350, (0, 1, -1, 0)), (ar("سطر قائم"), 50, 700))  # fmt: skip
    assert turned == plain


def test_a_lost_character_returns_the_library_text(monkeypatch):
    pieces = (ar("): الهدف"), "2", "( ", ar("المادة "))
    monkeypatch.setattr(pdf_lines, "_logical", lambda _: "المادة (2): الهد")
    kept = row(*pieces)
    assert Counter("".join(kept.split())) == Counter("المادة(2):الهدف") and "المادة (2)" not in kept


@pytest.mark.parametrize("line,want", [
    ("المادة )2( في )نص(", "المادة (2) في (نص)"), (")أ( و»ب«", "(أ) و«ب»"),
    ("بند (أ) و)ب(", "بند (أ) و)ب("), ("نهاية) بلا بداية", "نهاية) بلا بداية"),
    ("1) نص (أ", "1) نص (أ"), ("2) أول (تكملته", "2) أول (تكملته"),
    ("الأفراد( G2C)", "الأفراد (G2C)"), ("بند ( 2 ) ثم", "بند (2) ثم"), ("(أ )نص", "(أ) نص"),
    ("خلًال استطلًاعات أصلًا، عملًا", "خلال استطلاعات أصلًا، عملًا"), ("كتابًا", "كتابًا"),
])  # fmt: skip
def test_brackets_spacing_and_tanween(line, want):
    assert pdf_lines._polished(line) == want


def test_limits_still_hold_with_arabic_lines():
    data = pdf([f"{n}.1 سطر رقم {n}" for n in range(1, 4)])
    with pytest.raises(FileRejected) as caught:
        pdf_page_texts(data, dataclasses.replace(LIMITS, max_pdf_pages=2))
    assert caught.value.code == "page_limits"
    with pytest.raises(FileRejected) as caught:
        pdf_page_texts(data, dataclasses.replace(LIMITS, max_uncompressed_bytes=60))
    assert caught.value.code == "pdf_limits"


def test_a_very_long_line_does_not_cost_quadratic_time():
    """آلاف القطع على سطر واحد: كل خطوة بعدها محدودة، فلا تُعاد قراءة السطر لكل قطعة."""
    import time

    pieces = [pdf_lines._Piece(t, n, 0, True, n % 2 == 0)
              for n, t in enumerate(["سا", "7(", "ـ", ") 3"] * 20_000)]  # fmt: skip
    began = time.perf_counter()
    line = pdf_lines._logical(pieces)
    assert time.perf_counter() - began < 10
    assert len(re.sub(r"\s", "", line)) == sum(len(p.text.replace(" ", "")) for p in pieces)


def test_the_sample_drawing_keeps_every_number_forward():
    assert visual("عام ٢٠٢٦ ثم 2027") == "2027 مث ٢٠٢٦ ماع"

"""T-407: خلايا الأرقام في جداول PDF العربية. الصفحات مخترعة وتُرسم خلاياها بمواضعها، والقراءة كلها
من ``pdf_page_texts``. عرض كل حرف نصف حجم الخط: 6 وحدات في خط 12."""

from __future__ import annotations

import re

import pytest

from app.integration import pdf_lines
from app.integration.api import ImportLimits, pdf_page_texts
from tests.library_samples import pdf_of, visual

LIMITS = ImportLimits.from_defaults()
EM, CHAR = 12, 6
HEADER = [("المؤشر", 400), ("2024", 250), ("2025", 100)]
ROW = [("رضا المتعاملين", 400), ("71", 256), ("84", 106)]


def page(*rows, one_block=False, setup="", font="/F1 12 Tf") -> str:
    """``rows``: قائمة ``(نص منطقي، x)`` لكل صف، تُرسم خلاياه بترتيبها في القائمة."""
    placed = [(visual(t), x, 700 - 20 * n) for n, row in enumerate(rows) for t, x in row]

    def content(codes):
        out = []
        for text, x, y in placed:
            code = "".join(f"{codes[c]:02X}" for c in text)
            shown = f"1 0 0 1 {x} {y} Tm <{code}> Tj"
            out.append(shown if one_block else f"BT {font} {shown} ET")
        body = " ".join(out)
        return (f"BT {font} {setup} {body} ET" if one_block else f"{setup} {body}").encode()

    [text] = pdf_page_texts(pdf_of(["".join(t for t, _, _ in placed)], [content], 500), LIMITS)
    return text


def raw(letters: str, write) -> str:
    """محتوى يكتبه الاختبار؛ ``write`` يأخذ دالة تحول النص المرئي إلى رموزه."""

    def content(codes):
        return write(lambda t: "<" + "".join(f"{codes[c]:02X}" for c in t) + ">").encode()

    [text] = pdf_page_texts(pdf_of([letters], [content], 500), LIMITS)
    return text


def words(*tokens, gap: float, size=CHAR) -> list[tuple[str, float]]:
    """كلمات سطر من اليمين بفراغ ``gap`` من حجم الخط، كل كلمة أمر رسم وعلى يسارها مسافة مرسومة."""
    out, right = [], 560.0
    for token in tokens:
        left = right - size * len(token)
        out.append((token + " " if re.search("[ء-ي]", token) else " " + token, left - size))
        right = left - gap * EM
    return out


@pytest.mark.parametrize("one_block", [False, True])
@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 0, 2), (1, 2, 0)])
def test_each_number_reads_under_its_year(order, one_block):
    rows = [[row[n] for n in order] for row in (HEADER, ROW)]
    assert page(*rows, one_block=one_block) == "المؤشر 2024 2025\nرضا المتعاملين 71 84"


@pytest.mark.parametrize("one_block", [False, True])
@pytest.mark.parametrize("row,want", [
    ([("أ", 500), ("10", 400), ("20", 300), ("30", 200), ("40", 100)], "أ 10 20 30 40"),
    ([("نسبة الرضا", 450), ("71%", 300), ("84.5%", 200)], "نسبة الرضا 71% 84.5%"),
    ([("صافي الأثر", 450), ("-5", 300), ("12", 200), ("-7.5%", 100)], "صافي الأثر -5 12 -7.5%"),
    ([("الأثر", 450), ("-٥٢", 300), ("٣١", 200)], "الأثر -٥٢ ٣١"),
    ([("الحد", 450), ("≥90", 300), ("<15", 200)], "الحد ≥90 <15"),
    ([("الكلفة", 450), ("1,250,000", 300), ("990.75", 200)], "الكلفة 1,250,000 990.75"),
    ([("المدة", 450), ("12 يوماً", 300), ("9 أيام", 200)], "المدة 12 يوماً 9 أيام"),
    ([("المعيار", 450), ("ISO 9001:2015", 300), ("84", 200)], "المعيار ISO 9001:2015 84"),
    ([("المرجع", 450), ("KPI-12", 350), ("71", 250), ("n/a", 150)], "المرجع KPI-12 71 n/a"),
    ([("الفترة", 450), ("2020-2025", 300), ("71", 200)], "الفترة 2020-2025 71"),
    ([("التاريخ", 450), ("12/11/2025", 300), ("01/02/2026", 150)], "التاريخ 12/11/2025 01/02/2026"),
    ([("القراءة", 450), ("(71)", 300), ("(84)", 200)], "القراءة (71) (84)"),
    ([("القراءة", 450), ("٧١", 300), ("٨٤", 200)], "القراءة ٧١ ٨٤"),
    ([("رضا الشركاء", 450), ("71", 300), ("–", 200), ("84", 100)], "رضا الشركاء 71 – 84"),
])  # fmt: skip
def test_cells_of_a_row(row, want, one_block):
    assert page(row, one_block=one_block) == want
    assert page(row[::-1], one_block=one_block) == want


def test_an_empty_cell_adds_nothing_and_the_others_keep_their_order():
    """موضع الخلية الفارغة لا يظهر في النص؛ حد معروف."""
    assert page([("الرضا", 450), ("71", 300), ("90", 100)]) == "الرضا 71 90"


@pytest.mark.parametrize("text", [
    "الخطة 2020-2025 المعتمدة", "الخطة 2020 – 2025 المعتمدة", "نسبة 84.5 من 1,250,000",
    "نما 12% في عام", "يوم 12/11/2025 صباحاً", "البند 4.1.2 من الدليل", "القانون 45 لسنة 2021",
    "هاتف 04 123 4567 للتواصل", "معيار ISO 9001:2015 المعتمد", "البنود (2) (3) منه",
    "عام ٢٠٢٦ في ١٢/٠٣", "Annual Report 2026 تقرير",
])  # fmt: skip
def test_ordinary_lines_do_not_change(text, monkeypatch):
    """السطر أمراً واحداً، ثم كل كلمة مرئية أمراً بفراغ معتاد: كما كان النص قبل تمييز الخلايا."""
    seen, x, pieces = visual(text), 50.0, []
    for token in re.findall(r"\S+", seen):
        pieces.append((visual(token), x))
        x += CHAR * len(token) + 0.28 * EM
    now = [page([(text, 50)]), page(pieces), page(pieces, one_block=True)]
    monkeypatch.setattr(pdf_lines, "CELL_GAP", float("inf"))
    monkeypatch.setattr(pdf_lines, "_SURE_GAP", float("inf"))
    assert now == [page([(text, 50)]), page(pieces), page(pieces, one_block=True)]


@pytest.mark.parametrize("gap", [0.5, 1.0, 1.6])
def test_a_justified_line_is_not_a_table(gap):
    """الفراغ الواسع بين كلمتين عربيتين في السطر نفسه يعني ضبط الهوامش لا أعمدة."""
    line = words("تمتد", "الخطة", "المعتمدة", "2025", "–", "2020", "وهاتفها", "4567", "123", "04",
                 gap=gap)  # fmt: skip
    assert (
        page(line[::-1])
        == page(line[::-1], one_block=True)
        == "تمتد الخطة المعتمدة 2020 – 2025 وهاتفها 04 123 4567"
    )


def test_a_justified_range_without_two_arabic_words_stays_a_range():
    assert page(words("خلال", "2025", "–", "2020", gap=1.2)[::-1]) == "خلال 2020 – 2025"


def test_word_spacing_inside_one_operator_is_justification_too():
    drawn = [" اهلك", " 2020", " –", " 2025", " ةدمتعملا", " ةطخلا", " دتمت"]
    text = raw("".join(drawn), lambda h: (
        f"BT /F1 12 Tf 1 0 0 1 50 700 Tm [{' -500 '.join(map(h, drawn))}] TJ ET"))  # fmt: skip
    assert text == "تمتد الخطة المعتمدة 2020 – 2025 كلها"


def test_cells_drawn_by_one_operator_with_offsets_or_spaces():
    label = visual("رضا المتعاملين")
    offsets = raw(
        label + "7184 ",
        lambda h: (
            f"BT /F1 12 Tf 1 0 0 1 50 700 Tm [{h('84')} -6000 {h('71')} -6000 {h(label)}] TJ ET"
        ),
    )
    backwards = raw(
        label + "7184 ",
        lambda h: (
            f"BT /F1 12 Tf 1 0 0 1 300 700 Tm [{h(label)} 14000 {h('71')} 9000 {h('84')}] TJ ET"
        ),
    )
    spaces = raw(
        label + "7184 ",
        lambda h: (
            f"BT /F1 12 Tf 1 0 0 1 50 700 Tm {h('84' + ' ' * 9 + '71' + ' ' * 9 + label)} Tj ET"
        ),
    )
    spaced = raw(label + "7184 ", lambda h: (
        f"q 3 Tc 100 Tz BT /F1 12 Tf 1 0 0 1 50 700 Tm {h('84')} Tj [-6000 {h('71')}] TJ ET Q"
        f" BT /F1 12 Tf 1 0 0 1 300 700 Tm {h(label)} Tj ET"))  # fmt: skip
    assert {offsets, backwards, spaces, spaced} == {"رضا المتعاملين 71 84"}


def test_numbers_close_together_do_not_join_even_without_a_cell():
    """0.4 من حجم الخط: ليست خلايا بيقين، فالترتيب كما رُسم، والرقمان منفصلان."""
    assert page(words("القيم", "71", "84", gap=0.4)) == "القيم 84 71"
    assert page(words("القيم", "71", "84", gap=0.4), one_block=True) == "القيم 84 71"


def test_a_number_drawn_digit_by_digit_stays_one_number():
    digits = [(d, 100 + CHAR * n) for n, d in enumerate("2025")]
    assert page([("عام", 400), *digits]) == "عام 2025"
    assert page([("عام", 400), *digits[::-1]], one_block=True) == "عام 2025"


def test_a_header_of_years_alone_follows_its_table():
    """سطر بلا حرف عربي فوق صفوف عربية بأعمدتها: يُقرأ من اليمين مثلها."""
    years, more = HEADER[1:], [("سرعة الرد", 400), ("60", 256), ("65", 106)]
    want = "2024 2025\nرضا المتعاملين 71 84\nسرعة الرد 60 65"
    assert page(years, ROW, more) == page(years[::-1], ROW[::-1], more) == want
    totals = [("131", 253), ("149", 103)]
    assert page(HEADER, ROW, totals[::-1]).split("\n")[2] == "131 149"


@pytest.mark.parametrize("line,want", [
    ([("Trust", 50), ("71", 106), ("84", 256)], "Trust 71 84"),  # صف إنجليزي يبدأ من اليسار
    ([("71", 20), ("84", 180)], "71 84"),  # ليس على أعمدة الصف العربي
    ([("84", 180), ("71", 20)], "84 71"),  # رُسم معكوساً: لا يلتصق رقماه
])  # fmt: skip
def test_a_line_that_is_not_of_the_table_keeps_its_drawing_order(line, want):
    assert page(ROW, line).split("\n")[1].split() == want.split()


def test_a_far_line_or_another_table_between_ends_the_table():
    far = [("84", 106), ("71", 256)]
    empty: list = []
    assert page(ROW, *[empty] * 7, far).split("\n")[1] == "84 71"
    other = [("1", 20), ("2", 60)]
    assert page(ROW, other, far).split("\n")[2] == "84 71"


def test_unmeasured_text_is_read_as_before(monkeypatch):
    """أمر ``'`` بلا موضع محسوب، وصفحة تختلف محارفها: لا خلايا، ولا يضيع حرف."""
    label = visual("رضا")
    text = raw(label + "7184", lambda h: (
        f"BT /F1 12 Tf 1 0 0 1 300 700 Tm {h(label)} Tj 1 0 0 1 200 700 Tm {h('71')} '"
        f" 1 0 0 1 50 700 Tm {h('84')} Tj ET"))  # fmt: skip
    assert sorted("".join(text.split())) == sorted("رضا7184")
    monkeypatch.setattr(pdf_lines, "_logical", lambda _: "")
    assert page(ROW, one_block=True).endswith("7184")  # نص pypdf: قد تلتصق الأرقام فيه


def test_words_of_separate_cells_do_not_join():
    row = [("المفهوم", 400), ("السعودية", 250), ("الإمارات", 100)]
    assert page(row) == page(row, one_block=True) == "المفهوم السعودية الإمارات"


def test_broken_widths_in_the_file_do_not_split_a_number(monkeypatch):
    """عرض صفر لكل رقم: يُستبدل بنصف حجم الخط، فلا يظهر فراغ وهمي داخل الرقم."""
    from pypdf.generic import _font

    monkeypatch.setattr(_font.Font, "get_text_width", lambda *_: 0)
    digits = [(d, 100 + CHAR * n) for n, d in enumerate("2025")]
    assert page([("عام", 400), *digits[::-1]]) == "عام 2025"

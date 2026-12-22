"""أسئلة دليل نظام النجوم العالمي وقنواتها، مستخرجة من الدليل نفسه (T-105-cont3، Q-311).

الدليل لا يكتب انطباق السؤال نصاً: تحت كل سؤال سبعة رموز قنوات (مفتاحها في الصفحة 11)، الأزرق منها
ينطبق والرمادي لا ينطبق. يقرأ السكربت موضع كل رمز ولونه من أوامر رسم الصفحة، ويربطه بأقرب رقم سؤال
فوقه في العمود نفسه، ويربط السؤال بعنوان محوره الفرعي. لا نص سؤال ولا نص مرحلة نضج في الناتج:
أرقام، وعناوين محاور، وصفحات.

أي شيء لا يُقرأ بيقين (رمز في غير موضعه، أو صورة تعني قناتين، أو سؤال مكرر أو ناقص) يوقف الاستخراج.

من جذر المستودع::

    python -m scripts.star_questions          # يفشل إن خالف questions.json الدليل
    python -m scripts.star_questions --write  # يكتبه من جديد
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.generic import StreamObject

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "inputs" / "g1" / "services" / "global-star-rating-2022-ed2-ar.pdf"
OUTPUT = ROOT / "config" / "framework_packs" / "global-star-rating-2022" / "questions.json"
LEGEND_PAGE, FIRST_PAGE = 11, 12
AXIS_PAGES = (11, 21, 30, 48, 73, 86, 97, 106)
QUESTIONS, SUB_AXES = 315, 35
CHANNELS = ("customer_happiness_centre", "call_centre", "website", "mobile_app", "smart_centre",
            "shared_centre", "outsourced_centre")  # fmt: skip
"""بترتيب مفتاح الصفحة 11 من أعلى إلى أسفل، وهو ترتيب الرموز تحت السؤال من اليمين إلى اليسار."""
LEVELS = 4
TITLE_VARIANTS = ("2.4",)
"""عنوانه «المتعاملين» في صفحة محوره (21) و «المتعامل» في صفحته (29)؛ المعتمد صفحة المحور."""
STEP, CHANNEL_X, LEVEL_X, COLUMN = 26.0, 88.2, 459.2, 659.0
"""المسافة بين رمزين، وأول رمز قناة وأول رمز فئة في العمود الأيسر، وبُعد العمود الأيمن عنه."""
MIDDLE, ICON = 700.0, (19.0, 21.0)
LATIN_CODE = re.compile(r"\s*([1-8]\.\d)\s*")

Place = tuple[int, int, float]
"""ترتيب القراءة: الصفحة، والعمود (الأيمن أولاً)، والارتفاع من أعلى."""


class Unreadable(ValueError):
    """الدليل لا يُقرأ كما افترض السكربت: لا تخمين."""


def _place(page: int, x: float, y: float) -> Place:
    return page, 0 if x > MIDDLE else 1, -y


def _blue(image: StreamObject) -> bool:
    """متوسط لون الرمز: الأزرق تتباعد فيه المركبات، والرمادي تتساوى."""
    space = image["/ColorSpace"]
    if image["/Filter"] != "/FlateDecode" or space[0] != "/Indexed":
        raise Unreadable("رمز بترميز غير متوقع")
    table = space[3].get_object()
    lut = table.get_data() if isinstance(table, StreamObject) else table.original_bytes
    data = image.get_data()
    red, green, blue = (sum(lut[i * 3 + k] for i in data) / len(data) for k in range(3))
    spread = max(red, green, blue) - min(red, green, blue)
    if 3 < spread < 20:
        raise Unreadable(f"لون رمز بين الأزرق والرمادي: {spread:.1f}")
    return spread >= 20


def _slot(x: float) -> tuple[int, str]:
    """العمود، واسم القناة أو ``level``. رمز في غير موضعه خطأ."""
    left = x - (COLUMN if x > MIDDLE else 0)
    for start, count in ((CHANNEL_X, len(CHANNELS)), (LEVEL_X, LEVELS)):
        n = round((left - start) / STEP)
        if 0 <= n < count and abs(left - start - n * STEP) <= 1.5:
            return x > MIDDLE, CHANNELS[-1 - n] if start == CHANNEL_X else f"level{n}"
    raise Unreadable(f"رمز في موضع غير متوقع: {x}")


def _clean(text: str) -> str:
    return " ".join(text.replace("\u0640", "").replace("\u00a0", " ").split())


def _page(page: Any, number: int) -> tuple[list[Any], list[Any]]:
    images = page["/Resources"].get("/XObject") or {}
    icons: list[Any] = []
    texts: list[Any] = []

    def draw(op: bytes, args: Any, cm: list[float], _tm: Any) -> None:
        if op == b"Do" and ICON[0] <= cm[0] <= ICON[1]:
            image = images[args[0]].get_object()
            if image["/Subtype"] == "/Image":
                icons.append((_place(number, cm[4], cm[5]), cm[4], image))

    def text(value: str, cm: list[float], tm: list[float], _font: Any, size: float) -> None:
        if value.strip():
            x, y = tm[4] * cm[0] + cm[4], tm[5] * cm[3] + cm[5]
            texts.append((_place(number, x, y), x, value, abs(size * tm[3])))

    page.extract_text(visitor_operand_before=draw, visitor_text=text)
    return icons, texts


def _numbers(texts: list[Any]) -> list[tuple[Place, int]]:
    """رقم السؤال أرقام لاتينية يسار حرف السين على السطر نفسه."""
    found = []
    for place, x, value, _ in texts:
        if value.strip() == "س":
            near = sorted((x2, v) for p2, x2, v, _ in texts
                          if p2[:2] == place[:2] and abs(p2[2] - place[2]) < 1 and x - 40 < x2 < x
                          and re.fullmatch(r"[\d.\s]+", v))  # fmt: skip
            found.append((place, int(re.sub(r"\D", "", "".join(v for _, v in near)))))
    return found


def _titles(texts: list[Any], size: float, above: float, below: float) -> list[Any]:
    """رمز المحور الفرعي وعنوانه: ما كُتب بحجم ``size`` في عموده قرب ارتفاع الرمز."""
    out = []
    for place, _, value, _ in texts:
        if (m := LATIN_CODE.fullmatch(value)) is None:
            continue
        lines = [(p[2], v) for p, _, v, s in texts
                 if p[:2] == place[:2] and place[2] - above <= p[2] <= place[2] + below
                 and abs(s - size) < 1 and not LATIN_CODE.fullmatch(v)]  # fmt: skip
        if not lines:
            raise Unreadable(f"المحور الفرعي {m[1]} بلا عنوان في الصفحة {place[0]}")
        out.append((place, m[1], _clean(" ".join(v for _, v in sorted(lines)))))
    return out


def extract(guide: Path = GUIDE) -> dict[str, Any]:
    pages = PdfReader(guide).pages
    meanings: dict[str, tuple[str, bool]] = {}
    rows: dict[Place, dict[str, bool]] = defaultdict(dict)
    numbers: list[tuple[Place, int]] = []
    heads: list[tuple[Place, str, str]] = []
    for number in range(FIRST_PAGE, len(pages) + 1):
        if number in AXIS_PAGES:
            continue
        icons, texts = _page(pages[number - 1], number)
        for place, x, image in icons:
            digest = hashlib.sha256(image._data).hexdigest()
            _, slot = _slot(x)
            if digest not in meanings:
                meanings[digest] = (slot, _blue(image))
            if meanings[digest][0] != slot:
                raise Unreadable(f"الصورة نفسها في موضعي {slot} و {meanings[digest][0]}")
            rows[place[0], place[1], round(place[2])][slot] = meanings[digest][1]
        numbers += _numbers(texts)
        heads += _titles(texts, 22, 0, 60)
    found: dict[int, tuple[Place, list[str]]] = {}
    for place, marks in rows.items():
        above = [(p, n) for p, n in numbers if p[:2] == place[:2] and p < place]
        if not above or len(marks) != len(CHANNELS) + LEVELS:
            raise Unreadable(f"رموز بلا سؤال أو ناقصة في الصفحة {place[0]}")
        n = max(above)[1]
        if n in found:
            raise Unreadable(f"السؤال {n} بصفي رموز")
        found[n] = place, [c for c in CHANNELS if marks[c]]
    if sorted(found) != list(range(1, QUESTIONS + 1)) or len(numbers) != QUESTIONS:
        raise Unreadable(f"الأسئلة المقروءة {len(found)} لا {QUESTIONS}")
    return _document(guide, found, sorted(heads), pages)


def _plain(title: str) -> str:
    return re.sub(r"[\u064b-\u0652]", "", title)


def _document(guide: Path, found: dict[int, Any], heads: list[Any], pages: Any) -> dict[str, Any]:
    if len(heads) != SUB_AXES or [h[1] for h in heads] != sorted({h[1] for h in heads}):
        raise Unreadable("عناوين المحاور الفرعية ليست 35 مرتبة")
    owned: dict[str, list[dict[str, Any]]] = {code: [] for _, code, _ in heads}
    for n in range(1, QUESTIONS + 1):
        place, channels = found[n]
        code = max(h for h in heads if h[0] < place)[1]
        owned[code].append({"number": n, "page": place[0], "channels": channels})
    flat = [q["number"] for rows in owned.values() for q in rows]
    if flat != sorted(flat) or not all(owned.values()):
        raise Unreadable("ترتيب الأسئلة لا يوافق ترتيب محاورها")
    axes = []
    for i, number in enumerate(AXIS_PAGES, start=1):
        _, texts = _page(pages[number - 1], number)
        listed = {code: title for _, code, title in _titles(texts, 18, 10, 0)}
        mine = [h for h in heads if h[1][0] == str(i)]
        if sorted(listed) != [code for _, code, _ in mine]:
            raise Unreadable(f"صفحة المحور {i} لا تذكر محاوره الفرعية نفسها")
        for _, code, title in mine:
            if _plain(title) != _plain(listed[code]) and code not in TITLE_VARIANTS:
                raise Unreadable(f"عنوان {code} في صفحته يخالف صفحة محوره")
        big = [v for _, _, v, size in texts if 40 < size < 60]
        subs = [
            {"code": c, "title_ar": listed[c], "page": place[0], "questions": owned[c]}
            for place, c, _ in mine
        ]
        title = _clean(" ".join(big))
        axes.append({"code": str(i), "title_ar": title, "page": number, "sub_axes": subs})
    return {"format_version": 1, "source_sha256": hashlib.sha256(guide.read_bytes()).hexdigest(),
            "legend_page": LEGEND_PAGE, "axes": axes}  # fmt: skip


def render(document: dict[str, Any]) -> str:
    """سطر لكل سؤال: يُراجع في الـ PR ويُقارن بالصفحة."""

    def one(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    axes = []
    for axis in document["axes"]:
        subs = []
        for sub in axis["sub_axes"]:
            rows = ",\n".join(f"    {one(q)}" for q in sub["questions"])
            head = {k: v for k, v in sub.items() if k != "questions"}
            subs.append(f'   {one(head)[:-1]}, "questions": [\n{rows}]}}')
        head = {k: v for k, v in axis.items() if k != "sub_axes"}
        axes.append(f'  {one(head)[:-1]}, "sub_axes": [\n' + ",\n".join(subs) + "]}")
    head = {k: v for k, v in document.items() if k != "axes"}
    return f'{one(head)[:-1]},\n "axes": [\n' + ",\n".join(axes) + "]}\n"


def main(argv: list[str]) -> int:
    text = render(extract())
    if "--write" in argv:
        OUTPUT.write_text(text, encoding="utf-8", newline="\n")
        return 0
    same = OUTPUT.is_file() and OUTPUT.read_text(encoding="utf-8") == text
    print("مطابق للدليل" if same else "questions.json لا يطابق الدليل")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

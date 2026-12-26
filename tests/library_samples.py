"""حزم ونصوص **مخترعة** لاختبارات مكتبة المراجع (T-120): موضوعها المنارات والحدائق، ولا سطر فيها من
دليل ولا معيار حقيقي. معرّفات المراجع من السجل لأن البحث لا يعمل على غيرها، والمفتاح مفتاح اختبار.

``pdf`` ملف PDF صغير بطبقة نص وخريطة ToUnicode، فيُستخرج منه أي حرف، وأشكال العرض العربية القديمة.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from collections.abc import Callable
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY = bytes(range(32))
DESIGN_EDITION = "2.0, 2023"

ARABIC = [
    "1.1 نطاق دليل المنارات\nيصف هذا الدليل المخترع تشغيل المنارات الساحلية الصغيرة وحدائقها.",
    "1.2 المصطلحات\nالعدسة هي الجزء الزجاجي الذي يجمع ضوء المصباح ويرسله إلى البحر.",
    "2.1 تنظيف العدسة\nتُنظف عدسة المنارة بقماش قطني جاف كل صباح، ولا يُستعمل الماء المالح.",
    "2.2 وقود المصباح\nيُحفظ وقود المصباح في خزان معدني بعيد عن الدرج، ويُقاس مستواه مرتين يومياً.",
    "3.1 مناوبات الحراس\nيتناوب الحراس على البرج، وتُسجل كل مناوبة في دفتر المنارة بتوقيع الحارس.",
    "3.2 تدريب الحراس\nيتدرب الحارس الجديد أسبوعين مع حارس قديم قبل أن يعمل منفرداً في البرج.",
    "4.1 إنذار الضباب\nعند الضباب الكثيف يُطلق البوق كل دقيقتين حتى تتضح الرؤية من الشرفة.",
    "4.2 سلم البرج\nيُفحص سلم البرج الحلزوني كل شهر، وتُستبدل الدرجة المتآكلة قبل استعماله.",
    "5.1 حديقة المنارة\nتُزرع في الحديقة نباتات تتحمل الملوحة، ويُروى الزعتر من خزان المطر.",
    "5.2 استقبال الزوار\nيُستقبل الزوار عصراً في مجموعات صغيرة، ولا يصعد طفل دون مرافق بالغ.",
]
ENGLISH = [
    "Contents\n1.1 Scope 2\n1.2 Lens care 3\n8.5.6 Moving the beehives 7",
    "1.1 Scope\nThis invented handbook covers small orchards, beehives and stone walls.",
    "1.2 Pruning ladders\nPruning ladders are stored flat in the barn and inspected every spring.",
    "2.1 Watering schedule\nYoung trees are watered at dawn; older trees drink only in drought.",
    "2.2 Frost protection\nWhen frost is forecast, cover the blossoms with linen before sunset.",
    "3.1 Harvest baskets\nPickers use shallow baskets so the pears are never stacked too deep.",
    "8.5.6 Moving the beehives\nBeehives are moved at night, after the entrance is shut with mesh.",
    "8.5.7 Honey records\nThe keeper writes the weight of honey per hive in the green notebook.",
    "9.1 Stone walls\nFallen stones are rebuilt dry, without mortar, starting from the largest.",
]
UNREADABLE = "[غير مقروء]"
LAB = "٨٫٥٫٦ رصيف القوارب\nيُربط القارب بحبلين عند الرصيف الشرقي، ويُفحص الحبل بعد كل عاصفة."
BUOY = "العوامات\nتُطلى العوامة الحمراء كل ستة شهور قبل موسم الصيد."


def cmap(codes: dict[str, int]) -> bytes:
    rows = "\n".join(f"<{n:02X}> <{c.encode('utf-16-be').hex().upper()}>" for c, n in codes.items())
    return (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /T def\n"
        "/CMapType 2 def 1 begincodespacerange <00> <FF> endcodespacerange\n"
        f"{len(codes)} beginbfchar\n{rows}\nendbfchar endcmap end end"
    ).encode()


def visual(line: str) -> str:
    """ترتيب المحارف كما ترسمه برامج PDF: من اليسار إلى اليمين، والأرقام واللاتيني بترتيبها."""
    if not re.search("[\u0600-\u06ff\ufb50-\ufeff]", line):
        return line
    return re.sub(
        r"[0-9A-Za-z]+(?:[. ]+[0-9A-Za-z]+)*|[\u0660-\u0669]+(?:[/\u066b]?[\u0660-\u0669]+)*",
        lambda m: m[0][::-1],
        line,
    )[::-1]


def pdf(pages: list[str], order: Callable[[str], str] = visual) -> bytes:
    """سطر لكل أمر رسم. ``order`` ترتيب محارفه كما تُرسم."""
    pages = ["\n".join(order(line) for line in p.split("\n")) for p in pages]

    def lines(page: str) -> Callable[[dict[str, int]], bytes]:
        return lambda codes: b"BT /F1 12 Tf 50 700 Td %sET" % b"".join(
            b"<%s> Tj 0 -20 Td " % "".join(f"{codes[c]:02X}" for c in line).encode()
            for line in page.split("\n") if line
        )  # fmt: skip

    return pdf_of(pages, [lines(p) for p in pages])


def pdf_of(pages: list[str], contents: list[Callable[[dict[str, int]], bytes]],
           width: int | None = None) -> bytes:  # fmt: skip
    """ملف بمحتوى صفحات يكتبه المستدعي برموز حروفه. ``width`` عرض كل حرف بجزء من ألف من حجم الخط."""
    letters = sorted({c for p in pages for c in p if c != "\n"})
    assert len(letters) < 200
    codes = {c: n for n, c in enumerate(letters, start=33)}
    objects: list[bytes] = [b"", b"", b""]
    kids = []

    def stream(data: bytes) -> int:
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data))
        return len(objects)

    for write in contents:
        content = stream(write(codes))
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents %d 0 R"
            b" /Resources << /Font << /F1 3 0 R >> >> >>" % content
        )
        kids.append(b"%d 0 R" % len(objects))
    unicode_map = stream(cmap(codes))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(kids))
    widths = b""
    if width is not None:
        row = b" ".join([b"%d" % width] * len(codes))
        widths = b"/FirstChar 33 /LastChar %d /Widths [%s] " % (32 + len(codes), row)
    objects[2] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica %s/ToUnicode %d 0 R >>" % (
        widths,
        unicode_map,
    )
    out, offsets = b"%PDF-1.7\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % o for o in offsets)
    size = len(objects) + 1
    return out + (
        b"xref\n0 %d\n0000000000 65535 f \n%strailer << /Size %d /Root 1 0 R >>\n"
        b"startxref\n%d\n%%%%EOF" % (size, table, size, len(out))
    )


def ident(data: bytes, key: bytes = KEY) -> str:
    return hmac.new(key, data, hashlib.sha256).hexdigest()[:32]


def sealed(data: bytes, name: str, key: bytes = KEY) -> bytes:
    """تشفير مستقل عن كود المنتج، بالوصف المكتوب للصيغة نفسه."""
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, data, f"mansati-library/1|{name}".encode())


REVIEWS = [{"reviewer": "rev-a", "date": "2026-12-20"}, {"reviewer": "rev-b", "date": "2026-12-21"}]


def text_json(bodies: list[str], original: bytes = b"", **over) -> bytes:
    """نص مجهّز سليم؛ ``over`` يغيّر حقلاً أو يحذفه بقيمة ``None``."""
    rows = [{"page": n, "text": t} for n, t in enumerate(bodies, start=1)]
    canonical = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    doc = {"pages": rows, "source": "ocr", "prepared_by": "typist", "reviews": REVIEWS,
           "text_sha256": hashlib.sha256(canonical).hexdigest(),
           "file_sha256": hashlib.sha256(original).hexdigest(), **over}  # fmt: skip
    return json.dumps({k: v for k, v in doc.items() if v is not None}, ensure_ascii=False).encode()


def entry(data: bytes, release: str = "client_allowed", **fields) -> dict:
    return {"object": ident(data), "names": ["ملف-سري-الاسم.pdf"],
            "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
            "release": release, **fields}  # fmt: skip


def write_pack(root: Path, listed: list[tuple[bytes, dict]], extra: tuple[bytes, ...] = (),
               **manifest) -> Path:  # fmt: skip
    """حزمة تكتبها الاختبارات بنفسها: ``listed`` (المحتوى، سطره في البيان)."""
    (root / "objects").mkdir(parents=True)
    for data in [*(d for d, _ in listed), *extra]:
        name = ident(data)
        (root / "objects" / f"{name}.bin").write_bytes(sealed(data, name))
    doc = {"format": "mansati-library/1", "packed_on": "2026-12-22",
           "files": [e for _, e in listed], **manifest}  # fmt: skip
    (root / "manifest.bin").write_bytes(sealed(json.dumps(doc).encode(), "manifest"))
    return root


def standard_pack(root: Path, release: str = "client_allowed") -> Path:
    """مراجع بأدوار مختلفة: عام بالعربية، ومتخصص بالإنجليزية فيه أرقام بنود، وعام بطبعتين."""
    ar, en = pdf(ARABIC), pdf(ENGLISH)
    now, old = (
        pdf(["2.1 Kites\nRed kites fly on Sunday."]),
        pdf(["2.1 Kites\nBlue kites on Monday."]),
    )
    scan = pdf(["", ""]) + b"\n% scan"
    lab = text_json([LAB, BUOY], scan)
    return write_pack(root, [
        (ar, entry(ar, release, reference_id="ae-services-design", edition=DESIGN_EDITION,
                   language="ar")),
        (en, entry(en, release, reference_id="iso-9001-2026", edition="ISO 9001:2026")),
        (now, entry(now, release, reference_id="kpi-racer", edition="2025", language="en")),
        (old, entry(old, release, reference_id="kpi-racer", edition="2017", language="en")),
        (scan, entry(scan, release, reference_id="ae-ai-services", edition="2023",
                     text_object=ident(lab))),
    ], extra=(lab,))  # fmt: skip

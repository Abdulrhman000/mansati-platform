"""تركيب الحزمة: فحص كل ملف، ثم استبدال الفهرس كله في معاملة واحدة (T-120، CR-005 البند 2).

- مخالفة في الحزمة نفسها (صيغة أو بصمة أو تشفير)، أو ملف غير ``client_allowed`` في ``production``:
  ``PackInvalid``، والفهرس السابق كما هو.
- ملف سليم لا يصلح للفهرسة (بلا مرجع في السجل، أو طبعة لا يعرفها، أو بلا نص): يُذكر برقمه وسببه ولا
  يُفهرس، ولا يوقف غيره. وحزمة لا يُفهرس منها شيء مرفوضة، فلا تمحو فهرساً قائماً.
- لا طبعة ولا مرجع يُخمَّن من اسم الملف أو نصه.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from app.framework.library import text
from app.framework.library.pack import MAX_PAGE, PackFile, PackInvalid, PackLimits, PackReader
from app.framework.registry import Registry, default_registry
from app.integration.api import FileRejected, ImportLimits, pdf_page_texts
from app.shared.crypto import ENVIRONMENTS
from app.shared.tenancy import Connection

PRODUCTION = "production"
OPEN_ENVIRONMENTS = ENVIRONMENTS - {PRODUCTION}
CLIENT = "client_allowed"
SKIPPED_AR = {
    "reference_missing": "بلا معرّف مرجع",
    "reference_unknown": "معرّف المرجع ليس في السجل",
    "reference_internal": "مرجع يخص مستأجره، فلا يدخل المكتبة المشتركة",
    "edition_missing": "بلا طبعة",
    "edition_unknown": "الطبعة ليست من طبعات المرجع في السجل",
    "no_text": "لا نص يُستخرج منه؛ جهّز نصه المراجَع في الحزمة",
    "text_reversed": "حروف نصه العربي معكوسة الترتيب عند الاستخراج؛ جهّز نصه المراجَع في الحزمة",
    "page_too_long": "صفحة أطول من الحد",
    "page_limits": "صفحات أكثر من الحد",
    "too_large": "أكبر من حد استخراج النص",
    "unsupported_type": "ليس PDF وبلا نص مجهّز",
    "encrypted": "ملف PDF مشفر",
    "malformed": "بنية PDF تالفة",
    "pdf_limits": "بنية PDF تتجاوز حدود المعالجة الآمنة",
}


@dataclass(frozen=True)
class Document:
    reference_id: str
    edition: str
    language: str
    release: str
    pages: Sequence[tuple[int, str]] = field(repr=False)


@dataclass(frozen=True)
class Report:
    documents: tuple[tuple[str, str, str, int, int], ...]
    """(المرجع، الطبعة، اللغة، الصفحات المفهرسة، صفحات بلا نص)."""
    skipped: tuple[tuple[int, str], ...]
    """(رقم الملف في البيان، رمز السبب)."""


class _Skip(Exception):  # noqa: N818 - سبب لا خطأ
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _governed(entry: PackFile, registry: Registry) -> tuple[str, str]:
    if entry.reference_id is None:
        raise _Skip("reference_missing")
    row = registry.rows.get(entry.reference_id)
    if row is None:
        raise _Skip("reference_unknown")
    if row.jurisdiction == "tenant":
        raise _Skip("reference_internal")
    if entry.edition is None:
        raise _Skip("edition_missing")
    if not row.knows(entry.edition):
        raise _Skip("edition_unknown")
    return row.reference_id, entry.edition


def _pages(reader: PackReader, number: int, limits: PackLimits,
           pdf: ImportLimits) -> tuple[list[tuple[int, str]], int]:  # fmt: skip
    data = reader.content(number)  # يُفحص الملف ولو كان نصه مجهزاً
    raw: Iterable[tuple[int, str]]
    if reader.manifest.files[number - 1].text_object is not None:
        raw = reader.text_pages(number)
    else:
        try:
            raw = list(enumerate(pdf_page_texts(data, pdf), start=1))
        except FileRejected as exc:
            raise _Skip(exc.code) from None
    cleaned = [(n, text.clean(body)) for n, body in raw]
    kept = [(n, body) for n, body in cleaned if any(c.isalnum() for c in body)]
    if not kept:
        raise _Skip("no_text")
    if text.reversed_arabic(" ".join(body for _, body in kept)):
        raise _Skip("text_reversed")
    if kept[-1][0] > MAX_PAGE:
        raise _Skip("page_limits")
    if any(len(body) > limits.max_page_chars for _, body in kept):
        raise _Skip("page_too_long")
    return kept, len(cleaned) - len(kept)


def read(
    root: Path, key: bytes, environment: str, *, limits: PackLimits | None = None,
    registry: Registry | None = None, pdf: ImportLimits | None = None,
) -> tuple[list[Document], Report]:  # fmt: skip
    """كل الحزمة مفحوصة ومقروءة قبل أن تُفتح معاملة."""
    if environment not in ENVIRONMENTS:
        raise PackInvalid(f"MANSATI_ENVIRONMENT مطلوب، وقيمه: {', '.join(sorted(ENVIRONMENTS))}")
    limits, rows = limits or PackLimits.from_defaults(), registry or default_registry()
    pdf = pdf or ImportLimits.from_defaults()
    reader = PackReader(root, key, limits)
    if environment == PRODUCTION:
        held = sum(f.release != CLIENT for f in reader.manifest.files)
        if held:
            raise PackInvalid(f"في الحزمة ملفات غير مسموحة للعملاء ({held})، فلا تُركب في الإنتاج")
    documents: list[Document] = []
    skipped, done = [], []
    for number, entry in enumerate(reader.manifest.files, start=1):
        try:
            reference_id, edition = _governed(entry, rows)
            pages, empty = _pages(reader, number, limits, pdf)
        except _Skip as exc:
            if exc.code.startswith(("reference_", "edition_")):
                reader.content(number)  # العبث يُكشف ولو في ملف لا يُفهرس
            skipped.append((number, exc.code))
            continue
        lang = entry.language or text.language(" ".join(body for _, body in pages))
        documents.append(Document(reference_id, edition, lang, entry.release, pages))
        done.append((reference_id, edition, lang, len(pages), empty))
    twice = [k for k, n in Counter(d[:3] for d in done).items() if n > 1]
    if twice:
        raise PackInvalid("مرجع بطبعته ولغته في أكثر من ملف: "
                          + "؛ ".join(f"{r} ({e}، {lang})" for r, e, lang in twice))  # fmt: skip
    if not documents:
        reasons = Counter(code for _, code in skipped)
        raise PackInvalid("لا ملف في الحزمة يصلح للفهرسة، والفهرس السابق باق: "
                          + "؛ ".join(f"{SKIPPED_AR[c]} ({n})" for c, n in reasons.items())
                          )  # fmt: skip
    return documents, Report(tuple(done), tuple(skipped))


def _rows(documents: Sequence[Document]) -> Iterator[tuple[object, ...]]:
    for d in documents:
        for page, body in d.pages:
            v = text.vectors(body)
            yield (d.reference_id, d.edition, d.language, page, body, v.heading_ar, v.heading_en,
                   v.body_ar, v.body_en)  # fmt: skip


def replace(conn: Connection, documents: Sequence[Document]) -> None:
    """بدور المالك: الفهرس الجديد كله، أو السابق كما هو."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended('mansati.library', 0))")
        cur.execute("DELETE FROM framework.library_documents")
        cur.executemany(
            "INSERT INTO framework.library_documents (reference_id, edition, language, release,"
            " page_count) VALUES (%s, %s, %s, %s, %s)",
            [(d.reference_id, d.edition, d.language, d.release, len(d.pages)) for d in documents],
        )
        cur.executemany(
            "INSERT INTO framework.library_pages (reference_id, edition, language, page, body,"
            " search) VALUES (%s, %s, %s, %s, %s,"
            " setweight(to_tsvector('arabic', %s) || to_tsvector('english', %s), 'A')"
            " || to_tsvector('arabic', %s) || to_tsvector('english', %s))",
            _rows(documents),
        )

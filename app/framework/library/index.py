"""تركيب الحزمة: فحص كل ملف، ثم استبدال الفهرس كله في معاملة واحدة (T-120، CR-005 البند 2).

- مخالفة في الحزمة نفسها (صيغة أو بصمة أو تشفير)، أو ملف غير ``client_allowed`` في ``production``:
  ``PackInvalid``، والفهرس السابق كما هو.
- ملف سليم لا يصلح للفهرسة (بلا مرجع في السجل، أو طبعة لا يعرفها، أو مصوّر بلا نص مراجَع، أو
  نص مجهّز بلا مراجعَين مختلفَين أو تغيّر بعد اعتمادهما): يُذكر برقمه وسببه ولا
  يُفهرس، ولا يوقف غيره. وحزمة لا يُفهرس منها شيء مرفوضة، فلا تمحو فهرساً قائماً.
- لا طبعة ولا مرجع يُخمَّن من اسم الملف أو نصه.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from psycopg.types.json import Jsonb

from app.framework.library import text
from app.framework.library.pack import (
    MAX_PAGE,
    TEXT_FAULTS,
    PackFile,
    PackInvalid,
    PackLimits,
    PackReader,
    at_pages,
)
from app.framework.registry import Registry, default_registry
from app.integration.api import FileRejected, ImportLimits, pdf_page_texts
from app.shared.crypto import ENVIRONMENTS
from app.shared.tenancy import Connection

PRODUCTION = "production"
OPEN_ENVIRONMENTS = ENVIRONMENTS - {PRODUCTION}
CLIENT = "client_allowed"
EXTRACTED, NEEDS_TEXT = "extracted", "needs_reviewed_text"
SKIPPED_AR = {
    "reference_missing": "بلا معرّف مرجع",
    "reference_unknown": "معرّف المرجع ليس في السجل",
    "reference_internal": "مرجع يخص مستأجره، فلا يدخل المكتبة المشتركة",
    "edition_missing": "بلا طبعة",
    "edition_unknown": "الطبعة ليست من طبعات المرجع في السجل",
    NEEDS_TEXT: "يحتاج نصاً مراجَعاً: صفحات مصوّرة أو طبقة نصها تالفة",
    **TEXT_FAULTS,
    "text_page_unknown": "في النص المجهّز صفحة ليست في الملف الأصلي",
    "text_empty": "نصه المجهّز بلا صفحة مقروءة",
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
    reviews: Sequence[Mapping[str, str]]
    """مراجعو النص المعتمد، ومصدر كل صفحة معها: للمشغّل، ولا يظهران في نتيجة بحث."""
    pages: Sequence[tuple[int, str, str]] = field(repr=False)


@dataclass(frozen=True)
class Indexed:
    reference_id: str
    edition: str
    language: str
    pages: int
    left_out: tuple[int, ...]
    """صفحات فارغة أو شبه فارغة، أو ليست في النص المجهّز: لا تُفهرس وتُذكر بأرقامها."""
    approved: int
    """كم صفحة منها من نص معتمد."""


@dataclass(frozen=True)
class Report:
    documents: tuple[Indexed, ...]
    skipped: tuple[tuple[int, str], ...]
    """(رقم الملف في البيان، رمز السبب)."""
    faulty: Mapping[int, tuple[int, ...]] = field(default_factory=dict)
    """الصفحات التي سببت الرفض، برقم الملف في البيان."""

    def reason_ar(self, number: int, code: str) -> str:
        if number in self.faulty:
            return at_pages(SKIPPED_AR[code], self.faulty[number])
        return SKIPPED_AR[code]


class _Skip(Exception):  # noqa: N818 - سبب لا خطأ
    def __init__(self, code: str, pages: tuple[int, ...] = ()) -> None:
        super().__init__(code)
        self.code, self.pages = code, pages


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


Page = tuple[int, str, str]
"""(الرقم، النص، المصدر): ``extracted`` من طبقة نص الملف، أو مصدر النص المعتمد."""


@dataclass(frozen=True)
class _Text:
    pages: list[Page]
    left_out: tuple[int, ...]
    reviews: list[dict[str, str]]


def _extracted(
    data: bytes, limits: PackLimits, pdf: ImportLimits, approved: set[int]
) -> list[Page]:
    """صفحات الملف التي لا يغطيها نص معتمد، وكلها سليمة، أو رفض بأرقام التالف منها."""
    try:
        raw = list(enumerate(pdf_page_texts(data, pdf), start=1))
    except FileRejected as exc:
        raise _Skip(exc.code) from None
    if approved and max(approved) > len(raw):
        raise _Skip("text_page_unknown")
    rest = [(n, body, EXTRACTED) for n, body in raw if n not in approved]
    bad = tuple(n for n, body, _ in rest if text.damaged(
        body, limits.max_single_letter_share, limits.min_arabic_words))  # fmt: skip
    if bad:
        raise _Skip(NEEDS_TEXT, bad)
    return rest


def _pages(reader: PackReader, number: int, limits: PackLimits, pdf: ImportLimits) -> _Text:
    data = reader.content(number)  # يُفحص الملف ولو كان نصه مجهزاً
    entry = reader.manifest.files[number - 1]
    raw: list[Page] = []
    reviews: list[dict[str, str]] = []
    whole = False
    if entry.text_object is not None:  # المعتمد هو المرجع: لا مراجعة ثانية ولا استخراج لصفحاته
        approved = reader.text_pages(number)
        fault = approved.fault(entry.sha256)
        if fault is not None:
            raise _Skip(fault, approved.unfinished)
        raw = [(p.page, p.text, str(approved.source)) for p in approved.pages]
        reviews = [r.model_dump() for r in approved.reviews]
        whole = approved.covers == "all"
    if not whole:
        raw = sorted(raw + _extracted(data, limits, pdf, {n for n, _, _ in raw}))
    cleaned = [(n, text.clean(body), source) for n, body, source in raw]
    kept = [p for p in cleaned if text.useful_chars(p[1]) >= limits.min_page_chars]
    left = tuple(sorted(set(range(1, raw[-1][0] + 1)) - {p[0] for p in kept})) if raw else ()
    if not whole and len(kept) < max(1, len(raw) * limits.min_text_share):
        raise _Skip(NEEDS_TEXT, left)
    if not kept:
        raise _Skip("text_empty")
    if text.reversed_arabic(" ".join(body for _, body, _ in kept)):
        raise _Skip("text_reversed")
    if kept[-1][0] > MAX_PAGE:
        raise _Skip("page_limits")
    if any(len(body) > limits.max_page_chars for _, body, _ in kept):
        raise _Skip("page_too_long")
    return _Text(kept, left, reviews)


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
    faulty: dict[int, tuple[int, ...]] = {}
    skipped, done = [], []
    for number, entry in enumerate(reader.manifest.files, start=1):
        try:
            reference_id, edition = _governed(entry, rows)
            found = _pages(reader, number, limits, pdf)
        except _Skip as exc:
            if exc.code.startswith(("reference_", "edition_")):
                reader.content(number)  # العبث يُكشف ولو في ملف لا يُفهرس
            skipped.append((number, exc.code))
            if exc.pages:
                faulty[number] = exc.pages
            continue
        lang = entry.language or text.language(" ".join(body for _, body, _ in found.pages))
        documents.append(Document(reference_id, edition, lang, entry.release,
                                  found.reviews, found.pages))  # fmt: skip
        done.append(Indexed(reference_id, edition, lang, len(found.pages), found.left_out,
                            sum(p[2] != EXTRACTED for p in found.pages)))  # fmt: skip
    keys = Counter((d.reference_id, d.edition, d.language) for d in done)
    twice = [k for k, n in keys.items() if n > 1]
    if twice:
        raise PackInvalid("مرجع بطبعته ولغته في أكثر من ملف: "
                          + "؛ ".join(f"{r} ({e}، {lang})" for r, e, lang in twice))  # fmt: skip
    report = Report(tuple(done), tuple(skipped), faulty)
    if not documents:
        reasons = Counter(report.reason_ar(n, code) for n, code in skipped)
        raise PackInvalid("لا ملف في الحزمة يصلح للفهرسة، والفهرس السابق باق: "
                          + "؛ ".join(f"{r} ({n})" for r, n in reasons.items()))  # fmt: skip
    return documents, report


def _rows(documents: Sequence[Document]) -> Iterator[tuple[object, ...]]:
    for d in documents:
        for page, body, source in d.pages:
            v = text.vectors(body)
            yield (d.reference_id, d.edition, d.language, page, body, source,
                   v.heading_ar, v.heading_en, v.body_ar, v.body_en)  # fmt: skip


def replace(conn: Connection, documents: Sequence[Document]) -> None:
    """بدور المالك: الفهرس الجديد كله، أو السابق كما هو."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended('mansati.library', 0))")
        cur.execute("DELETE FROM framework.library_documents")
        cur.executemany(
            "INSERT INTO framework.library_documents (reference_id, edition, language, release,"
            " text_reviews, page_count) VALUES (%s, %s, %s, %s, %s, %s)",
            [
                (
                    d.reference_id,
                    d.edition,
                    d.language,
                    d.release,
                    Jsonb(list(d.reviews)),
                    len(d.pages),
                )
                for d in documents
            ],
        )
        cur.executemany(
            "INSERT INTO framework.library_pages (reference_id, edition, language, page, body,"
            " text_source, search) VALUES (%s, %s, %s, %s, %s, %s,"
            " setweight(to_tsvector('arabic', %s) || to_tsvector('english', %s), 'A')"
            " || to_tsvector('arabic', %s) || to_tsvector('english', %s))",
            _rows(documents),
        )

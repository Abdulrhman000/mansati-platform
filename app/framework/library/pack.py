"""حزمة ``mansati-library/1`` المشفرة: قراءة وبناء (T-120، CR-005؛ DS-11.R011).

``manifest.bin`` و ``objects/<object>.bin``، كلٌّ ``nonce(12) || AES-256-GCM`` ببيان مرتبط
``mansati-library/1|manifest`` أو ``mansati-library/1|<object>``. ومعرّف الكائن أول 32 خانة من
HMAC-SHA256 لمحتواه بالمفتاح نفسه، فلا يكشف الاسم شيئاً عن الملف.

القراءة بفشل مغلق: حقل غير معروف، أو حجم أو عدد فوق الحد، أو معرّف غير آمن للمسار، أو بصمة لا تطابق،
أو حالة ``release`` غير معروفة ← ``PackInvalid`` ولا يُقرأ ما بعدها. **الرسائل بلا اسم ملف ولا نص:**
يُذكر الملف برقمه في البيان.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from app.framework.library import text
from app.framework.registry import Edition, ReferenceId
from app.integration.api import FileRejected, ImportLimits, pdf_page_texts
from app.shared.config import Setting, load_defaults
from app.shared.crypto import KEY_BYTES, NONCE_BYTES, CryptoError, seal, unseal

FORMAT = "mansati-library/1"
MANIFEST = "manifest"
OVERHEAD = NONCE_BYTES + 16
MAX_PAGE = 9999
Release = Literal["owner_test_only", "unreviewed", "client_allowed"]
Language = Literal["ar", "en"]
ObjectId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
MIN_REVIEWERS = 2
TEXT_FAULTS = {
    "text_unreviewed": "نص مجهّز بلا مصدره أو مُعِدّه أو بلا مراجعَين مختلفَين",
    "text_self_reviewed": "مُعِدّ النص بين مراجعيه",
    "text_changed": "النص المجهّز لا يطابق البصمة التي اعتمدها المراجعون",
    "file_changed": "الملف الأصلي ليس الملف الذي روجع النص عليه",
    "text_unfinished": "نص لم يكتمل، فيه [غير مقروء]",
}


def fault_ar(code: str, pages: Sequence[int] = ()) -> str:
    """السبب، وأرقام صفحاته إن كان له صفحات؛ بلا نص."""
    return at_pages(TEXT_FAULTS[code], pages)


def at_pages(reason: str, pages: Sequence[int]) -> str:
    return reason + (f" في الصفحات: {ranges(pages)}" if pages else "")


def ranges(pages: Sequence[int]) -> str:
    """``1-3، 7`` بدل سرد كل صفحة."""
    runs: list[list[int]] = []
    for n in pages:
        if runs and runs[-1][1] == n - 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return "، ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _real_day(value: str) -> str:
    date.fromisoformat(value)
    return value


Day = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
                AfterValidator(_real_day)]  # fmt: skip
PersonId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]{0,59}$")]
Name = Annotated[str, StringConstraints(min_length=1, max_length=500)]
_KEY = re.compile(r"\A[0-9a-fA-F]{64}\Z")


class PackInvalid(ValueError):
    """حزمة أو مفتاح أو خريطة مخالفة: لا يُستعمل منها شيء."""


@dataclass(frozen=True)
class PackLimits:
    max_files: int
    max_object_bytes: int
    max_page_chars: int
    min_page_chars: int
    min_text_share: float
    max_single_letter_share: float
    min_arabic_words: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> PackLimits:
        s = load_defaults() if settings is None else settings
        return cls(int(s["library.pack.max_files"].value),
                   int(s["library.pack.max_object_bytes"].value),
                   int(s["library.page.max_chars"].value),
                   int(s["library.page.min_chars"].value),
                   float(s["library.page.min_text_share"].value),
                   float(s["library.page.max_single_letter_share"].value),
                   int(s["library.page.min_arabic_words"].value))  # fmt: skip


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class PackFile(_Closed):
    object: ObjectId
    names: Annotated[list[Name], Field(min_length=1, max_length=50)] = Field(repr=False)
    sha256: Sha256
    bytes: Annotated[int, Field(ge=1)]
    release: Release
    reference_id: ReferenceId | None = None
    edition: Edition | None = None
    language: Language | None = None
    text_object: ObjectId | None = None
    """نص صفحات مقروء ومراجَع مسبقاً، بدل استخراجه من ملف مصوّر."""


class Manifest(_Closed):
    format: Literal["mansati-library/1"]
    packed_on: Day
    files: Annotated[list[PackFile], Field(min_length=1)]

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        if len({f.object for f in self.files}) != len(self.files):
            raise ValueError("ملف مكرر")
        return self


class TextPage(_Closed):
    page: Annotated[int, Field(ge=1, le=MAX_PAGE)]
    text: str = Field(repr=False)


def pages_sha256(pages: Sequence[tuple[int, str]]) -> str:
    """بصمة النص الذي اعتمده المراجعون: SHA-256 لـ JSON بترميز UTF-8 بلا مسافات، قائمة
    ``{"page":n,"text":"..."}`` بترتيب الصفحات، والنص كما هو في الملف بلا تطبيع."""
    rows = [{"page": n, "text": body} for n, body in pages]
    raw = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8", "surrogatepass")).hexdigest()


class Review(_Closed):
    """مراجع قابل النص بأصل الصفحة. المعرّف بصيغة واحدة، فلا يُعد الشخص اثنين باختلاف حرف."""

    reviewer: PersonId
    date: Day


class TextPages(_Closed):
    """النص المعتمد لملف مصوّر. يُراجع مرة واحدة، ثم هو مرجع البحث لذلك الملف في كل تركيب.
    حقول الاعتماد اختيارية هنا ليُذكر نقصها سبباً، ولا يُقبل نص بدونها (``fault``)."""

    pages: Annotated[list[TextPage], Field(min_length=1, max_length=MAX_PAGE)]
    covers: Literal["all", "listed"] = "all"
    """``listed``: يحل النص محل صفحاته وحدها، والباقي يُستخرج من الملف."""
    source: Literal["ocr", "transcribed"] | None = None
    prepared_by: PersonId | None = None
    reviews: Annotated[list[Review], Field(max_length=20)] = []
    text_sha256: Sha256 | None = None
    file_sha256: Sha256 | None = None
    """بصمة الملف الأصلي الذي روجع النص عليه."""

    @property
    def unfinished(self) -> tuple[int, ...]:
        return tuple(p.page for p in self.pages if text.unfinished(p.text))

    def fault(self, file_sha256: str) -> str | None:
        """سبب رفض النص، أو ``None`` لنص اعتمده مراجعان مختلفان ولم يتغير هو ولا ملفه."""
        if self.unfinished:
            return "text_unfinished"
        reviewers = {r.reviewer for r in self.reviews}
        if None in (self.source, self.prepared_by) or len(reviewers) < MIN_REVIEWERS:
            return "text_unreviewed"
        if self.prepared_by in reviewers:
            return "text_self_reviewed"
        if self.text_sha256 != pages_sha256([(p.page, p.text) for p in self.pages]):
            return "text_changed"
        return None if self.file_sha256 == file_sha256 else "file_changed"

    @model_validator(mode="after")
    def _ascending(self) -> Self:
        numbers = [p.page for p in self.pages]
        if numbers != sorted(set(numbers)):
            raise ValueError("صفحات مكررة أو غير مرتبة")
        return self


class MappingFile(_Closed):
    """سطر في خريطة أمر ``pack``: مسار نسبي داخل المجلد وحالته وما يربطه بسجل المراجع."""

    path: Name
    release: Release
    reference_id: ReferenceId | None = None
    edition: Edition | None = None
    language: Language | None = None
    text: Name | None = None


class PackMapping(_Closed):
    files: Annotated[list[MappingFile], Field(min_length=1)]


def _checked[M: BaseModel](model: type[M], data: bytes, what: str) -> M:
    """خطأ التحقق يحمل المدخل نفسه، فلا يُذكر منه إلا موضعه ونوعه، ولا يُربط سبباً."""
    try:
        return model.model_validate(json.loads(data))
    except ValidationError as exc:
        first = exc.errors(include_input=False, include_url=False, include_context=False)[0]
        place = ".".join(str(p) for p in first["loc"] if isinstance(p, int) or p in _FIELDS)
        raise PackInvalid(f"{what} مخالف للصيغة عند {place or 'الجذر'} ({first['type']})") from None
    except (ValueError, RecursionError):
        raise PackInvalid(f"{what} ليس JSON صالحاً") from None


_FIELDS = {n for m in (PackFile, Manifest, TextPage, TextPages, Review, MappingFile, PackMapping)
           for n in m.model_fields}  # fmt: skip


def read_key(path: Path) -> bytes:
    """مفتاح المكتبة من ملفه: 64 خانة ست عشرية. لا يُذكر المحتوى ولا المسار."""
    try:
        line = path.read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        raise PackInvalid("تعذرت قراءة ملف مفتاح المكتبة") from None
    if _KEY.match(line) is None:
        raise PackInvalid("ملف مفتاح المكتبة ليس 64 خانة ست عشرية")
    key = bytes.fromhex(line)
    assert len(key) == KEY_BYTES  # noqa: S101 - 64 خانة
    return key


def object_id(key: bytes, data: bytes) -> str:
    return hmac.new(key, data, hashlib.sha256).hexdigest()[:32]


def _aad(ident: str) -> bytes:
    return f"{FORMAT}|{ident}".encode()


class PackReader:
    """حزمة مفتوحة: البيان متحقق منه عند الإنشاء، وكل كائن عند قراءته."""

    def __init__(self, root: Path, key: bytes, limits: PackLimits) -> None:
        self._root, self._key, self._limits = root, key, limits
        doc = self._open(root / "manifest.bin", MANIFEST, "بيان الحزمة")
        self.manifest = _checked(Manifest, doc, "بيان الحزمة")
        if len(self.manifest.files) > limits.max_files:
            raise PackInvalid(f"ملفات الحزمة أكثر من الحد {limits.max_files}")

    def content(self, number: int) -> bytes:
        """محتوى الملف رقم ``number`` (من 1) بعد مطابقة حجمه وبصمته ومعرّفه."""
        entry = self.manifest.files[number - 1]
        data = self._object(entry.object, f"الملف رقم {number}")
        if len(data) != entry.bytes or hashlib.sha256(data).hexdigest() != entry.sha256:
            raise PackInvalid(f"الملف رقم {number} لا يطابق حجمه أو بصمته في البيان")
        return data

    def text_pages(self, number: int) -> TextPages:
        ident = self.manifest.files[number - 1].text_object
        if ident is None:
            raise PackInvalid(f"الملف رقم {number} بلا نص مجهّز")
        what = f"نص الملف رقم {number}"
        return _checked(TextPages, self._object(ident, what), what)

    def _object(self, ident: str, what: str) -> bytes:
        data = self._open(self._root / "objects" / f"{ident}.bin", ident, what)
        if not hmac.compare_digest(object_id(self._key, data), ident):
            raise PackInvalid(f"{what} لا يطابق معرّفه")
        return data

    def _open(self, path: Path, ident: str, what: str) -> bytes:
        try:
            with path.open("rb") as handle:  # حد القراءة نفسه لا الحجم المعلن
                blob = handle.read(self._limits.max_object_bytes + OVERHEAD + 1)
        except OSError:
            raise PackInvalid(f"{what} غير موجود في الحزمة أو لا يُقرأ") from None
        if not OVERHEAD < len(blob) <= self._limits.max_object_bytes + OVERHEAD:
            raise PackInvalid(f"حجم {what} خارج الحدود")
        try:
            return unseal(self._key, blob, _aad(ident))
        except CryptoError:
            raise PackInvalid(f"تعذر فتح {what}: المفتاح ليس مفتاحها أو أنها عُدّلت") from None


# --- البناء ---


def _source(folder: Path, relative: str, number: int, limit: int) -> bytes:
    what = f"السطر رقم {number} في الخريطة"
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or "\\" in relative or ":" in relative:
        raise PackInvalid(f"{what}: مسار غير نسبي أو خارج المجلد")
    try:
        path = (folder / pure).resolve(strict=True)
        if not path.is_relative_to(folder.resolve(strict=True)) or not path.is_file():
            raise PackInvalid(f"{what}: مسار خارج المجلد أو ليس ملفاً")
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
    except OSError:
        raise PackInvalid(f"{what}: الملف غير موجود أو لا يُقرأ") from None
    if not 0 < len(data) <= limit:
        raise PackInvalid(f"{what}: ملف فارغ أو أكبر من الحد")
    return data


def _approved(raw: bytes, data: bytes, number: int) -> bool:
    """اعتماد النص مرة واحدة: مراجعان وبصمتان وصفحات من الملف الأصلي. ``False``: الأصل صورة أو فوق
    حد فتح PDF، فلم تُقارن أرقام الصفحات به."""
    found = _checked(TextPages, raw, f"نص السطر رقم {number}")
    fault = found.fault(hashlib.sha256(data).hexdigest())
    if fault is not None:
        raise PackInvalid(f"السطر رقم {number}: {fault_ar(fault, found.unfinished)}")
    try:
        count = len(pdf_page_texts(data, ImportLimits.from_defaults()))
    except FileRejected:
        if found.covers == "listed":  # باقي الصفحات لا يأتي إلا من الملف نفسه
            raise PackInvalid(f"السطر رقم {number}: نص جزئي لملف ليس PDF يُفتح") from None
        return False
    beyond = [p.page for p in found.pages if p.page > count]
    if beyond:
        raise PackInvalid(f"السطر رقم {number}: صفحات ليست في الملف الأصلي: {ranges(beyond)}")
    return True


@dataclass(frozen=True)
class Packed:
    manifest: Manifest
    unchecked: tuple[int, ...]
    """سطور في الخريطة لم تُقارن أرقام صفحات نصها بالملف الأصلي."""


def _write(out: Path, key: bytes, data: bytes) -> str:
    ident = object_id(key, data)
    (out / "objects" / f"{ident}.bin").write_bytes(seal(key, data, _aad(ident)))
    return ident


def build(
    folder: Path, mapping: bytes, out: Path, key: bytes, limits: PackLimits, packed_on: date
) -> Packed:
    """يبني حزمة في ``out`` (مجلد غير موجود أو فارغ). ملف مكرر المحتوى يُحزم مرة بأسمائه، وتكراره
    ببيانات مختلفة خطأ."""
    rows = _checked(PackMapping, mapping, "ملف الخريطة").files
    if len(rows) > limits.max_files:
        raise PackInvalid(f"ملفات الخريطة أكثر من الحد {limits.max_files}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise PackInvalid("مجلد الحزمة الناتجة موجود وغير فارغ")
    prepared: dict[str, dict[str, Any]] = {}
    texts: dict[str, bytes] = {}
    unchecked: list[int] = []
    for number, row in enumerate(rows, start=1):  # كل الفحص قبل أول كتابة
        data = _source(folder, row.path, number, limits.max_object_bytes)
        entry: dict[str, Any] = {
            "object": object_id(key, data), "names": [PurePosixPath(row.path).name],
            "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
            **row.model_dump(include={"release", "reference_id", "edition", "language"},
                             exclude_none=True),
        }  # fmt: skip
        if row.text is not None:
            raw = _source(folder, row.text, number, limits.max_object_bytes)
            if not _approved(raw, data, number):
                unchecked.append(number)
            entry["text_object"] = object_id(key, raw)
            texts[entry["text_object"]] = raw
        same = prepared.setdefault(entry["object"], entry)
        if same is not entry:
            if {**same, "names": None} != {**entry, "names": None}:
                raise PackInvalid(f"السطر رقم {number}: الملف نفسه ورد قبله ببيانات مختلفة")
            same["names"] = list(dict.fromkeys([*same["names"], *entry["names"]]))
    (out / "objects").mkdir(parents=True, exist_ok=True)
    for number, row in enumerate(rows, start=1):
        ident = _write(out, key, _source(folder, row.path, number, limits.max_object_bytes))
        if ident not in prepared:
            raise PackInvalid(f"السطر رقم {number}: تغيّر الملف أثناء الحزم")
    for raw in texts.values():
        _write(out, key, raw)
    doc = {"format": FORMAT, "packed_on": packed_on.isoformat(), "files": list(prepared.values())}
    body = json.dumps(doc, ensure_ascii=False).encode()
    manifest = _checked(Manifest, body, "بيان الحزمة")
    (out / "manifest.bin").write_bytes(seal(key, body, _aad(MANIFEST)))
    return Packed(manifest, tuple(unchecked))


def text_fingerprint(data: bytes) -> str:
    """بصمة ملف نص مجهّز، ليعتمدها مراجعوه ويكتبوها فيه."""
    found = _checked(TextPages, data, "ملف النص")
    return pages_sha256([(p.page, p.text) for p in found.pages])


def unlisted(folder: Path, mapping: bytes) -> int:
    """عدد ملفات المجلد التي لا تذكرها الخريطة، فلا تُنسى بصمت."""
    rows = _checked(PackMapping, mapping, "ملف الخريطة").files
    listed = {PurePosixPath(p) for r in rows for p in (r.path, r.text) if p is not None}
    present = {PurePosixPath(p.relative_to(folder).as_posix())
               for p in folder.rglob("*") if p.is_file()}  # fmt: skip
    return len(present - listed)

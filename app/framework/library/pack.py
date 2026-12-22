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
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from app.framework.registry import Edition, ReferenceId
from app.shared.config import Setting, load_defaults
from app.shared.crypto import KEY_BYTES, NONCE_BYTES, CryptoError, seal, unseal

FORMAT = "mansati-library/1"
MANIFEST = "manifest"
OVERHEAD = NONCE_BYTES + 16
MAX_PAGE = 9999
Release = Literal["owner_test_only", "unreviewed", "client_allowed"]
Language = Literal["ar", "en"]
ObjectId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Name = Annotated[str, StringConstraints(min_length=1, max_length=500)]
_KEY = re.compile(r"\A[0-9a-fA-F]{64}\Z")


class PackInvalid(ValueError):
    """حزمة أو مفتاح أو خريطة مخالفة: لا يُستعمل منها شيء."""


@dataclass(frozen=True)
class PackLimits:
    max_files: int
    max_object_bytes: int
    max_page_chars: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> PackLimits:
        s = load_defaults() if settings is None else settings
        return cls(int(s["library.pack.max_files"].value),
                   int(s["library.pack.max_object_bytes"].value),
                   int(s["library.page.max_chars"].value))  # fmt: skip


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class PackFile(_Closed):
    object: ObjectId
    names: Annotated[list[Name], Field(min_length=1, max_length=50)] = Field(repr=False)
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    bytes: Annotated[int, Field(ge=1)]
    release: Release
    reference_id: ReferenceId | None = None
    edition: Edition | None = None
    language: Language | None = None
    text_object: ObjectId | None = None
    """نص صفحات مقروء ومراجَع مسبقاً، بدل استخراجه من ملف مصوّر."""


class Manifest(_Closed):
    format: Literal["mansati-library/1"]
    packed_on: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
    files: Annotated[list[PackFile], Field(min_length=1)]

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        date.fromisoformat(self.packed_on)
        if len({f.object for f in self.files}) != len(self.files):
            raise ValueError("ملف مكرر")
        return self


class TextPage(_Closed):
    page: Annotated[int, Field(ge=1, le=MAX_PAGE)]
    text: str = Field(repr=False)


class TextPages(_Closed):
    pages: Annotated[list[TextPage], Field(min_length=1, max_length=MAX_PAGE)]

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


_FIELDS = {n for m in (PackFile, Manifest, TextPage, TextPages, MappingFile, PackMapping)
           for n in m.model_fields}  # fmt: skip


def read_key(path: Path) -> bytes:
    """مفتاح المكتبة من ملفه: 64 خانة ست عشرية. لا يُذكر المحتوى ولا المسار."""
    try:
        text = path.read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        raise PackInvalid("تعذرت قراءة ملف مفتاح المكتبة") from None
    if _KEY.match(text) is None:
        raise PackInvalid("ملف مفتاح المكتبة ليس 64 خانة ست عشرية")
    key = bytes.fromhex(text)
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

    def text_pages(self, number: int) -> list[tuple[int, str]]:
        ident = self.manifest.files[number - 1].text_object
        if ident is None:
            raise PackInvalid(f"الملف رقم {number} بلا نص مجهّز")
        what = f"نص الملف رقم {number}"
        found = _checked(TextPages, self._object(ident, what), what)
        return [(p.page, p.text) for p in found.pages]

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


def _write(out: Path, key: bytes, data: bytes) -> str:
    ident = object_id(key, data)
    (out / "objects" / f"{ident}.bin").write_bytes(seal(key, data, _aad(ident)))
    return ident


def build(
    folder: Path, mapping: bytes, out: Path, key: bytes, limits: PackLimits, packed_on: date
) -> Manifest:
    """يبني حزمة في ``out`` (مجلد غير موجود أو فارغ). ملف مكرر المحتوى يُحزم مرة بأسمائه، وتكراره
    ببيانات مختلفة خطأ."""
    rows = _checked(PackMapping, mapping, "ملف الخريطة").files
    if len(rows) > limits.max_files:
        raise PackInvalid(f"ملفات الخريطة أكثر من الحد {limits.max_files}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise PackInvalid("مجلد الحزمة الناتجة موجود وغير فارغ")
    prepared: dict[str, dict[str, Any]] = {}
    texts: dict[str, bytes] = {}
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
            _checked(TextPages, raw, f"نص السطر رقم {number}")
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
    return manifest


def unlisted(folder: Path, mapping: bytes) -> int:
    """عدد ملفات المجلد التي لا تذكرها الخريطة، فلا تُنسى بصمت."""
    rows = _checked(PackMapping, mapping, "ملف الخريطة").files
    listed = {PurePosixPath(p) for r in rows for p in (r.path, r.text) if p is not None}
    present = {PurePosixPath(p.relative_to(folder).as_posix())
               for p in folder.rglob("*") if p.is_file()}  # fmt: skip
    return len(present - listed)

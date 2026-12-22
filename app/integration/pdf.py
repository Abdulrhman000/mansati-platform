"""البيانات الوصفية الحتمية لـ PDF بـ ``pypdf`` (C19، T-016-cont؛ DS-07.R011، DS-11.R007، CR-002).

من البايتات في الذاكرة: إصدار الصيغة من الترويسة، وعدد الصفحات من شجرة الصفحات، وخصائص قاموس
``/Info``: العنوان، والمؤلف ``/Author`` في الحقل ``creator`` (يقابل ``dc:creator`` في OOXML وفي ربط
XMP بالمواصفة ISO 32000؛ أما ``/Creator`` في PDF فاسم البرنامج المنشئ ولا يُقرأ)، وتاريخا الإنشاء
والتعديل بصيغة ISO 8601. تاريخ بلا منطقة ← ``None`` كتاريخ EXIF (Q-172، Q-152): لا نخترع منطقة؛
وغير الصالح ``None`` كذلك.

**السجلات (Q-174):** مسجّل ``pypdf`` بعتبة ERROR (``safety.quiet_parser_loggers``): تحذيراته عن بنية
ملف غير موثوق (وقد تحمل مقتطفاً منه) لا تصل إلى سجلات التطبيق عند INFO أو WARNING.

**ما لا يُفعل أبداً:** لا فك تشفير: PDF المشفر يُرفض بـ ``encrypted`` قبل أي محاولة، ولو بكلمة مرور
فارغة (``_Reader`` يستبدل معالج التشفير في pypdf). ولا تنفيذ JavaScript، ولا جلب موارد خارجية،
ولا استخراج ملفات مضمّنة، ولا فك محتوى الصفحات أو الصور: لا يُستدعى من pypdf إلا القراءة البنيوية.
**الاستثناء الوحيد** ``page_texts`` (T-120، CR-005): نص صفحات أدلة مكتبة المراجع في أمر المشغّل، بعد
التحقق من سلامة الحزمة المشفرة، وبالحدود نفسها. لا مسار من ملف رفعه مستخدم إليها.

**الحدود:** الحجم يُفحص قبل المحلل (``file_import``). وأثناءه إعداد pypdf لهذا الاستدعاء وحده
(``apply_configuration``، متغير سياق لا حالة عامة): سقف ما بعد فك الضغط لكل مرشح (Flate و LZW
و RunLength و JBIG2 و Brotli) هو ``max_uncompressed_bytes`` أو حد pypdf أيهما أصغر، ومدخلات شجرة
الصفحات بحد ``max_pdf_pages``، و ``jbig2dec`` (برنامج خارجي) معطّل. شجرة الصفحات تُمشى في pypdf 7
بمكدس صريح بعمق محدود (100)، لا بالاستدعاء الذاتي. العدد المعلن ``/Count`` يُفحص قبل مشي الشجرة،
والعدد الفعلي بعده. حد من حدود pypdf ← ``pdf_limits``، وأي خطأ آخر من المكتبة ← ``malformed``.
"""

from __future__ import annotations

import io
import logging
import re
from typing import Any

from pypdf import PdfReader, apply_configuration, get_configuration
from pypdf.errors import LimitReachedError
from pypdf.generic import DictionaryObject

from app.integration.pdf_lines import page_text
from app.integration.port import FileRejected, ImportLimits
from app.integration.safety import quiet_parser_loggers

quiet_parser_loggers()

_LEAD = rb"\A[ \t\r\n\f\v]{0,16}"
"""فراغ ASCII قبل التوقيع، بحد ثابت: ملفات رسمية حقيقية تبدأ بسطر زائد. وأي بايت آخر قبله يُرفض."""
_HEADER = re.compile(_LEAD + rb"%PDF-")
_VERSION = re.compile(_LEAD + rb"%PDF-(\d\.\d)")
_MAX_TEXT = 300
_DECOMPRESSION_CAPS = (
    "maximum_declared_stream_length",
    "array_based_stream_maximum_output_length",
    "zlib_maximum_output_length",
    "lzw_maximum_output_length",
    "run_length_maximum_output_length",
    "jbig2_maximum_output_length",
    "brotli_maximum_output_length",
)


class _Encrypted(Exception):  # noqa: N818 - إشارة داخلية لا خطأ
    """قاموس ``/Encrypt`` في المقطورة: يُرفع قبل أي اشتقاق مفتاح."""


class _Reader(PdfReader):
    def _handle_encryption(self, password: str | bytes | None) -> None:
        raise _Encrypted


def is_pdf(data: bytes) -> bool:
    return _HEADER.match(data) is not None


def _overwrites(limits: ImportLimits) -> dict[str, Any]:
    base = get_configuration()
    caps = {name: min(getattr(base, name), limits.max_uncompressed_bytes)
            for name in _DECOMPRESSION_CAPS}  # fmt: skip
    entries = min(base.page_tree_maximum_entries, 2 * limits.max_pdf_pages)
    return caps | {"page_tree_maximum_entries": entries, "jbig2dec_binary": None}


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(value.replace("\x00", "").split())[:_MAX_TEXT] or None


def _date(read: Any) -> str | None:
    try:
        moment = read()
    except ValueError:
        return None
    if moment is None or moment.tzinfo is None:  # بلا منطقة (Q-172)
        return None
    return str(moment.isoformat())


def _pages(reader: PdfReader, limits: ImportLimits) -> int:
    tree = reader.root_object.get("/Pages")
    tree = None if tree is None else tree.get_object()
    declared = tree.get("/Count") if isinstance(tree, DictionaryObject) else None
    if isinstance(declared, int) and declared > limits.max_pdf_pages:
        raise FileRejected("page_limits")
    count = len(reader.pages)
    if count > limits.max_pdf_pages:
        raise FileRejected("page_limits")
    return count


def _read(data: bytes, limits: ImportLimits) -> dict[str, Any]:
    with apply_configuration(**_overwrites(limits)):
        reader = _Reader(io.BytesIO(data), strict=False)
        pages = _pages(reader, limits)
        info = reader.metadata
        return {
            "pages": pages,
            "title": None if info is None else _text(info.title),
            "creator": None if info is None else _text(info.author),
            "created": None if info is None else _date(lambda: info.creation_date),
            "modified": None if info is None else _date(lambda: info.modification_date),
        }


def page_texts(data: bytes, limits: ImportLimits) -> list[str]:
    """نص كل صفحة بترتيبها في الملف، وأسطرها العربية بترتيبها المنطقي (``pdf_lines``)؛ صفحة بلا
    طبقة نص ← نص فارغ. لا يُسجل خطأ من المكتبة هنا أصلاً:
    رسالتها قد تحمل مقتطفاً من نص محفوظ الحقوق."""
    if len(data) > limits.max_file_bytes:
        raise FileRejected("too_large")
    if _VERSION.match(data) is None:
        raise FileRejected("unsupported_type")
    logger = logging.getLogger("pypdf")
    level = logger.level
    logger.setLevel(logging.CRITICAL + 1)
    try:
        with apply_configuration(**_overwrites(limits)):
            reader = _Reader(io.BytesIO(data), strict=False)
            _pages(reader, limits)
            return [page_text(page) for page in reader.pages]
    except FileRejected:
        raise
    except _Encrypted:
        raise FileRejected("encrypted") from None
    except Exception as exc:  # كما في ``metadata``: رفض ثابت بلا نص الخطأ
        raise FileRejected("pdf_limits" if _limited(exc) else "malformed") from None
    finally:
        logger.setLevel(level)


def _limited(exc: BaseException | None) -> bool:
    """حد من حدود pypdf، ولو لفّته المكتبة في ``PdfReadError`` (``__cause__``)."""
    seen = 0
    while exc is not None and seen < 10:
        if isinstance(exc, LimitReachedError | RecursionError):
            return True
        exc, seen = exc.__cause__ or exc.__context__, seen + 1
    return False


def metadata(data: bytes, limits: ImportLimits) -> dict[str, Any]:
    match = _VERSION.match(data)
    if match is None:
        raise FileRejected("malformed")
    try:
        found = _read(data, limits)
    except FileRejected:
        raise
    except _Encrypted:
        raise FileRejected("encrypted") from None
    except Exception as exc:  # حد المكتبة مع ملف غير موثوق: أي خطأ فيها رفض ثابت، بلا نص الخطأ
        raise FileRejected("pdf_limits" if _limited(exc) else "malformed") from None
    return {"kind": "document", "format": "pdf", "pdf_version": match[1].decode()} | found

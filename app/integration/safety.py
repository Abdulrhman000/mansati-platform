"""قراءة آمنة لحاويات الملفات غير الموثوقة: ZIP و XML (C19، T-016؛ DS-11.R007).

**ZIP** (حزم OOXML): يُقرأ من الذاكرة لا من القرص (لا ملف مؤقت ولا فك إلى مسار). قبل قراءة أي جزء:
عدد الأجزاء، ومجموع الأحجام المعلنة بعد الفك، ونسبة الضغط لكل جزء (قنبلة الضغط)، والتشفير. والقراءة
نفسها محدودة بالحجم المعلن: ``zipfile`` لا يخرج أكثر منه ويفحص CRC عند النهاية.

**XML**: محلل expat مباشرة بلا ``xml.etree.ElementTree.parse``. أي ``<!DOCTYPE`` أو تعريف كيان يُرفض
(أجزاء OOXML لا تحمل DTD أصلاً)، فلا كيان خارجي يُحل (XXE) ولا توسع كيانات (Billion Laughs)، ولا
اتصال شبكي. وعمق العناصر محدود.
"""

from __future__ import annotations

import io
import logging
import zipfile
from xml.etree.ElementTree import Element, TreeBuilder  # noqa: S405 - البناء فقط، التحليل بـ expat
from xml.parsers import expat

from app.integration.port import FileRejected, ImportLimits

_ENCRYPTED_FLAG = 0x1
PARSER_LOGGERS = ("pypdf", "olefile")


def quiet_parser_loggers() -> None:
    """Q-174: مسجّلا المحللين الخارجيين (وما تحتهما مثل ``pypdf._reader``) بعتبة ERROR على الأقل.

    محصور في الاسمين: لا يمس الجذر ولا مسجّلاً آخر. يرفع العتبة ولا يخفضها أبداً: olefile يضبط
    مسجّله فوق CRITICAL افتراضياً فيبقى كذلك. تحذيراتهما عن بنية ملف غير موثوق قد تحمل مقتطفاً منه،
    والرفض نفسه يصل برمز ثابت (``FileRejected``) لا بنص المكتبة."""
    for name in PARSER_LOGGERS:
        logger = logging.getLogger(name)
        if logger.level < logging.ERROR:  # NOTSET (0) يرث من الجذر: يُضبط صراحة
            logger.setLevel(logging.ERROR)


class Archive:
    """أجزاء ZIP بعد التحقق من الحدود؛ ``read`` بالاسم وحده، ولا فك إلى القرص."""

    def __init__(self, data: bytes, limits: ImportLimits) -> None:
        if data.count(b"PK\x01\x02") > 4 * limits.max_archive_entries:
            # قبل أن يبني zipfile كائناً لكل مدخل. والأضعاف لتوقيعات حزم مضمّنة غير مضغوطة.
            raise FileRejected("archive_limits")
        try:
            self._zip = zipfile.ZipFile(io.BytesIO(data))
            infos = self._zip.infolist()
        except (zipfile.BadZipFile, ValueError, EOFError, NotImplementedError):
            raise FileRejected("malformed") from None
        if len(infos) > limits.max_archive_entries:
            raise FileRejected("archive_limits")
        if sum(info.file_size for info in infos) > limits.max_uncompressed_bytes:
            raise FileRejected("archive_limits")
        for info in infos:
            if info.flag_bits & _ENCRYPTED_FLAG:
                raise FileRejected("encrypted")
            if info.file_size and (
                info.compress_size == 0
                or info.file_size > info.compress_size * limits.max_compression_ratio
            ):
                raise FileRejected("archive_bomb")
        self._infos = {info.filename: info for info in infos}

    def names(self) -> list[str]:
        return sorted(self._infos)

    def __contains__(self, name: str) -> bool:
        return name in self._infos

    def read(self, name: str) -> bytes:
        info = self._infos.get(name)
        if info is None:
            raise FileRejected("malformed")
        try:
            with self._zip.open(info) as handle:
                data = handle.read(info.file_size + 1)
        except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError, ValueError):
            raise FileRejected("malformed") from None
        if len(data) != info.file_size:
            raise FileRejected("malformed")
        return data


def _forbid(*_args: object) -> int:
    raise FileRejected("xml_forbidden")


def _clark(name: str) -> str:
    """``uri local`` من expat إلى ``{uri}local`` كما في ElementTree."""
    uri, _, local = name.rpartition(" ")
    return f"{{{uri}}}{local}" if uri else local


def parse_xml(data: bytes, limits: ImportLimits) -> Element:
    builder = TreeBuilder()
    depth = 0

    def start(name: str, attrs: dict[str, str]) -> None:
        nonlocal depth
        depth += 1
        if depth > limits.max_xml_depth:
            raise FileRejected("xml_limits")
        builder.start(_clark(name), {_clark(k): v for k, v in attrs.items()})

    def end(name: str) -> None:
        nonlocal depth
        depth -= 1
        builder.end(_clark(name))

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = _forbid
    parser.EntityDeclHandler = _forbid
    parser.UnparsedEntityDeclHandler = _forbid
    parser.ExternalEntityRefHandler = _forbid
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = builder.data
    try:
        parser.Parse(data, True)
        return builder.close()
    except (expat.ExpatError, AssertionError, IndexError):
        raise FileRejected("malformed") from None

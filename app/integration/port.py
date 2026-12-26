"""منفذ الموصلات S11: واجهة الموصل وأخطاؤه وحدود مستورد الملفات (C19، T-016؛ DS-10.R026،
DS-07.R011، DS-11.R006).

**الموصل** (``Connector``) كما في السجل S11: ``kind`` و ``direction`` و ``scope`` و ``secret_ref``.
أول تنفيذ له ``file_import`` (``file_import.py``): وارد، بنطاق المستأجر، بلا سر. الموصلات الحية
(DB و OpenAPI و MCP...) في V1.2 تأتي بالواجهة نفسها، وسرها مرجع في المخزن لا نص (DS-11.R006).

**الملف غير موثوق** (DS-11.R007): كل حد من ``config/defaults.toml`` (``connectors.file_import.*``)،
وما تجاوزه يُرفض كاملاً بـ ``FileRejected`` برمز ثابت ورسالة عربية بلا محتوى الملف ولا اسمه.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Literal, Protocol

from app.shared.config import Setting, load_defaults

Direction = Literal["inbound", "outbound"]
ConnectorScope = Literal["tenant"]
SETTINGS_PREFIX = "connectors.file_import."

MESSAGES = {
    "empty": "الملف فارغ",
    "too_large": "الملف أكبر من الحد المسموح",
    "unsupported_type": "نوع الملف من محتواه غير مدعوم",
    "extension_mismatch": "امتداد اسم الملف لا يطابق نوعه الفعلي من المحتوى",
    "macro_content": "الملف يحوي وحدات ماكرو؛ احفظه بصيغة بلا ماكرو",
    "encrypted": "الملف مشفر أو محمي بكلمة مرور",
    "archive_limits": "الملف المضغوط يتجاوز حدود عدد الأجزاء أو حجمها بعد الفك",
    "archive_bomb": "نسبة الضغط في الملف تتجاوز الحد المسموح",
    "archive_unsafe": "مداخل الملف المضغوط متراكبة، وبنيته لا تصدر عن أداة ضغط سليمة",
    "archive_method": "الملف مضغوط بطريقة لا تفكها المنصة",
    "old_office_format": "صيغة Office قديمة (DOC أو XLS أو PPT)؛ احفظه بصيغة DOCX أو XLSX أو PPTX",
    "xml_forbidden": "الملف يحوي تعريف DTD أو كيانات XML غير مسموحة",
    "xml_limits": "عمق عناصر XML يتجاوز الحد المسموح",
    "malformed": "بنية الملف تالفة أو غير مكتملة",
    "table_limits": "الجدول يتجاوز حدود الأوراق أو الصفوف أو الأعمدة أو طول الخلية",
    "page_limits": "عدد صفحات PDF يتجاوز الحد المسموح",
    "pdf_limits": "بنية PDF تتجاوز حدود المعالجة الآمنة",
}


class ConnectorError(Exception):
    """خطأ عام في منفذ الموصلات. الرسائل بلا محتوى الملف (سري)."""


class FileRejected(ConnectorError):  # noqa: N818 - رفض بقرار لا خطأ
    """ملف رُفض قبل حفظه: ``code`` ثابت من ``MESSAGES``، والرسالة عربية."""

    def __init__(self, code: str) -> None:
        super().__init__(MESSAGES[code])
        self.code = code


class ConnectorRefused(ConnectorError):  # noqa: N818 - رفض بقرار لا خطأ
    """القدرة غير مستحقة للمستأجر (C15): ``code`` سبب قرار القدرة، و ``upgrade_tier`` إن وُجدت."""

    def __init__(self, code: str, upgrade_tier: str | None = None) -> None:
        super().__init__(f"الموصل غير متاح لهذا المستأجر: {code}")
        self.code, self.upgrade_tier = code, upgrade_tier


class Connector(Protocol):
    """واجهة الموصل (S11). لا سر بنص صريح: ``secret_ref`` اسم في المخزن أو ``None``."""

    @property
    def kind(self) -> str: ...

    @property
    def direction(self) -> Direction: ...

    @property
    def scope(self) -> ConnectorScope: ...

    @property
    def secret_ref(self) -> str | None: ...


@dataclass(frozen=True)
class ImportLimits:
    max_file_bytes: int
    max_uncompressed_bytes: int
    max_compression_ratio: int
    max_archive_entries: int
    max_nesting_depth: int
    max_attachments: int
    max_sheets: int
    max_rows: int
    max_columns: int
    max_cell_chars: int
    max_xml_depth: int
    max_pdf_pages: int

    def __post_init__(self) -> None:
        for item in fields(self):
            value = getattr(self, item.name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ConnectorError(f"حد المستورد {item.name} يجب أن يكون عدداً صحيحاً موجباً")

    @classmethod
    def from_defaults(cls, settings: dict[str, Setting] | None = None) -> ImportLimits:
        settings = load_defaults() if settings is None else settings
        try:
            values = {f.name: settings[SETTINGS_PREFIX + f.name].value for f in fields(cls)}
        except KeyError as exc:
            raise ConnectorError(f"حد المستورد غير معرّف في الإعدادات: {exc.args[0]}") from None
        return cls(**values)  # type: ignore[arg-type]

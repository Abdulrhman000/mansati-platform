"""جذور المصادر التي يسمح بها المشغّل (T-410).

ملف TOML مساره في ``MANSATI_SOURCE_ROOTS_FILE``، وبلا هذا المتغير لا جذر مسموحاً:

    [roots.documents]
    path = "/srv/sources/documents"

المستخدم يختار الاسم ومجلداً فرعياً نسبياً. المسار المطلق لا يدخل من الواجهة، ولا يخرج في رد ولا خطأ.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path

from app.integration.port import ConnectorError

ROOTS_FILE_ENV = "MANSATI_SOURCE_ROOTS_FILE"
MAX_FOLDER_CHARS = 1000
Roots = Mapping[str, Path]
_NAME = re.compile(r"[a-z][a-z0-9_-]{0,39}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")


class SourceConfigError(ConnectorError):
    """ملف الجذور غير صالح. الرسالة باسم الجذر، لا بمساره."""


class SourceInvalid(ConnectorError):  # noqa: N818 - رفض مدخل
    """جذر ليس في القائمة، أو مجلد فرعي غير نسبي أو يخرج من جذره."""

    def __init__(self, code: str, field: str, message: str) -> None:
        super().__init__(message)
        self.code, self.field, self.message = code, field, message


def load(env: Mapping[str, str] | None = None) -> Roots:
    location = (os.environ if env is None else env).get(ROOTS_FILE_ENV, "").strip()
    if not location:
        return {}
    try:
        with Path(location).open("rb") as handle:
            document = tomllib.load(handle)
    except (OSError, ValueError):
        raise SourceConfigError(f"{ROOTS_FILE_ENV}: الملف غير موجود أو ليس TOML صالحاً") from None
    found = document.get("roots")
    if set(document) != {"roots"} or not isinstance(found, dict):
        raise SourceConfigError(f"{ROOTS_FILE_ENV}: المطلوب جداول roots.<اسم> وحدها")
    return {name: _root(name, table) for name, table in found.items()}


def _root(name: str, table: object) -> Path:
    if not _NAME.fullmatch(name):
        raise SourceConfigError("اسم الجذر حروف لاتينية صغيرة وأرقام، ويبدأ بحرف")
    value = table.get("path") if isinstance(table, dict) and set(table) == {"path"} else None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise SourceConfigError(f"الجذر {name}: المطلوب path بمسار مطلق وحده")
    path = Path(value)
    if path.parent == path or ".." in path.parts:
        raise SourceConfigError(f"الجذر {name}: لا يُسمح بقرص كامل ولا بـ ..")
    return path


def folder_parts(value: str) -> tuple[str, ...]:
    """أجزاء المجلد الفرعي؛ والفارغ هو الجذر نفسه. الفحص واحد على كل نظام: عملية الواجهة قد تعمل على
    Linux والمجلد على Windows."""
    if value == "":
        return ()
    if len(value) > MAX_FOLDER_CHARS or _CONTROL.search(value) or ":" in value:
        raise SourceInvalid("folder_not_allowed", "folder", "المجلد الفرعي يحوي محرفاً غير مسموح")
    parts = tuple(value.replace("\\", "/").removesuffix("/").split("/"))
    # المسار المطلق ومسار الشبكة يبدآن بجزء فارغ. والنقطة أو الفراغ في آخر الاسم يسقطهما Windows.
    if any(not p.strip() or p in (".", "..") or p[-1] in ". " for p in parts):
        raise SourceInvalid("folder_not_allowed", "folder",
                            "اكتب مجلداً فرعياً نسبياً داخل الجذر، بلا .. ولا مسار مطلق")  # fmt: skip
    return parts

"""وسم نص مكتبة المراجع حين يخرج إلى وكيل (T-120، CR-005 البند 5؛ CLAUDE.md §3.7).

كل مقطع يعطيه منفذ الوكيل ملفوف بهذا الوسم، وبوابة النماذج ترفع تصنيف أي طلب يحمله إلى
``confidential`` على الأقل، فلا يصل إلى محول مستضاف عام أياً كان التصنيف الذي أعلنه المستدعي.
الوسم في ``shared`` كي تقرأه البوابة (نواة) بلا استيراد من سياق الأطر.

الحد: نص نُزع وسمه كاملاً لا تعرفه البوابة. لذلك لا مسار في الكود يعيد إلى وكيل نصاً بلا وسم.
"""

from __future__ import annotations

import re
import unicodedata

OPEN, CLOSE = "[[mansati-library]]", "[[/mansati-library]]"
_NAME = r"mansati[\W_]*library"
_MARK = re.compile(rf"\[\s*\[\s*/?\s*{_NAME}|{_NAME}\s*\]\s*\]", re.IGNORECASE)


def wrap(text: str) -> str:
    """``text`` محاطاً بالوسم. قوسان متتاليان داخله يُفصلان، فلا يغلق النص وسمه ولا يزوّر وسم دليل
    (``[[EV:...]]``)."""
    inner = re.sub(r"\[(?=\[)", "[ ", text)
    return f"{OPEN}{re.sub(r'](?=])', '] ', inner)}{CLOSE}"


def carries(text: str) -> bool:
    """هل في النص أحد طرفي الوسم؟ بعد توحيد الأشكال وحذف المحارف الخفية."""
    plain = unicodedata.normalize("NFKC", text)
    if "[" not in plain and "]" not in plain:
        return False
    return _MARK.search("".join(c for c in plain if unicodedata.category(c) != "Cf")) is not None

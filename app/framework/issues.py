"""خطأ فحص الإطار برسالة عربية (C3؛ DS-03.R027)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Issue:
    """الورقة (أو الجزء) والسطر (1 = الرؤوس؛ 0 = لا سطر) والرمز الثابت والرسالة."""

    sheet: str
    line: int
    code: str
    message: str

    def as_dict(self) -> dict[str, object]:
        where = f"{self.sheet}، السطر {self.line}" if self.line else self.sheet
        return {"sheet": self.sheet, "line": self.line, "code": self.code,
                "message": f"{where}: {self.message}"}  # fmt: skip

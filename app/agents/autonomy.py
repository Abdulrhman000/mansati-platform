"""أسماء عرض مستويات الاستقلالية (CR-004 البند 8 (أ)؛ DS-09.R001، DS-09.R003).

عرض فوق المستويات القائمة بلا أثر على المحمّل ولا على بوابة النضج: ``L0`` محاكاة، و ``L1`` و ``L2``
تعاون، و ``L3`` و ``L4`` ذاتي. المستوى نفسه (``L0``..``L4``) يبقى القيمة المحفوظة والمحكوم بها.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.agents.manifest import LEVELS

MODE_AR: Mapping[str, str] = {
    "simulation": "محاكاة", "collaboration": "تعاون", "autonomous": "ذاتي",
}  # fmt: skip
_MODES = {"L0": "simulation", "L1": "collaboration", "L2": "collaboration",
          "L3": "autonomous", "L4": "autonomous"}  # fmt: skip


def autonomy_display(level: str) -> dict[str, str]:
    """``{"level", "mode", "label_ar"}``. مستوى غير معروف ← ``ValueError`` لا تخمين."""
    if level not in _MODES:
        raise ValueError(f"مستوى استقلالية غير معروف: {level}")
    mode = _MODES[level]
    return {"level": level, "mode": mode, "label_ar": MODE_AR[mode]}


def autonomy_names() -> list[dict[str, str]]:
    return [autonomy_display(level) for level in LEVELS]

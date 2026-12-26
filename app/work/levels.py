"""ما يعنيه مستوى الاستقلالية في تشغيل (T-435؛ ADR-004 «سقف الاستقلالية»، DS-09.R001).

كل خطوة تعلن أدنى مستوى تعمل به: ``L0`` تقرأ وتحسب وتعرض، و ``L1`` تقترح، و ``L2`` تجهز المخرج
كاملاً. ومنفذ الخطوات يقارن، والقاعدة معه (``migrations/0085_run_levels.sql``). ولا خطوة لأثر خارج
المنصة: لا مستوى هنا يأذن به. والمستوى المحفوظ على التشغيل لا يتغير، فلا يتسع عمله إن رُفع مستوى
الوكيل بعده.
"""

from __future__ import annotations

import re

from app.shared.contracts import load_schema

LEVELS = ("L0", "L1", "L2")
TOP = LEVELS[-1]
"""أعلى مستوى يعمل به تشغيل. ``L3`` و ``L4`` بتفويض وضوابط لم تُبن (T-456)."""
SKIPPED = "above_level"
MEANING = {
    "L0": "يعرض الوكيل حقائق من مصادرها، ولا يقترح ولا يكتب مخرجاً",
    "L1": "يقترح الوكيل، وأنت تنفذ ما تقبله بيدك",
    "L2": "يجهز الوكيل المخرج كاملاً ولا أثر له قبل أن يعتمده إنسان، ولا ترسل المنصة شيئاً إلى"
          " خارجها في هذه المرحلة",
}  # fmt: skip
_KNOWN = re.compile(r"L[0-4]")


def known(value: object) -> bool:
    """قيمة من مستويات المنصة الخمسة. غيرها لا يُقارن: ترتيب النص لا يعني شيئاً عندئذ."""
    return isinstance(value, str) and _KNOWN.fullmatch(value) is not None


def allows(level: object, needs: object) -> bool:
    """هل تعمل خطوة تحتاج ``needs`` في تشغيل مستواه ``level``؟ ما لا يُعرف منهما: لا."""
    return level in LEVELS and needs in LEVELS and str(needs) <= str(level)


def wired() -> bool:
    """هل ضُم عقد الخطوة المتروكة؟"""
    return "skipped" in load_schema("run-step")["properties"]["status"]["enum"]

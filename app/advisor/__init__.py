"""السياق 15: Advisor Runtime (docs/architecture/01-bounded-contexts.md §1).

C23 (T-115): العدستان، والمهارات المخضرمة الخمس، ورادار الفجوات، وصندوق المقترحات.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=15,
    slug="advisor",
    name="Advisor Runtime",
    pillar="pillar_2",
    components=("C23",),
)

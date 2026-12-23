"""السياق 22: Maturity & Promotion (docs/architecture/01-bounded-contexts.md §1).

C24 منذ T-208: بطاقة الأداء ودرجة النضج وبوابة الترقية.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=22,
    slug="maturity",
    name="Maturity & Promotion",
    pillar="governance",
    components=("C24",),
)

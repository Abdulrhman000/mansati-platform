"""السياق 27: Work (docs/architecture/01-bounded-contexts.md، CR-006).

المشروع والمهمة منذ T-420. لا يعرف تخصصاً بعينه: لا يستورد إلا من النواة
(``tests/unit/test_work.py`` يفرضه)، والمسارات تُسجل لديه من خارجه.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=27,
    slug="work",
    name="Work",
    pillar="kernel",
    components=("C39",),
)

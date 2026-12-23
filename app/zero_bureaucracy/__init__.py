"""السياق 16: Zero-Bureaucracy Engine (docs/architecture/01-bounded-contexts.md §16، C25).

T-201 (T-200 ZB-1): الإجراءات وخطواتها وخط الأساس المجمّد بنسخة. المسارات والقواعد في T-202.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=16,
    slug="zero_bureaucracy",
    name="Zero-Bureaucracy Engine",
    pillar="pillar_3",
    components=("C25",),
)

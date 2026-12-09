"""تعريف السياق المحدد واكتشاف وحداته.

كل سياق في ``docs/architecture/01-bounded-contexts.md`` §1 وحدة (Module) تحت ``app/``
بمخطط PostgreSQL خاص بها، ولا يقرأ سياق جداول سياق آخر.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
from dataclasses import dataclass

PILLARS = (
    "kernel",
    "pillar_1",
    "pillar_2",
    "pillar_3",
    "pillar_4",
    "pillar_5",
    "governance",
)

SHARED_PACKAGES = frozenset({"shared"})

_SLUG = re.compile(r"^[a-z][a-z0-9_]*$")
_COMPONENT = re.compile(r"^C\d{1,2}$")


class ContextDefinitionError(ValueError):
    """تعريف سياق غير صالح."""


@dataclass(frozen=True)
class ContextInfo:
    """البيانات الوصفية لسياق محدد كما في 01 §1."""

    number: int
    slug: str
    name: str
    pillar: str
    components: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.number < 1:
            raise ContextDefinitionError(f"رقم السياق يجب أن يكون موجباً: {self.number}")
        if not _SLUG.match(self.slug):
            raise ContextDefinitionError(f"اسم الوحدة غير صالح: {self.slug!r}")
        if self.pillar not in PILLARS:
            raise ContextDefinitionError(f"ركيزة غير معروفة: {self.pillar!r}")
        if not self.components:
            raise ContextDefinitionError(f"السياق {self.slug} بلا مكونات")
        for component in self.components:
            if not _COMPONENT.match(component):
                raise ContextDefinitionError(f"معرّف مكون غير صالح: {component!r}")

    @property
    def db_schema(self) -> str:
        """مخطط PostgreSQL الخاص بالسياق (اسم الوحدة نفسه)."""
        return self.slug


def discover_contexts(package: str = "app") -> list[ContextInfo]:
    """يعيد تعريفات كل السياقات تحت ``package`` مرتبة برقم السياق.

    كل حزمة فرعية غير مشتركة يجب أن تعرّف ``CONTEXT`` يطابق اسمها.
    """
    root = importlib.import_module(package)
    contexts: list[ContextInfo] = []
    for module in pkgutil.iter_modules(root.__path__):
        if not module.ispkg or module.name in SHARED_PACKAGES:
            continue
        mod = importlib.import_module(f"{package}.{module.name}")
        info = getattr(mod, "CONTEXT", None)
        if not isinstance(info, ContextInfo):
            raise ContextDefinitionError(f"الحزمة {module.name} لا تعرّف CONTEXT")
        if info.slug != module.name:
            raise ContextDefinitionError(
                f"اسم الوحدة {info.slug!r} لا يطابق اسم الحزمة {module.name!r}"
            )
        contexts.append(info)
    return sorted(contexts, key=lambda c: c.number)

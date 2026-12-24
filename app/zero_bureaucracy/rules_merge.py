"""مقارنة ثلاثية بين نسخة المنصة التي بُنيت عليها قواعد الجهة، ونسختها الأحدث، وما في الجهة (C25،
T-203-cont، Q-342 البند 4). حتمية وبلا قاعدة بيانات.

الوحدة سطر يُقرأ وحده: عتبة، أو اسم نمط، أو عبارة، أو معيار ترتيب. ولكل وحدة مختلفة حالة:

- ``update``: غيّرته المنصة ولم تمسه الجهة. يؤخذ من المنصة.
- ``conflict``: غيّرته المنصة والجهة معاً. **تبقى قيمة الجهة** ما لم يُطلب غيرها بالاسم.
- ``own``: غيّرته الجهة وحدها. يبقى.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from app.zero_bureaucracy.tool_import import flat

ROWS = {"patterns": "code", "dictionary": "phrase", "complexity": "field", "ranking": "key"}
SINGLES = ("waste_source_ar", "dictionary_source_ar", "ranking_minimum")
PATTERN_PARTS = {"name_ar": ("name_ar",), "waste": ("waste",), "threshold": ("threshold",),
                 "treatment": ("drives", "source_ar")}  # fmt: skip
Content = Mapping[str, Any]


@dataclass(frozen=True)
class Unit:
    field: str
    base: Any
    platform: Any
    mine: Any

    @property
    def state(self) -> str | None:
        """``None``: الجهة والمنصة على القيمة نفسها."""
        if self.mine == self.platform:
            return None
        if self.base == self.platform:
            return "own"
        return "update" if self.mine == self.base else "conflict"

    @property
    def leaves(self) -> list[dict[str, Any]]:
        """القيم المختلفة: ``before`` للجهة، و ``after`` للمنصة. نص المصدر وحده لا يُعد."""
        old, new = (_leaves(self._at, v) for v in (self.mine, self.platform))
        return [{"field": at, "before": old.get(at), "after": new.get(at)}
                for at in sorted(old.keys() | new.keys())
                if old.get(at) != new.get(at)]  # fmt: skip

    @property
    def _at(self) -> str:
        """جزء النمط يحمل أسماء حقوله، فموضعه النمط نفسه."""
        inner = self.field.startswith("patterns.") and self.field.count(".") == 2
        return self.field.rpartition(".")[0] if inner else self.field

    def as_dict(self) -> dict[str, Any]:
        return {"field": self.field, "state": self.state, "source_only": not self.leaves,
                "changes": self.leaves}  # fmt: skip


def _leaves(field: str, value: Any) -> dict[str, str | None]:
    return {} if value is None or field.endswith("source_ar") else flat(value, field)


def units(base: Content, platform: Content, mine: Content) -> list[Unit]:
    trio = (base, platform, mine)
    found = [Unit(name, *(c[name] for c in trio)) for name in SINGLES]
    for key in platform["thresholds"]:
        found.append(Unit(f"thresholds.{key}", *(c["thresholds"].get(key) for c in trio)))
    for part, name in ROWS.items():
        rows = [{r[name]: r for r in c[part]} for c in trio]
        for key in sorted(set().union(*rows)):
            here = [r.get(key) for r in rows]
            if part == "patterns" and None not in here:
                found += [Unit(f"{part}.{key}.{at}", *({k: r[k] for k in keys} for r in here if r))
                          for at, keys in PATTERN_PARTS.items()]  # fmt: skip
            else:
                found.append(Unit(f"{part}.{key}", *here))
    return found


@dataclass(frozen=True)
class Merged:
    content: dict[str, Any]
    kept: list[str]
    """ما بقي فيه قول الجهة مع أن المنصة غيّرته."""
    moved: list[dict[str, Any]]
    """عبارات للجهة تغيّرت أولويتها لأن عبارة من المنصة تشغلها."""


def merge(base: Content, platform: Content, mine: Content, take: Collection[str]) -> Merged:
    content: dict[str, Any] = {"path_order": platform["path_order"], "thresholds": {}}
    rows: dict[str, dict[str, dict[str, Any]]] = {part: {} for part in ROWS}
    kept, own_phrases = [], []
    for unit in units(base, platform, mine):
        ours = unit.state == "own" or (unit.state == "conflict" and unit.field not in take)
        value = unit.mine if ours else unit.platform
        if ours and unit.state == "conflict":
            kept.append(unit.field)
        part, _, rest = unit.field.partition(".")
        if not rest:
            content[part] = value
        elif part == "thresholds":
            content[part][rest] = value
        elif value is not None and part == "patterns" and rest.count("."):
            code = rest.partition(".")[0]
            rows[part].setdefault(code, {"code": code}).update(value)
        elif value is not None:
            rows[part][rest] = dict(value)
            if ours and part == "dictionary":
                own_phrases.append(rest)
    moved = _free_priorities(rows["dictionary"], own_phrases)
    return Merged({**content, **{k: list(v.values()) for k, v in rows.items()}}, kept, moved)


def _free_priorities(rows: dict[str, dict[str, Any]], own: list[str]) -> list[dict[str, Any]]:
    """الأولوية لا تتكرر: عبارة الجهة المزاحَمة تأخذ أول رقم خالٍ بعد رقمها."""
    used = {r["priority"] for phrase, r in rows.items() if phrase not in own}
    moved = []
    for phrase in sorted(own, key=lambda p: (rows[p]["priority"], p)):
        old = number = rows[phrase]["priority"]
        while number in used:
            number += 1
        used.add(number)
        rows[phrase]["priority"] = number
        if number != old:
            moved.append({"phrase": phrase, "before": old, "after": number})
    return moved

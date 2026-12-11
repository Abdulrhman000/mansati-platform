"""تحميل قواعد بوابة النص من ``config/text_gate/`` (C7، T-109؛ DS-05.R002، DS-05.R003، DS-05.R005).

القواعد بيانات تُقرأ وقت التشغيل ولا تُكتب منه (CLAUDE.md §3.3). مصدرها:

- ``style-pack-v3.json``: مولّد من حزمة الأسلوب (D04) بـ ``scripts/ci/style_pack.py``.
- ``absolute-claims.yaml``: الادعاءات المطلقة (CLAUDE.md §3.2، C7) بالبنية نفسها.

والمسرد الموحد كاملاً (109 مصطلحات، Q-234): مقابل واحد معتمد لكل مصطلح ولكل سوق، بلا مرادفات،
ومفاتيح لمقابلاته المتجنبة التي لا يغطيها بند Q.

**السوق (Q-230):** كل بند ومصطلح موسوم ``ae`` أو ``sa`` أو ``all`` في المحوّل؛ ``for_market``
يُبقي ما يخص سوق المستأجر وما يعم السوقين، فلا يُطبَّق بند سعودي على مستأجر إماراتي ولا العكس.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[3] / "config" / "text_gate"
PACK_PATH = CONFIG_DIR / "style-pack-v3.json"
CLAIMS_PATH = CONFIG_DIR / "absolute-claims.yaml"
FORMAT_VERSION = 2  # ملف الحزمة؛ ملف الادعاءات المطلقة بقي على 1
CLAIMS_FORMAT_VERSION = 1
ORTHOGRAPHIC_CATEGORIES = frozenset({"N"})  # الكتابة الرسمية: لا تطبيع للهمزة والتاء

Status = Literal["banned", "conditional"]
Market = Literal["ae", "sa"]  # سوق المستأجر
Scope = Literal["ae", "sa", "all"]  # سوق البند أو المصطلح
MARKETS: tuple[Market, ...] = ("ae", "sa")
_STATUSES = frozenset({"banned", "conditional"})
_SCOPES = frozenset({"ae", "sa", "all"})


class RulesetError(ValueError):
    """ملف قواعد لا يطابق البنية."""


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    phrase: str
    status: Status
    alternative: str
    reason: str
    patterns: tuple[str, ...]
    market: Scope = "all"
    glossary_term: str | None = None  # بند Q: المصطلح الإنجليزي في المسرد

    @property
    def orthographic(self) -> bool:
        return self.category in ORTHOGRAPHIC_CATEGORIES

    @property
    def deterministic(self) -> bool:
        """للقاعدة مفتاح بحث يطابقه المطابق الحتمي؛ وبلا مفتاح تحتاج حكماً بشرياً."""
        return bool(self.patterns)


@dataclass(frozen=True)
class GlossaryTerm:
    term_en: str
    preferred_ae: str
    preferred_sa: str | None
    avoid: tuple[str, ...]
    market: Scope = "ae"
    rule_id: str | None = None  # بند Q الذي يرصد مقابلاته المتجنبة
    patterns: tuple[str, ...] = ()  # مقابلات متجنبة لا يغطيها بند Q

    def preferred(self, market: Market) -> str | None:
        if not applies(self.market, market):
            return None
        return self.preferred_ae if market == "ae" else self.preferred_sa


@dataclass(frozen=True)
class Ruleset:
    version: str
    categories: tuple[str, ...]
    rules: tuple[Rule, ...]
    glossary: tuple[GlossaryTerm, ...]

    def preferred_term(self, term_en: str, market: Market) -> str | None:
        """المقابل المعتمد الواحد للمصطلح الإنجليزي في السوق؛ ``None`` إن لم يُعرَّف له."""
        term = self.term(term_en)
        return term.preferred(market) if term else None

    def term(self, term_en: str) -> GlossaryTerm | None:
        wanted = term_en.strip().casefold()
        return next((t for t in self.glossary if t.term_en.casefold() == wanted), None)

    def for_market(self, market: Market) -> Ruleset:
        """البنود والمصطلحات التي تخص السوق أو تعم السوقين."""
        if market not in MARKETS:
            raise ValueError(f"سوق غير معروف: {market}")
        rules = tuple(r for r in self.rules if applies(r.market, market))
        glossary = tuple(t for t in self.glossary if applies(t.market, market))
        return Ruleset(self.version, self.categories, rules, glossary)


def applies(scope: Scope, market: Market) -> bool:
    return scope in ("all", market)


def _scope(entry: dict[str, Any], owner: str, default: Scope | None) -> Scope:
    value = entry.get("market", default)
    if value not in _SCOPES:
        raise RulesetError(f"سوق غير صالح في {owner}")
    return value  # type: ignore[no-any-return]  # تحقق أعلاه


def _text(entry: dict[str, Any], key: str, owner: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str):
        raise RulesetError(f"الحقل {key} في {owner} ليس نصاً")
    return value


def _optional_text(entry: dict[str, Any], key: str, owner: str) -> str | None:
    value = entry.get(key)
    if not (value is None or isinstance(value, str)):
        raise RulesetError(f"الحقل {key} في {owner} ليس نصاً")
    return value


def _rule(entry: Any, categories: set[str], seen: set[str], market: Scope | None) -> Rule:
    if not isinstance(entry, dict):
        raise RulesetError("قاعدة ليست كائناً")
    rule_id = _text(entry, "id", "قاعدة")
    category = _text(entry, "category", rule_id)
    status = _text(entry, "status", rule_id)
    patterns = entry.get("patterns")
    if rule_id in seen or category not in categories or status not in _STATUSES:
        raise RulesetError(f"قاعدة غير صالحة: {rule_id}")
    if not isinstance(patterns, list) or not all(isinstance(p, str) and p.strip()
                                                 for p in patterns):  # fmt: skip
        raise RulesetError(f"مفاتيح غير صالحة للقاعدة {rule_id}")
    seen.add(rule_id)
    return Rule(
        id=rule_id,
        category=category,
        phrase=_text(entry, "phrase", rule_id),
        status=status,  # type: ignore[arg-type]  # تحقق أعلاه
        alternative=_text(entry, "alternative", rule_id),
        reason=_text(entry, "reason", rule_id),
        patterns=tuple(patterns),
        market=_scope(entry, rule_id, market),
        glossary_term=_optional_text(entry, "glossary_term", rule_id),
    )


def _term(entry: Any) -> GlossaryTerm:
    if not isinstance(entry, dict):
        raise RulesetError("مدخل مسرد ليس كائناً")
    term = _text(entry, "term_en", "المسرد")
    preferred = _text(entry, "preferred_ae", term)
    saudi = _optional_text(entry, "preferred_sa", term)
    if not preferred.strip() or "،" in preferred:
        raise RulesetError(f"مدخل مسرد بلا مقابل معتمد واحد: {term}")
    lists: dict[str, list[str]] = {}
    for key in ("avoid", "patterns"):
        value = entry.get(key)
        if not isinstance(value, list) or not all(isinstance(a, str) and a.strip() for a in value):
            raise RulesetError(f"مقابلات تُتجنب غير صالحة: {term}")
        lists[key] = value
    return GlossaryTerm(
        term, preferred, saudi, tuple(lists["avoid"]), _scope(entry, term, None),
        _optional_text(entry, "rule_id", term), tuple(lists["patterns"]),
    )  # fmt: skip


def parse_ruleset(pack: Any, claims: Any) -> Ruleset:
    """يتحقق من وثيقتي القواعد ويجمعهما. أي انحراف ← ``RulesetError``."""
    if not isinstance(pack, dict) or pack.get("format_version") != FORMAT_VERSION:
        raise RulesetError("صيغة ملف الحزمة غير مدعومة")
    if not isinstance(claims, dict) or claims.get("format_version") != CLAIMS_FORMAT_VERSION:
        raise RulesetError("صيغة ملف الادعاءات المطلقة غير مدعومة")
    try:
        categories = [c["id"] for c in pack["categories"]] + [claims["category"]]
        defaults: tuple[Scope | None, Scope] = (None, "all")  # بنود الحزمة توسم سوقها حتماً
        entries = [(e, defaults[0]) for e in pack["rules"]]
        entries += [(e, defaults[1]) for e in claims["rules"]]
        terms = list(pack["glossary"])
        version = f"style-pack-v{pack['pack']['version']}+claims-v{claims['version']}"
    except (KeyError, TypeError) as exc:
        raise RulesetError(f"ملف قواعد ناقص: {exc}") from None
    seen: set[str] = set()
    rules = tuple(_rule(e, set(categories), seen, market) for e, market in entries)
    glossary = tuple(_term(t) for t in terms)
    known = {t.term_en for t in glossary}
    if len(known) != len(glossary) or any(
        r.glossary_term is not None and r.glossary_term not in known for r in rules
    ):
        raise RulesetError("مسرد بمصطلح مكرر أو بند مرتبط بمصطلح غير موجود")
    return Ruleset(version, tuple(categories), rules, glossary)


def _unique_pairs(pairs: list[tuple[Any, Any]]) -> dict[Any, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise RulesetError("مفتاح مكرر في ملف القواعد")
    return dict(pairs)


class _UniqueKeyLoader(yaml.SafeLoader):  # type: ignore[misc]  # yaml بلا أنواع
    """``safe_load`` يرفض المفتاح المكرر بدل أن يأخذ آخر قيمة بصمت (Q-79)."""


def _unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    pairs = [(loader.construct_object(k), loader.construct_object(v)) for k, v in node.value]
    return _unique_pairs(pairs)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


@lru_cache(maxsize=1)
def load_ruleset(pack_path: Path = PACK_PATH, claims_path: Path = CLAIMS_PATH) -> Ruleset:
    pack = json.loads(pack_path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    claims = yaml.load(claims_path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader
    return parse_ruleset(pack, claims)

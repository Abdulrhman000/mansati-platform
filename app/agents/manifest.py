"""ملفات وصف المهارات (Skill Manifest، S2) وكتالوجها (C16، T-017b؛ ADR-004، DS-03.R016).

**المصدر:** ملف JSON لكل مهارة في ``skills/`` (أو مجلد يمرره المستدعي)، يطابق عقد
``skill-manifest``، ويُراجَع بـ PR. لا تسجيل مهارات وقت التشغيل ولا كود يكتب Manifest
(CLAUDE.md §3.3): الكتالوج يُقرأ مرة عند الإقلاع، وأي ملف مخالف ← ``LoadRejected`` فلا إقلاع
(فشل مغلق).

**فحوص الكتالوج:** العقد، ومفتاح مكرر في الملف، ومعرّف مكرر، وبادئة المعرّف تساوي ``pack``، و R2
(مهارتان بالدور نفسه في الحزمة نفسها؛ ``loader.check_roles``).

**حدود الرسم (R1):** المدخل أو المخرج الذي هو عقد منصة (``urn:mansati:contracts:<name>:v<n>`` أو
مسار ``<name>.schema.json`` لعقد موجود في ``03-data-contracts``) حدٌّ للرسم: مدخل يأتي من المنصة
أو المستخدم، أو مخرج نهائي. ما عداه نوع وسيط يجب أن تنتجه مهارة وتستهلكه أخرى في الفريق
``[افتراض]``، والبديل الصريح مقترح في وصف الـ PR.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.shared.contracts import ContractError, list_contracts, validate

SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"
STAGES = ("think", "review", "execute", "improve")
"""الدورة الرباعية S14 بترتيبها: فكّر ← راجع ← نفّذ ← حسّن."""
LEVELS = ("L0", "L1", "L2", "L3", "L4")
LATER_LENSES = frozenset({"front_office"})
LATER_PERIMETERS = frozenset({"dmz"})
"""العدسة الأمامية ومحيط DMZ في V1.4 (وحدة نشر المحيط الأمامي)؛ لا تُحمَّل في نواة V1.0."""

_URN = re.compile(r"^urn:mansati:contracts:([a-z][a-z0-9-]*):v[0-9]+$")
_PATH = re.compile(r"(?:^|/)([a-z][a-z0-9-]*)\.schema\.json$")


class LoadRejected(Exception):  # noqa: N818 - رفض بقاعدة لا خطأ
    """رفض المحمّل. ``rule``: ``R1`` أو ``R2`` أو ``R3`` أو ``entitlement`` أو ``maturity`` أو
    ``tools`` أو ``scope`` أو ``manifest``. ``code`` ثابت، والرسالة بالعربية."""

    def __init__(
        self,
        rule: str,
        code: str,
        message: str,
        *,
        skill: str | None = None,
        upgrade_tier: str | None = None,
    ) -> None:
        super().__init__(f"[{rule}:{code}] {message}" + (f" ({skill})" if skill else ""))
        self.rule, self.code, self.message = rule, code, message
        self.skill, self.upgrade_tier = skill, upgrade_tier


def level(value: str) -> int:
    return LEVELS.index(value)


def boundary_contract(ref: str) -> str | None:
    """اسم عقد المنصة إن كان المرجع عقداً موجوداً (حد للرسم)، وإلا ``None`` (نوع وسيط)."""
    match = _URN.match(ref) or _PATH.search(ref.replace("\\", "/"))
    if match is None or match.group(1) not in list_contracts():
        return None
    return match.group(1)


def type_key(ref: str) -> str:
    """مفتاح عقدة النوع في الرسم: عقد المنصة باسمه (URN ومساره واحد)، والوسيط كما كُتب."""
    contract = boundary_contract(ref)
    return f"contract:{contract}" if contract else ref.strip()


@dataclass(frozen=True)
class SkillManifest:
    id: str
    version: str
    pack: str
    kind: str
    lens: str
    perimeter: str
    stage: str
    inputs_schema: str
    outputs_schema: str
    allowed_tools: tuple[str, ...]
    requires_human_approval: bool
    autonomy_max: str
    requires_capability: str
    engine_ref: str | None
    activation: str
    document: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)
    """الملف كما اعتُمد، بما لا يقرؤه المحمّل: تنسخه لقطة التشغيل (T-421)."""

    @classmethod
    def from_document(cls, doc: Mapping[str, Any]) -> SkillManifest:
        name = doc.get("id") if isinstance(doc, Mapping) else None
        skill = name if isinstance(name, str) else None
        try:
            validate("skill-manifest", doc)
        except ContractError as exc:
            raise LoadRejected("manifest", "contract", str(exc), skill=skill) from exc
        manifest = cls(
            id=doc["id"], version=doc["version"], pack=doc["pack"], kind=doc["kind"],
            lens=doc["lens"], perimeter=doc["perimeter"], stage=doc["stage"],
            inputs_schema=doc["inputs_schema"], outputs_schema=doc["outputs_schema"],
            allowed_tools=tuple(doc["allowed_tools"]),
            requires_human_approval=doc["requires_human_approval"],
            autonomy_max=doc["autonomy_max"], requires_capability=doc["requires_capability"],
            engine_ref=doc.get("engine_ref"), activation=doc.get("activation", "pipeline"),
            document=dict(doc),
        )  # fmt: skip
        if manifest.id.split(".", 1)[0] != manifest.pack:
            raise LoadRejected("manifest", "pack_mismatch",
                               "بادئة معرّف المهارة لا تساوي حزمتها", skill=manifest.id)  # fmt: skip
        return manifest

    @property
    def role(self) -> tuple[str, str]:
        """دور المهارة (R2): مخرجها ومرحلتها."""
        return type_key(self.outputs_schema), self.stage


def check_roles(manifests: Sequence[SkillManifest]) -> None:
    """R2 (عدم التكرار، DS-03.R016): لا مهارتان بالدور نفسه (المخرج نفسه والمرحلة نفسها)."""
    seen: dict[tuple[str, str], str] = {}
    for manifest in manifests:
        other = seen.setdefault(manifest.role, manifest.id)
        if other != manifest.id:
            raise LoadRejected("R2", "duplicate_role",
                               f"مهارتان بالدور نفسه (المخرج والمرحلة): {other} و {manifest.id}؛"
                               " تُدمج الإضافة في المهارة الأم", skill=manifest.id)  # fmt: skip


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise LoadRejected("manifest", "duplicate_key", f"مفتاح مكرر في Manifest: {key}")
        result[key] = value
    return result


def read_manifest(path: Path) -> SkillManifest:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        message = f"ملف Manifest غير مقروء: {path.name}"
        raise LoadRejected("manifest", "unreadable", message) from exc
    return SkillManifest.from_document(doc)


class SkillCatalog(Mapping[str, SkillManifest]):
    """كتالوج المهارات المعتمدة بمعرّفاتها؛ للقراءة فقط بعد الإنشاء."""

    def __init__(self, manifests: Sequence[SkillManifest] = ()) -> None:
        items: dict[str, SkillManifest] = {}
        for manifest in manifests:
            if manifest.id in items:
                raise LoadRejected("manifest", "duplicate_skill", "معرّف مهارة مكرر",
                                   skill=manifest.id)  # fmt: skip
            items[manifest.id] = manifest
        for pack in sorted({m.pack for m in items.values()}):
            check_roles([m for m in items.values() if m.pack == pack])
        self._items = items

    @classmethod
    def load(cls, directory: Path = SKILLS_DIR) -> SkillCatalog:
        return cls([read_manifest(path) for path in sorted(directory.rglob("*.json"))])

    def __getitem__(self, key: str) -> SkillManifest:
        return self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._items))

    def __len__(self) -> int:
        return len(self._items)

"""محمّل فريق الوكيل بحوكمة المهارات G-03 (C16، T-017b؛ DS-03.R015، DS-03.R016، DS-03.R017،
DS-09.R001، DS-12.R005).

``check_team(agent, catalog, ...)`` حتمي بلا قاعدة ولا ساعة: يعيد ``Team`` أو يرفع ``LoadRejected``
بأول مخالفة، بالترتيب التالي:

1. **المهارات:** كل معرّف في ``skills`` موجود في الكتالوج المعتمد (``unknown_skill``).
2. **النطاق:** عدسة ``front_office`` أو محيط ``dmz`` (للوكيل أو مهارة) ← V1.4، مرفوض في V1.0.
3. **R2 الحاجة وعدم التكرار:** مهارتان بالدور نفسه (المخرج والمرحلة)؛ ``deterministic`` بلا
   ``engine_ref``؛ ``llm_assisted`` بأدوات (CLAUDE.md §3.5) أو بلا اعتماد بشري.
4. **الأدوات:** أداة غير مدرجة في ``PLATFORM_TOOLS``. فيها البحث في مكتبة المراجع وحده (T-120،
   CR-005): قراءة داخلية بلا اتصال، ولا أدوات خارجية قبل V1.1.
5. **النضج:** ``autonomy_level`` للوكيل فوق ``maturity_level`` المعتمد ← رفض.
   ``autonomy_max`` لمهارة سقف لا رفض (Q-161): الاستقلالية الفعلية للمهارة = الأدنى من
   ``autonomy_max`` ونضج الوكيل و ``autonomy_level`` له (Q-211؛ ``Team.autonomy``).
6. **R1 رسم مترابط لا تكديس:** حجم الفريق فوق ``agents.loader.max_skills_per_agent``؛ مدخل أو مخرج
   فارغ؛ مدخل وسيط لا تنتجه مهارة (يتيم)؛ مخرج وسيط لا تستهلكه مهارة ولا هو مخرج نهائي؛ حلقة؛
   أو أكثر من مكوّن مترابط واحد.
7. **R3 التفعيل المرحلي:** مهارة تستهلك مخرج مهارة من مرحلة لاحقة في الدورة (فكّر ← راجع ← نفّذ ←
   حسّن) لا تُفعَّل في مرحلتها ``[افتراض]``. ووقت التشغيل ``Team.activate(skill, stage)`` يرفض
   مهارة خارج المرحلة، و ``resolve_stage`` يعيد مهارات المرحلة وحدها.
8. **الاستحقاق:** ``requires_capability`` لكل مهارة عبر ``capability_check`` (C15) لطلب صريح.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.agents.manifest import (
    LATER_LENSES,
    LATER_PERIMETERS,
    LEVELS,
    STAGES,
    LoadRejected,
    SkillManifest,
    boundary_contract,
    check_roles,
    level,
    type_key,
)
from app.policy.api import CapabilityDecision
from app.shared.config import load_defaults

LIBRARY_TOOL = "library.search"
PLATFORM_TOOLS = frozenset({LIBRARY_TOOL})

Entitled = Callable[[str], CapabilityDecision]
"""``capability_check`` (C15) لطلب صريح من المستأجر، لقدرة باسمها."""


@dataclass(frozen=True)
class LoaderSettings:
    max_skills_per_agent: int

    @classmethod
    def from_defaults(cls) -> LoaderSettings:
        return cls(int(load_defaults()["agents.loader.max_skills_per_agent"].value))


@dataclass(frozen=True)
class Team:
    """فريق وكيل اجتاز المحمّل: مهاراته بترتيب الدورة ثم المعرّف."""

    skills: tuple[SkillManifest, ...]
    autonomy: Mapping[str, str] = field(default_factory=dict)
    """الاستقلالية الفعلية لكل مهارة (Q-161، Q-211):
    ``min(autonomy_max، نضج الوكيل، autonomy_level للوكيل)``."""

    def effective_autonomy(self, skill_id: str) -> str:
        return self.autonomy[skill_id]

    def resolve_stage(self, stage: str) -> tuple[SkillManifest, ...]:
        if stage not in STAGES:
            raise LoadRejected("R3", "unknown_stage", f"مرحلة غير معروفة: {stage}")
        return tuple(s for s in self.skills if s.stage == stage)

    def activate(self, skill_id: str, stage: str) -> SkillManifest:
        """مهارة واحدة للمرحلة الحالية (S14): خارج الفريق أو خارج المرحلة ← رفض R3."""
        skill = next((s for s in self.resolve_stage(stage) if s.id == skill_id), None)
        if skill is None:
            raise LoadRejected("R3", "out_of_stage",
                               f"تفعيل خارج المرحلة: المهارة ليست من مرحلة {stage} في الفريق",
                               skill=skill_id)  # fmt: skip
        return skill


def _scope(agent: Mapping[str, Any], skills: Sequence[SkillManifest]) -> None:
    if agent["lens"] in LATER_LENSES or agent["perimeter"] in LATER_PERIMETERS:
        raise LoadRejected("scope", "later_release", "العدسة الأمامية ومحيط DMZ في V1.4")
    for skill in skills:
        if skill.lens in LATER_LENSES or skill.perimeter in LATER_PERIMETERS:
            raise LoadRejected("scope", "later_release", "مهارة للمحيط الأمامي (V1.4)",
                               skill=skill.id)  # fmt: skip


def _resolve(agent: Mapping[str, Any], catalog: Mapping[str, SkillManifest]) -> list[SkillManifest]:
    skills = []
    for skill_id in agent["skills"]:
        if skill_id not in catalog:
            raise LoadRejected("manifest", "unknown_skill", "مهارة غير معتمدة في الكتالوج",
                               skill=skill_id)  # fmt: skip
        skills.append(catalog[skill_id])
    return skills


def _need(skills: Sequence[SkillManifest], tools: frozenset[str]) -> None:
    check_roles(skills)
    for s in skills:
        if s.kind == "deterministic" and not s.engine_ref:
            raise LoadRejected("R2", "no_engine", "مهارة حتمية بلا محرك يضبطها", skill=s.id)
        if s.kind == "llm_assisted" and s.allowed_tools:
            raise LoadRejected("R2", "llm_tools", "مهارة صياغة بأدوات؛ يجب أن تكون بلا أدوات",
                               skill=s.id)  # fmt: skip
        if s.kind == "llm_assisted" and not s.requires_human_approval:
            raise LoadRejected("R2", "no_human_approval", "مهارة صياغة بلا اعتماد بشري",
                               skill=s.id)  # fmt: skip
        unlisted = sorted(set(s.allowed_tools) - tools)
        if unlisted:
            raise LoadRejected("tools", "tool_not_listed",
                               f"أداة غير مدرجة: {', '.join(unlisted)}", skill=s.id)  # fmt: skip


def _maturity(agent: Mapping[str, Any], skills: Sequence[SkillManifest]) -> dict[str, str]:
    """يرفض استقلالية الوكيل فوق نضجه، ويعيد الاستقلالية الفعلية لكل مهارة: الأدنى من سقف المهارة
    ونضج الوكيل واستقلاليته المعلنة (سقف لا رفض؛ Q-161، Q-211). الوكيل لا يعمل فوق ما أُعلن له وإن
    سمح نضجه."""
    maturity, autonomy = level(agent["maturity_level"]), level(agent["autonomy_level"])
    if autonomy > maturity:
        raise LoadRejected("maturity", "autonomy_above_maturity",
                           "استقلالية الوكيل فوق مستوى نضجه المعتمد")  # fmt: skip
    return {s.id: LEVELS[min(level(s.autonomy_max), maturity, autonomy)] for s in skills}


def _graph(skills: Sequence[SkillManifest], settings: LoaderSettings) -> list[tuple[int, int]]:
    """R1: يعيد حواف المنتج ← المستهلك بالفهارس، أو يرفض."""
    if len(skills) > settings.max_skills_per_agent:
        message = f"الفريق أكبر من {settings.max_skills_per_agent} مهارات؛ لا تكديس"
        raise LoadRejected("R1", "skill_bloat", message)
    for s in skills:
        if not s.inputs_schema.strip() or not s.outputs_schema.strip():
            raise LoadRejected("R1", "untyped_io", "مهارة بلا مدخل أو مخرج معرّف", skill=s.id)
    producers: dict[str, list[int]] = {}
    consumers: dict[str, list[int]] = {}
    for i, s in enumerate(skills):
        producers.setdefault(type_key(s.outputs_schema), []).append(i)
        consumers.setdefault(type_key(s.inputs_schema), []).append(i)
    for s in skills:
        source, sink = s.inputs_schema, s.outputs_schema
        if boundary_contract(source) is None and type_key(source) not in producers:
            message = "مدخل يتيم: لا تنتجه مهارة ولا يأتي من المنصة"
            raise LoadRejected("R1", "orphan_input", message, skill=s.id)
        if boundary_contract(sink) is None and type_key(sink) not in consumers:
            message = "مخرج لا تستهلكه مهارة ولا يصب في مخرج نهائي"
            raise LoadRejected("R1", "dangling_output", message, skill=s.id)
    edges = [(p, c) for key, ps in producers.items() for p in ps
             for c in consumers.get(key, []) if p != c]  # fmt: skip
    _acyclic(skills, edges)
    _connected(skills, producers, consumers)
    return edges


def _acyclic(skills: Sequence[SkillManifest], edges: list[tuple[int, int]]) -> None:
    remaining = set(range(len(skills)))  # Kahn: انزع ما لا منتج له باقياً حتى لا يبقى شيء
    while ready := {n for n in remaining if not any(c == n and p in remaining for p, c in edges)}:
        remaining -= ready
    self_loop = any(  # مهارة تنتج مدخلها الوسيط نفسه؛ تنقيح عقد منصة (مسودة ← مسودة) ليس حلقة
        type_key(s.inputs_schema) == type_key(s.outputs_schema)
        and boundary_contract(s.inputs_schema) is None
        for s in skills
    )
    if remaining or self_loop:
        raise LoadRejected("R1", "cycle", "حلقة في رسم المهارات؛ الرسم موجه بلا حلقات")


def _connected(
    skills: Sequence[SkillManifest],
    producers: Mapping[str, list[int]],
    consumers: Mapping[str, list[int]],
) -> None:
    parent = list(range(len(skills)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for key in set(producers) | set(consumers):
        members = [*producers.get(key, []), *consumers.get(key, [])]
        for other in members[1:]:
            parent[find(other)] = find(members[0])
    if len({find(i) for i in range(len(skills))}) > 1:
        raise LoadRejected("R1", "disconnected", "مهارات معزولة: الفريق ليس رسماً واحداً مترابطاً")


def _stages(skills: Sequence[SkillManifest], edges: list[tuple[int, int]]) -> None:
    for p, c in edges:
        if STAGES.index(skills[p].stage) > STAGES.index(skills[c].stage):
            raise LoadRejected("R3", "stage_order",
                               f"تفعيل خارج المرحلة: يستهلك مخرج {skills[p].id} من مرحلة لاحقة",
                               skill=skills[c].id)  # fmt: skip


def _entitlement(skills: Sequence[SkillManifest], entitled: Entitled) -> None:
    for s in skills:
        decision = entitled(s.requires_capability)
        if not decision.allowed:
            raise LoadRejected("entitlement", decision.reason,
                               f"القدرة {s.requires_capability} غير مستحقة",
                               skill=s.id, upgrade_tier=decision.upgrade_tier)  # fmt: skip


def check_team(
    agent: Mapping[str, Any],
    catalog: Mapping[str, SkillManifest],
    *,
    settings: LoaderSettings,
    entitled: Entitled,
    tools: frozenset[str] = PLATFORM_TOOLS,
) -> Team:
    """``agent`` وثيقة ``agent-definition`` متحقق منها بعقدها؛ يعيد الفريق أو ``LoadRejected``."""
    skills = _resolve(agent, catalog)
    _scope(agent, skills)
    _need(skills, tools)
    autonomy = _maturity(agent, skills)
    edges = _graph(skills, settings)
    _stages(skills, edges)
    _entitlement(skills, entitled)
    ordered = sorted(skills, key=lambda s: (STAGES.index(s.stage), s.id))
    return Team(tuple(ordered), autonomy)

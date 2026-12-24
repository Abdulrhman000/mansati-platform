"""خطة الفرقة (C22، T-114؛ DS-03.R001، DS-03.R002، DS-03.R028، CR-004 البند 8 (ج)): حتمية بلا نموذج
ولا قاعدة بيانات.

- **من هدف** (``goal_team``): متخصص واحد بمهارات المجال.
- **الاستشاري المؤسسي** (``advisor_team``): استشاري ``macro`` يرى المؤسسة كلها، ثم متخصص ``micro``
  لكل وحدة نشطة مسؤولة عن ممارسات مربوطة بمعايير فيها فجوات. المعيار لوحدة واحدة: الأكثر ممارسات
  مربوطة به، ثم الرمز. المعيار بلا وحدة مسؤولة له متخصص بلا تسكين. الترتيب بأعلى شدة، ثم ما له وحدة
  مسؤولة، ثم عدد الفجوات، ثم الرمز. وما فوق ``studio.team.max_members`` يُذكر في ``deferred`` ولا
  يُحذف بصمت.

كل عضو يحمل ``invocation_reason``: رمزاً ونصاً عربياً بلا رقم ومعرّفات الفجوات التي استدعته.
**المراجع** (T-119؛ Q-302): كل عضو يحمل قائمة مراجعه وأغراضها، جزءاً من الخطة المختومة. عضو فرقة على
إطار له المراجع العامة ودليل ذلك الإطار، ومن دليل غيره شرح التأثير وحده (Q-308)،
والمتخصص الاستشاري له مراجع مهارته.

كل عضو يبدأ ``L0``؛ لا حقل هنا يرفع نضجه.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.agents.api import autonomy_display
from app.engines.api import natural_key
from app.framework.api import Grant, fitting, skill_grants
from app.studio.blueprints import Blueprint, Specialist, TeamTemplate

START_LEVEL = "L0"
SEVERITY = {"high": 0, "medium": 1, "low": 2}
REASONS = {
    "macro_synthesis": "يجمع صورة المؤسسة كلها ويوزع الفجوات على المتخصصين",
    "open_gaps_in_unit": "في معايير هذه الوحدة فجوات مفتوحة من آخر تشغيل لمحرك الفجوات",
    "open_gaps_in_criterion": "في هذا المعيار فجوات مفتوحة ولا وحدة مربوطة بممارساته",
    "advisory_specialist": "طلب مصمم الفرقة متخصصاً بهذه المهارة الاستشارية",
    "approved_handoff": "اعتُمد تحويل هذه الخطوة لوكيل في فرز إجرائها",
    "rnd_study": "دراسة بحث وتطوير تجاوزت عتبتها واجتاز أثرها الصافي",
    "goal_request": "طلب الهدف المكتوب متخصصاً في هذا المجال",
}


@dataclass(frozen=True)
class UnitRef:
    id: str
    code: str
    name_ar: str


@dataclass(frozen=True)
class GapSnapshot:
    """آخر تشغيل فجوات كما يراه المصمم بنطاق المستأجر، ومعه الوحدة المالكة لكل ممارسة."""

    gaps: Sequence[Mapping[str, Any]]
    criterion_codes: Mapping[str, str]
    """رمز البند ← رمز معياره."""
    practice_links: Sequence[Mapping[str, str]] = ()
    practice_units: Mapping[str, UnitRef] = field(default_factory=dict)
    """``sop:X`` أو ``mandate:X`` ← وحدته **النشطة**."""


def offered(blueprint: Blueprint, governing: Collection[str] | None = None) -> list[Grant]:
    """مراجع المجال التي تناسب الإطار (``framework.registry.fitting``)."""
    return fitting((r.grant() for r in blueprint.domain.references), governing)


def reference_docs(grants: Collection[Grant]) -> list[dict[str, Any]]:
    return [{"reference_id": g.reference_id, "purposes": sorted(g.purposes)}
            for g in sorted(grants, key=lambda g: g.reference_id)]  # fmt: skip


def specialist_member(team: TeamTemplate, specialist: Specialist) -> dict[str, Any]:
    """متخصص بمهارة استشارية واحدة بعدسة المؤسسة: المهارات الخمس لا تجتمع في فريق وكيل واحد (R1 و
    R3)."""
    member = _member(specialist.key, "macro", specialist.name_ar, specialist.goal_ar, team,
                     "advisory_specialist", references=skill_grants(specialist.skill))  # fmt: skip
    return member | {"skills": [specialist.skill]}


def _member(
    key: str, lens: str, name: str, goal: str, team: TeamTemplate, reason: str, *,
    unit: UnitRef | None = None, criteria: Collection[str] = (), gap_ids: Collection[str] = (),
    references: Collection[Grant] = (),
) -> dict[str, Any]:  # fmt: skip
    return {
        "key": key, "lens": lens, "name_ar": name[:200], "goal_ar": goal[:2000],
        "pack": team.pack, "skills": list(team.macro if lens == "macro" else team.micro),
        "unit": None if unit is None
        else {"id": unit.id, "code": unit.code, "name_ar": unit.name_ar},
        "criterion_codes": sorted(criteria, key=natural_key),
        "invocation_reason": {"code": reason, "text_ar": REASONS[reason],
                              "gap_ids": sorted(gap_ids)},
        "autonomy": autonomy_display(START_LEVEL), "references": reference_docs(references),
    }  # fmt: skip


def goal_team(blueprint: Blueprint, goal: str) -> list[dict[str, Any]]:
    if blueprint.domain.team is None:
        return []
    name = f"متخصص {blueprint.domain.name_ar}"
    return [_member("specialist", "micro", name, goal, blueprint.domain.team, "goal_request",
                    references=offered(blueprint))]  # fmt: skip


def handoff_member(
    team: TeamTemplate, goal: str, skills: Sequence[str], unit: UnitRef
) -> dict[str, Any]:
    """متخصص خطوة اعتُمد تحويلها (T-204): باسمها ووحدتها، وبالمهارات التي اختارها إنسان. بلا مرجع:
    لم يُسجل له مرجع، وما ليس في القائمة مرفوض."""
    member = _member("specialist", "micro", goal, goal, team, "approved_handoff", unit=unit)
    return member | {"skills": list(skills)}


def owners(snapshot: GapSnapshot) -> dict[str, UnitRef]:
    """المعيار ← الوحدة الأكثر ممارسات مربوطة ببنوده؛ التعادل بالرمز."""
    votes: dict[str, Counter[UnitRef]] = defaultdict(Counter)
    for link in snapshot.practice_links:
        unit = snapshot.practice_units.get(link["practice"])
        criterion = snapshot.criterion_codes.get(link["node_code"])
        if unit is not None and criterion is not None:
            votes[criterion][unit] += 1
    return {c: min(v, key=lambda u: (-v[u], natural_key(u.code))) for c, v in votes.items()}


def advisor_team(
    blueprint: Blueprint,
    snapshot: GapSnapshot,
    max_members: int,
    governing: Collection[str] = (),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """``(members, deferred)``."""
    team = blueprint.domain.team
    if team is None:  # pragma: no cover - قالب الاستشاري هو التميز وله فرقة
        return [], []
    owner, allowed = owners(snapshot), offered(blueprint, governing)
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for gap in snapshot.gaps:
        if gap["criterion_key"] is None:  # فجوة على الإطار كله: للاستشاري
            continue
        criterion = str(gap["criterion_key"]).rsplit(":", 1)[-1]
        unit = owner.get(criterion)
        groups[("unit", unit.code) if unit else ("criterion", criterion)].append(gap)
    units = {u.code: u for u in owner.values()}

    def rank(item: tuple[tuple[str, str], list[Mapping[str, Any]]]) -> tuple[Any, ...]:
        (kind, code), gaps = item
        return (min(SEVERITY[g["severity"]] for g in gaps), kind != "unit", -len(gaps),
                natural_key(code))  # fmt: skip

    members = [
        _member(
            "advisor",
            "macro",
            "الاستشاري المؤسسي",
            "قراءة تغطية الإطار كله وفجواته وتوزيعها على المتخصصين",
            team,
            "macro_synthesis",
            gap_ids=[g["id"] for g in snapshot.gaps if g["criterion_key"] is None],
            references=allowed,
        )
    ]
    deferred = []
    for (kind, code), gaps in sorted(groups.items(), key=rank):
        criteria = {str(g["criterion_key"]).rsplit(":", 1)[-1] for g in gaps}
        ids = [str(g["id"]) for g in gaps]
        if len(members) >= max_members:
            deferred.append({"unit_code": code if kind == "unit" else None,
                             "criterion_codes": sorted(criteria, key=natural_key),
                             "gap_ids": sorted(ids)})  # fmt: skip
            continue
        unit = units[code] if kind == "unit" else None
        name = f"متخصص {unit.name_ar}" if unit else f"متخصص المعيار {code}"
        members.append(_member(
            f"{kind}_{len(members)}", "micro", name,
            "متابعة أدلة المعايير المسندة إليه ورصد فجواتها وصياغة مسوداتها للمراجعة", team,
            f"open_gaps_in_{kind}", unit=unit, criteria=criteria, gap_ids=ids,
            references=allowed))  # fmt: skip
    return members, deferred


def template(
    member: Mapping[str, Any], *, code: str, framework_refs: Sequence[str]
) -> dict[str, Any]:  # fmt: skip
    """قالب ``AgentRegistry.register``. وضع التنفيذ ``dry_run`` لأن الوكيل ``L0`` (محاكاة؛
    DS-09.R003) [افتراض]. لا حقل نضج: السجل يضعه."""
    unit = member["unit"]
    return {
        "code": code, "name_ar": member["name_ar"], "goal_ar": member["goal_ar"],
        "pack": member["pack"], "skills": list(member["skills"]), "lens": member["lens"],
        "perimeter": "core",
        "placement": None if unit is None else {"organization_unit_id": unit["id"],
                                                "digital_role": member["name_ar"][:120],
                                                "mandate_refs": []},
        "supervisor_user_id": member["supervisor_user_id"], "framework_refs": list(framework_refs),
        "autonomy_level": START_LEVEL, "autonomy_mandate_ref": None,
        "execution_mode": "dry_run", "monthly_token_budget": None,
    }  # fmt: skip

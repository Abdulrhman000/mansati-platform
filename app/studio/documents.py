"""وثائق المصنع بعقديها ``agent-charter`` و ``agent-team-plan`` (مقترحا T-114؛ C22)، ومراحل البناء.

``wired`` يحجب المصنع كله حتى يضم المعماري العقدين وإجراءات التدقيق: لا وثيقة خارج عقد، ولا قرار بلا
سجل."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.engines.api import canonical_json
from app.shared.contracts import UnknownContractError, load_schema, validate
from app.studio.blueprints import Blueprint, subtasks_of
from app.studio.dryrun import DECISIONS, RECOMMENDED
from app.studio.record import Approval, Build

PLAN = "agent-team-plan"
SPEC = "agent-spec-draft"
CHARTER = "agent-charter"
ACTIONS = frozenset({
    "studio.build_created", "studio.build_updated", "studio.proposal_queued",
    "studio.proposal_ready", "studio.proposal_failed", "studio.proposal_decided",
    "studio.dry_run_completed", "studio.submitted", "studio.approved", "studio.rejected",
    "studio.deployed", "studio.deploy_rejected",
})  # fmt: skip
STAGES = {
    "goal": "الهدف", "discovery": "أسئلة السياسة", "charter": "الميثاق",
    "checks": "فحوص المحمّل", "dry_run": "التشغيل الجاف", "signature": "ختم الخطة وتقديمها",
    "supervisor_approval": "موافقة المشرفين", "management_approval": "اعتماد الإدارة",
    "deployment": "النشر",
}  # fmt: skip


def wired() -> bool:
    try:
        load_schema(PLAN)
        load_schema(CHARTER)
    except UnknownContractError:
        return False
    enum = load_schema("audit-event")["properties"]["action"]["enum"]
    return set(enum) >= ACTIONS


def spec_wired() -> bool:
    """عقد المواصفة ومصدرها في عقد الخطة (مقترحا T-204: ``agent-spec-draft`` و ``agent-team-plan``
    1.2.0)."""
    try:
        load_schema(SPEC)
    except UnknownContractError:
        return False
    properties = load_schema(PLAN)["properties"]
    return "agent_spec" in properties["source"]["enum"] and "spec" in properties


def study_wired() -> bool:
    """مصدر الدراسة في عقد الخطة (مقترح T-209-cont: ``agent-team-plan`` 1.3.0)."""
    properties = load_schema(PLAN)["properties"]
    return "rnd_study" in properties["source"]["enum"] and "study" in properties


def _member_fields() -> dict[str, Any]:
    fields: dict[str, Any] = load_schema(PLAN)["properties"]["members"]["items"]["properties"]
    return fields


def references_wired() -> bool:
    """هل يضم عقد الخطة مراجع العضو (``agent-team-plan`` 1.1.0)؟"""
    return "references" in _member_fields()


def specialists_wired() -> bool:
    reason = _member_fields()["invocation_reason"]["properties"]["code"]["enum"]
    return "advisory_specialist" in reason and references_wired()


def _member_view(member: Mapping[str, Any], agent_id: str | None) -> dict[str, Any]:
    """قبل ضم الحقل تبقى القائمة في الخطة المختومة وتُنفَّذ، ولا تظهر في الوثيقة."""
    hidden = () if references_wired() else ("references",)
    return {**{k: v for k, v in member.items() if k not in hidden}, "agent_id": agent_id}


def charter(
    blueprint: Blueprint, goal: str, subtask_ids: Sequence[str] | None,
    overlay: Mapping[str, Any] | None, answers: Mapping[str, str], decisions: Mapping[str, str],
    titles: Mapping[str, str],
) -> dict[str, Any]:  # fmt: skip
    """الميثاق كاملاً بنصوص قواعده: ما يُختم هو ما قرأه الإنسان، لا مرجع لقالب قد يتغير."""
    domain, text = blueprint.domain, overlay or {}
    dimensions: list[dict[str, Any]] = [
        {"id": d.id, "title_ar": d.title_ar, "class": "builtin", "rule_ar": d.rule_ar,
         "angle": d.angle} for d in blueprint.builtin]  # fmt: skip
    questions = []
    for q in domain.questions:
        chosen = q.option(answers[q.id]) if q.id in answers else None
        questions.append({
            "id": q.id, "title_ar": q.title_ar, "text_ar": q.text_ar, "angle": q.angle,
            "options": [{"id": o.id, "label_ar": o.label_ar, "recommended": o.id == q.recommended}
                        for o in q.options],
            "answer": None if chosen is None else chosen.id})  # fmt: skip
        if chosen is not None:
            dimensions.append({"id": q.id, "title_ar": q.title_ar, "class": "policy",
                               "rule_ar": chosen.rule_ar, "angle": q.angle})  # fmt: skip
    for case_id, choice in sorted(decisions.items()):
        dimensions.append({"id": case_id, "title_ar": titles[case_id], "class": "discovered",
                           "rule_ar": DECISIONS[choice], "angle": None})  # fmt: skip
    return {
        "domain": domain.id, "domain_name_ar": domain.name_ar,
        "blueprint_version": blueprint.version, "goal_ar": goal,
        "persona_ar": text.get("persona_ar", domain.persona_ar),
        "steps_ar": list(text.get("steps_ar", domain.steps_ar)),
        "constraints_ar": list(text.get("constraints_ar", [])),
        "failure_criteria_ar": list(text.get("failure_criteria_ar", domain.failure_criteria_ar)),
        "subtasks": [t.model_dump() for t in subtasks_of(blueprint, subtask_ids)],
        "tools": [], "dimensions": dimensions, "questions": questions,
        "llm_assisted": overlay is not None,
    }  # fmt: skip


def seal(build_id: UUID, revision: int, body: Mapping[str, Any], signed_by: UUID) -> str:
    """بصمة SHA-256 على الخطة كاملة وهوية من ختمها. ختم محتوى لا توقيع بمفتاح: توقيع Ed25519 في
    V1.1 [افتراض]."""
    document = {"id": str(build_id), "revision": revision, "signed_by": str(signed_by),
                "body": body}  # fmt: skip
    return hashlib.sha256(canonical_json(document)).hexdigest()


def stages(b: Build, approvals: Sequence[Approval]) -> list[dict[str, str]]:
    """حالة كل مرحلة من ``STAGES``: ``done`` أو ``current`` أو ``pending`` أو ``rejected``."""
    unanswered = any(q["answer"] is None for q in b.body["charter"]["questions"])
    report = b.body["dry_run"]
    supervisors = {a.decided_by for a in approvals
                   if a.kind == "supervisor" and a.decision == "approved"}  # fmt: skip
    managed = any(a.kind == "management" and a.decision == "approved" for a in approvals)
    sealed = b.status in ("submitted", "rejected", "deployed")
    refused = {f"{a.kind}_approval" for a in approvals if a.decision == "rejected"}
    done = {
        "goal": True, "discovery": not unanswered, "charter": not unanswered,
        "checks": report is not None, "dry_run": report is not None and not report["unresolved"],
        "signature": sealed, "supervisor_approval": sealed and supervisors >= b.supervisors,
        "management_approval": sealed and managed, "deployment": b.status == "deployed",
    }  # fmt: skip
    first = next((k for k in STAGES if not done[k]), None)
    out = []
    for key, name in STAGES.items():
        state = "done" if done[key] else "current" if key == first else "pending"
        if key in refused:
            state = "rejected"
        elif b.status == "rejected" and state == "current":
            state = "pending"
        out.append({"id": key, "name_ar": name, "state": state})
    return out


def stamp(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _text(value: UUID | None) -> str | None:
    return None if value is None else str(value)


def _proposal(value: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """رسالة الانتظار وموعده بعد أن يضمهما العقد (1.4.0 المقترح)؛ وقبله ``code`` وحده."""
    if value is None:
        return None
    known = load_schema(PLAN)["properties"]["proposal"]["properties"]
    return {k: v for k, v in value.items() if k in known}


def view(
    tenant_id: UUID, b: Build, approvals: Sequence[Approval],
    spec: Mapping[str, Any] | None = None, study: Mapping[str, Any] | None = None,
) -> dict[str, Any]:  # fmt: skip
    agents = b.agent_ids or {}
    document = {
        "id": str(b.id), "tenant_id": str(tenant_id), "source": b.source, "status": b.status,
        "revision": b.revision, "seal": b.seal, "framework": b.body["framework"],
        "charter": b.body["charter"],
        "members": [_member_view(m, agents.get(m["key"])) for m in b.body["members"]],
        "deferred": b.body["deferred"], "dry_run": b.body["dry_run"],
        "proposal": _proposal(b.proposal), "stages": stages(b, approvals),
        "approvals": [{"kind": a.kind, "decision": a.decision, "reason": a.reason,
                       "decided_by": str(a.decided_by), "decided_at": stamp(a.decided_at)}
                      for a in approvals],
        "created_by": str(b.created_by), "created_at": stamp(b.created_at),
        "updated_at": stamp(b.updated_at), "submitted_by": _text(b.submitted_by),
        "submitted_at": stamp(b.submitted_at), "deployed_by": _text(b.deployed_by),
        "deployed_at": stamp(b.deployed_at),
    }  # fmt: skip
    if spec is not None:
        document["spec"] = dict(spec)
        validate(SPEC, document["spec"])
    if study is not None:
        document["study"] = dict(study)
    validate(CHARTER, document["charter"])
    validate(PLAN, document)
    return document


def decision_options() -> list[dict[str, Any]]:
    return [{"id": k, "rule_ar": v, "recommended": k == RECOMMENDED} for k, v in DECISIONS.items()]

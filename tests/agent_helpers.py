"""أدوات اختبار سجل الوكلاء (T-017): Manifests وتعريفات وكلاء صالحة، وفريق مترابط من ثلاث مراحل."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

from app.agents.manifest import SkillCatalog, SkillManifest
from app.policy.capability.entitlement import Decision

EVIDENCE = "urn:mansati:contracts:evidence-item:v1"
DRAFT = "urn:mansati:contracts:draft-section:v1"
ISSUES = "skills/excellence/core_issues.output"
BENCH = "skills/excellence/benchmark.output"


def manifest_doc(skill_id: str, **over: Any) -> dict[str, Any]:
    """Manifest حتمي صالح بعقد ``skill-manifest``؛ ``over`` يعدّل حقوله."""
    doc: dict[str, Any] = {
        "id": skill_id,
        "version": "1.0.0",
        "pack": skill_id.split(".", 1)[0],
        "kind": "deterministic",
        "lens": "micro",
        "perimeter": "core",
        "stage": "think",
        "engine_ref": "trial.weighted_sum",
        "inputs_schema": EVIDENCE,
        "outputs_schema": DRAFT,
        "allowed_tools": [],
        "data_scope": "criterion",
        "requires_human_approval": True,
        "autonomy_max": "L0",
        "requires_capability": "excellence.draft",
        "owner": "excellence-pack",
    }
    return doc | over


def skill(skill_id: str, **over: Any) -> SkillManifest:
    return SkillManifest.from_document(manifest_doc(skill_id, **over))


def team_docs() -> list[dict[str, Any]]:
    """فريق مترابط: القضايا (فكّر) ← المقارنة (راجع) ← الصياغة (نفّذ)."""
    return [
        manifest_doc("excellence.core_issues", outputs_schema=ISSUES),
        manifest_doc(
            "excellence.benchmark", stage="review", inputs_schema=ISSUES, outputs_schema=BENCH
        ),
        manifest_doc(
            "excellence.draft_section",
            stage="execute",
            kind="llm_assisted",
            engine_ref=None,
            inputs_schema=BENCH,
        ),
    ]


def team_catalog(*extra: dict[str, Any]) -> SkillCatalog:
    return SkillCatalog([SkillManifest.from_document(d) for d in [*team_docs(), *extra]])


def write_catalog(directory: Path, docs: list[dict[str, Any]]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for doc in docs:
        (directory / f"{doc['id']}.json").write_text(json.dumps(doc), encoding="utf-8")
    return directory


TEAM = ["excellence.core_issues", "excellence.benchmark", "excellence.draft_section"]


def agent_template(supervisor: UUID, **over: Any) -> dict[str, Any]:
    """قالب وكيل كما يمرره المصنع إلى ``register`` (بلا الحقول التي يملؤها السجل)."""
    base: dict[str, Any] = {
        "code": "EXC-001",
        "name_ar": "مستشار التميز",
        "goal_ar": "تحليل فجوات معيار القيادة",
        "pack": "excellence",
        "skills": list(TEAM),
        "lens": "micro",
        "perimeter": "core",
        "placement": None,
        "supervisor_user_id": str(supervisor),
        "maturity_level": "L0",
        "framework_refs": [],
        "autonomy_level": "L0",
        "autonomy_mandate_ref": None,
        "execution_mode": "dry_run",
        "monthly_token_budget": None,
    }
    return base | over


def allow_all(name: str) -> Decision:
    return Decision(True, "allowed")

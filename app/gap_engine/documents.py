"""وثيقتا ``gap`` 1.0.0 و ``coverage-result`` 1.1.0 من سجلي القرار (C5، T-108؛ Q-284، Q-286).

الوثائق تُبنى عند القراءة من السجلين ولا تُحفظ نسخة ثانية. ``output_hash`` في ``coverage-result`` بصمة
``criteria`` كاملة كما حُسبت، لا بصمة ما يراه نطاق القارئ.

``suspended_evidence_ids`` (``gap`` 1.1.0، المقترح في ``.pr/phase-a-changed-evidence-contracts.md``)
لا يظهر في الوثيقة حتى يضمه العقد؛ وقائمة الموقوف وأثره في رد التشغيل نفسه لا ينتظرانه.

``basis`` وعددا المغطى والمقاس (``coverage-result`` 1.2.0، المقترح في
``.pr/phase-a-sourced-weights-contracts.md``) كذلك؛ و ``coverage_summary`` في رد التشغيل لا ينتظرها.

**العقود:** ``wired`` يتحقق أن ``gap`` موجود وأن ``coverage-result`` بلغ 1.1.0 (المقترح في
``.pr/phase-a-gap-engine-contracts.md``)؛ وإلا فلا تشغيل ولا قراءة (409)، فلا وثيقة خارج عقد.
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Mapping
from typing import Any
from uuid import UUID

from app.engines.api import DecisionRecord, canonical_json, natural_key
from app.shared.contracts import UnknownContractError, load_schema


def wired() -> bool:
    try:
        load_schema("gap")
    except UnknownContractError:
        return False
    return "decision_record_id" in load_schema("coverage-result")["properties"]


def _has_suspended() -> bool:
    return "suspended_evidence_ids" in load_schema("gap")["properties"]


def _has_basis() -> bool:
    return "basis" in load_schema("coverage-result")["properties"]


def _basis(node: Mapping[str, Any]) -> str | None:
    """سجلات ما قبل ``coverage.weighted`` 1.2.0 كلها بأوزان."""
    basis: str | None = node.get("basis", None if node["coverage"] is None else "weighted")
    return basis


COUNT_AR = (
    "البنود المستوفاة كل متطلبات أدلتها: {covered} من {measured}. هذا عدد بنود لا درجة، ولا توقع"
    " لنتيجة جائزة."
)
UNWEIGHTED_AR = " لم ينشر مصدر الإطار أوزاناً لكل المستويات، فلا نسبة كلية موزونة."


def coverage_summary(gaps: DecisionRecord, keys: Collection[str] | None = None) -> dict[str, Any]:
    """العدد الصريح والبنود المغطاة وغير المغطاة والمقاسة، ضمن معايير القارئ. البند الذي بلا أوزان
    منشورة يظهر هنا وإن كانت ``coverage`` في الوثيقة ``null``."""
    coverage = gaps.inputs["coverage"]
    place = {c["code"]: c["criterion_key"] for c in gaps.inputs["criteria"]}
    nodes = [n for n in coverage["nodes"] if keys is None or place[n["code"]] in keys]
    own = [n for n in nodes if n["requirements"]]
    covered = [n["code"] for n in own if all(r["satisfied"] for r in n["requirements"])]
    unweighted = any(_basis(n) in ("count", "unweighted") for n in nodes) or (
        _basis(coverage) == "unweighted")  # fmt: skip
    message = COUNT_AR.format(covered=len(covered), measured=len(own))
    return {"basis": _basis(coverage) if keys is None else None,
            "covered_criteria": len(covered), "measured_criteria": len(own),
            "covered_codes": covered,
            "uncovered_codes": [n["code"] for n in own if n["code"] not in covered],
            "measured_codes": [n["code"] for n in nodes if _basis(n) is not None],
            "message_ar": message + (UNWEIGHTED_AR if unweighted else "")}  # fmt: skip


def timestamp(record: DecisionRecord) -> str:
    return str(record.to_contract()["computed_at"])


def gap_documents(
    gaps: DecisionRecord, keys: Collection[str] | None = None
) -> list[dict[str, Any]]:
    """الفجوات بترتيب أولويتها. ``keys`` مفاتيح المعايير التي يراها القارئ؛ ``None`` الكل، ومعها
    فجوات الإطار التي لا معيار لها."""
    extra = set() if _has_suspended() else {"suspended_evidence_ids"}
    return [
        {"tenant_id": str(gaps.tenant_id),
         "framework_version_id": gaps.output["framework_version_id"],
         "decision_record_id": str(gaps.id), "computed_at": timestamp(gaps),
         **{k: v for k, v in g.items() if k not in extra}}
        for g in gaps.output["gaps"]
        if keys is None or g["criterion_key"] in keys
    ]  # fmt: skip


def _short(gap: Mapping[str, Any]) -> dict[str, Any]:
    entry = {"gap_id": gap["id"], "type": gap["type"]}
    return entry | {k: gap[k] for k in ("requirement_id", "period") if gap[k] is not None}


def _criteria(gaps: DecisionRecord) -> dict[str, dict[str, Any]]:
    """مفتاح المعيار ← عنصره في ``criteria``. المعيار بند ``criterion``، أو بند بلا معيار فوقه (محور
    أو مسرّع أو نتيجة)، وبقية البنود تحت معيارها مسطحة بالرمز."""
    coverage = {n["code"]: n for n in gaps.inputs["coverage"]["nodes"]}
    facts = sorted(gaps.inputs["criteria"], key=lambda c: natural_key(c["code"]))
    by_node: dict[str, list[dict[str, Any]]] = {}
    for g in gaps.output["gaps"]:
        if g["node_code"] is not None:
            by_node.setdefault(g["node_code"], []).append(_short(g))
    out: dict[str, dict[str, Any]] = {}

    def entry(c: Mapping[str, Any], id_field: str) -> dict[str, Any]:
        node = coverage[c["code"]]
        extra = {"basis": _basis(node)} if _has_basis() else {}
        return {id_field: c["node_id"], "code": c["code"], "coverage": node["coverage"], **extra,
                "evidence_item_ids": node["evidence_item_ids"],
                "gaps": by_node.get(c["code"], [])}  # fmt: skip

    owns = {c["code"]: c["criterion_key"].partition(":")[2] == c["code"] for c in facts}
    for c in facts:
        if owns[c["code"]]:
            out[c["criterion_key"]] = {**entry(c, "criterion_id"), "subcriteria": []}
    for c in facts:
        if not owns[c["code"]]:
            out[c["criterion_key"]]["subcriteria"].append(entry(c, "subcriterion_id"))
    return out


def coverage_document(
    run_id: UUID, coverage: DecisionRecord, gaps: DecisionRecord,
    keys: Collection[str] | None = None,
) -> dict[str, Any]:  # fmt: skip
    criteria = _criteria(gaps)
    whole: Any = list(criteria.values())  # العقد: بصمة ``criteria`` نفسها لا غلافها
    counts: dict[str, Any] = {}
    if _has_basis():
        summary = coverage_summary(gaps, keys)
        counts = {k: summary[k] for k in ("basis", "covered_criteria", "measured_criteria")}
    digest = hashlib.sha256(canonical_json(whole)).hexdigest()
    return {
        "id": str(run_id), "tenant_id": str(gaps.tenant_id),
        "framework_version_id": gaps.output["framework_version_id"],
        "engine_version": gaps.engine_version, "computed_at": timestamp(gaps),
        "input_hash": gaps.input_hash, "output_hash": digest,
        "decision_record_id": str(coverage.id),
        "coverage": gaps.inputs["coverage"]["coverage"] if keys is None else None,
        **counts,
        "criteria": [c for k, c in criteria.items() if keys is None or k in keys],
    }  # fmt: skip

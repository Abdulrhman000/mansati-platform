"""«ماذا لو» على الجاهزية (C30، T-211؛ DS-08.R006): ماذا لو اعتُمد دليل لهذه المتطلبات؟

المدخل مدخل ``coverage.weighted`` المحفوظ في آخر تشغيل، ومعه دليل فرضي لكل متطلب مختار، والمحرك هو
نفسه بلا سجل (``EngineHub.simulate``). لا يُقبل من القارئ رقم. ومن يرى بعض معايير الإطار لا
تُحسب له: الناتج رقم الإطار كله.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from copy import deepcopy
from typing import Any
from uuid import NAMESPACE_OID, UUID, uuid5

from app.cockpit.atlas import trace
from app.cockpit.base import CockpitConflict, CockpitInvalid
from app.cockpit.cards import ISO, NO_RATIO, NOT_RUN, STALE, UNWEIGHTED, outdated
from app.framework.api import PublishedFramework
from app.gap_engine.api import GapNotFound, GapService
from app.policy.api import Subject
from app.shared.tenancy import Connection

ENGINE = "coverage.weighted"
MAX_CHOSEN = 200
KEPT = "لا يتغير بهذه المحاكاة: فترات النتائج الناقصة، والفجوات غير المتطلبات، وحال الأدلة نفسها"


def readiness(
    gaps: GapService, conn: Connection, subject: Subject, fw: PublishedFramework,
    chosen: Collection[UUID],
) -> dict[str, Any]:  # fmt: skip
    """``conn`` داخل ``tenant_scope``."""
    wanted = {str(i) for i in chosen}
    if not 1 <= len(wanted) <= MAX_CHOSEN:
        raise CockpitInvalid("requirements", f"اختر من متطلب واحد إلى {MAX_CHOSEN}")
    try:
        view = gaps.latest(conn, subject, fw.id)
    except GapNotFound:
        raise CockpitConflict("gaps_not_computed", NOT_RUN) from None
    if view["partial"]:
        raise CockpitConflict("partial_reader", "المحاكاة تُظهر رقم الإطار كله، ونطاقك يغطي بعض "
                              "معاييره؛ يشغلها من يقرأ معايير الإطار كلها")  # fmt: skip
    if outdated(view):
        raise CockpitConflict("gaps_outdated", STALE)
    system = Subject.for_system(subject.tenant_id, subject.license_state)
    base = gaps.hub.get(conn, system, UUID(view["coverage"]["decision_record_id"]))
    if gaps.hub.engine(ENGINE).version != base.engine_version:
        raise CockpitConflict("engine_changed", "آخر حساب بإصدار أقدم من المحرك؛ أعد حساب الفجوات")
    inputs, unknown, same = _supposed(base.inputs, wanted)
    if unknown:
        raise CockpitInvalid("unknown_requirement", "متطلب ليس في آخر حساب لهذا الإطار")
    made = gaps.hub.simulate(system, ENGINE, inputs)
    before, after = base.output, made.output
    old = {n["code"]: n for n in before["nodes"]}
    iso = fw.framework_type == ISO
    return {
        "framework_id": str(fw.id), "name_ar": fw.name_ar, "simulation": trace(made),
        "base": {"decision_record_id": str(base.id), "computed_at": view["computed_at"]},
        "chosen": len(wanted), "already_satisfied": len(same), "unchanged_ar": KEPT,
        "covered_criteria": {"before": before["covered_criteria"],
                             "after": after["covered_criteria"]},
        "measured_criteria": after["measured_criteria"],
        "coverage": {"before": None if iso else before["coverage"],
                     "after": None if iso else after["coverage"],
                     "reason_ar": NO_RATIO if iso else
                     UNWEIGHTED if after["coverage"] is None else None},
        "nodes": [{"code": n["code"], "satisfied_before": _met(old[n["code"]]),
                   "satisfied_after": _met(n), "requirements": len(n["requirements"])}
                  for n in after["nodes"] if _met(n) != _met(old[n["code"]])],
    }  # fmt: skip


def _supposed(
    given: Mapping[str, Any], wanted: Collection[str]
) -> tuple[dict[str, Any], set[str], set[str]]:
    """(المدخل بأدلته الفرضية، ما ليس فيه، المستوفى من قبل)."""
    inputs = deepcopy(dict(given))
    left, same = set(wanted), set()
    for r in (r for n in inputs["nodes"] for r in n["requirements"]):
        if r["requirement_id"] not in wanted:
            continue
        left.discard(r["requirement_id"])
        if r["approved_evidence_ids"] and (r["baseline_evidence_ids"]
                                           or not r["requires_baseline"]):  # fmt: skip
            same.add(r["requirement_id"])
            continue
        supposed = str(uuid5(NAMESPACE_OID, f"what-if:{r['requirement_id']}"))
        r["approved_evidence_ids"] = [*r["approved_evidence_ids"], supposed]
        if r["requires_baseline"]:
            r["baseline_evidence_ids"] = [*r["baseline_evidence_ids"], supposed]
    return inputs, left, same


def _met(node: Mapping[str, Any]) -> int:
    return sum(bool(r["satisfied"]) for r in node["requirements"])

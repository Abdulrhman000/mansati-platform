"""رادار الفجوات (C23 ← C18، T-115؛ DS-03.R018، DS-03.R025؛ Q-291 البندان 3 و 8، Q-297).

مستهلك حتمي لـ ``gap.run_completed``: يقارن سجل ``gap.detect`` بما رآه من قبل، ويرفع
مقترحاً لكل فجوة:
- **جديدة** (``gap_new``): معرّفها الثابت لم يُر من قبل.
- **ازدادت شدتها** (``gap_worsened``) عما في آخر مقترح لها: يحل المقترح الجديد محل القائم
  إن كان بلا بت.
- **عادت** (``gap_returned``): غابت في تشغيل سابق وقد بُتّ في مقترحها.
والإنذار المبكر (``kpi.early_warning``) مثلها بلا شدة: ليس فجوة (Q-297).

**لا تكرار:** الحالة بمعرّف الفجوة، ومقترح قائم واحد لكل موضوع يفرضه فهرس القاعدة. فجوة رُفض مقترحها
لا تعود ما لم تشتد أو تغب ثم تعود. ونسخة إطار جديدة لا تعيد الإنذار (``versions``). والفجوة
التي تزول وبندها قائم لا يُغلق مقترحها آلياً: ``still_observed`` يصير
``false`` والإنسان يقرر.

**الصلاحية:** التشغيل طلبه إنسان بصلاحيته، والرادار فاعل نظام يقرأ سجلي القرار وحدهما
(``decision_record.read``) ويرفع (``advisor.proposal.raise``)، بلا ``evidence.read`` وبلا بت.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.advisor import record
from app.advisor.documents import register_for, wired, wired_versions
from app.advisor.record import ACTIVE, Draft, Seen, Sighting
from app.advisor.versions import Place, follow, place_of
from app.audit.api import Actor, append, subscribe_in
from app.engines.api import DecisionRecord, EngineHub
from app.gap_engine.api import RUN_COMPLETED_EVENT, GapRunCompleted
from app.policy.api import Resource, Subject, require
from app.shared.tenancy import Connection

SUBSCRIBER = "advisor.gap_radar"
ACTOR = Actor(type="system", id=SUBSCRIBER)
RANK = {None: 0, "low": 1, "medium": 2, "high": 3}
_runtime: tuple[EngineHub, Any] | None = None


class RadarNotConfigured(RuntimeError):  # noqa: N818 - اسم الحالة
    """العامل لم يحقن المركز وحالة الرخصة بعد؛ التسليم يُعاد لاحقاً."""


def configure(hub: EngineHub | None, licensing: Any = None) -> None:
    global _runtime
    _runtime = None if hub is None else (hub, licensing)


def _lens(units: set[str]) -> tuple[str, UUID | None]:
    """عدسة المقترح: وحدة واحدة ← ``micro`` بها، وإلا ``macro`` (لا وحدة معروفة، أو عدة وحدات)."""
    return ("micro", UUID(next(iter(units)))) if len(units) == 1 else ("macro", None)


def gap_drafts(gaps: DecisionRecord, framework_id: UUID) -> Iterator[Draft]:
    """مقترح ``gap_new`` لكل فجوة في السجل؛ ``scan`` يختار منها ويصحح نوعها."""
    unit = {e["evidence_item_id"]: e["unit_id"] for e in gaps.inputs["evidence"]}
    for g in gaps.output["gaps"]:
        refs = [s["ref"] for s in g["sources"] if s["kind"] == "evidence_item"]
        held = g.get("suspended_evidence_ids", [])  # سجل قبل gap.detect 1.2.0 بلا الحقل
        units = {unit.get(i) for i in (*refs, *g["evidence_item_ids"], *held)}
        units |= {s["ref"] for s in g["sources"] if s["kind"] == "organization_unit"}
        lens, unit_id = _lens({u for u in units if u is not None})
        yield Draft(
            subject_id=UUID(g["id"]), kind="gap_new", code=g["type"], lens=lens,
            decision_record_id=gaps.id, engine_id=gaps.engine_id,
            engine_version=gaps.engine_version, severity=g["severity"],
            detail={"sources": g["sources"], "reason": g["reason"], "period": g["period"],
                    "suspended": len(held), "suggested": bool(g.get("suggestion"))},
            evidence_item_ids=[UUID(i) for i in g["evidence_item_ids"]],
            framework_id=framework_id, criterion_key=g["criterion_key"],
            node_code=g["node_code"], unit_id=unit_id,
        )  # fmt: skip


def warning_drafts(watch: DecisionRecord, framework_id: UUID) -> Iterator[Draft]:
    for w in watch.output["warnings"]:
        lens, unit_id = _lens({w["unit_id"]} - {None})
        item = w["evidence_item_id"]
        facts = [
            {"key": key, "period": period, "value": plain(value), "evidence_item_ids": [item]}
            for key, period, value in (
                ("first", w["first"]["period"], w["first"]["value"]),
                ("last", w["last"]["period"], w["last"]["value"]), ("target", None, w["target"]))
        ]  # fmt: skip
        yield Draft(
            subject_id=UUID(w["id"]), kind="early_warning", code=w["kind"], lens=lens,
            decision_record_id=watch.id, engine_id=watch.engine_id,
            engine_version=watch.engine_version,
            detail={"sources": [{"kind": "kpi_series", "ref": w["series_id"]},
                                {"kind": "evidence_item", "ref": item}],
                    "facts": facts, "period": w["last"]["period"]},
            evidence_item_ids=[UUID(item)], framework_id=framework_id,
            criterion_key=w["criterion_key"], node_code=w["node_code"], unit_id=unit_id,
        )  # fmt: skip


def plain(value: object) -> str:
    """الرقم كما في مصدره بصيغة العقد: لا أسّ ولا تقريب."""
    return format(Decimal(str(value)), "f")


def verdict(d: Draft, before: Seen | None) -> str | None:
    """نوع المقترح، أو ``None`` لما سبق رفعه ولم يتغير."""
    if before is None:
        return d.kind
    if not before.present and before.status not in ACTIVE:
        return "gap_returned" if d.kind == "gap_new" else d.kind
    if before.criterion_key != d.criterion_key and before.status in ACTIVE:
        return d.kind  # انتقل البند إلى معيار آخر: قارئه تغيّر
    if RANK[d.severity] > RANK[before.severity]:
        return "gap_worsened"
    return None


def scan(
    conn: Connection, system: Subject, hub: EngineHub, event: GapRunCompleted, now: datetime
) -> dict[str, int]:
    """داخل معاملة المستأجر. يعيد عدد المرفوع بنوعه."""
    tenant = system.tenant_id
    require(system, "advisor.proposal.raise", Resource("proposal", tenant))
    framework_id, run_id = UUID(event.framework_id), UUID(event.run_id)
    gaps = hub.get(conn, system, UUID(event.gap_record_id))
    before = record.seen(conn, framework_id)
    track = follow(conn, before, UUID(str(gaps.output["framework_version_id"])))
    places: dict[UUID, Place] = {}
    drafts = []
    for g, d in zip(gaps.output["gaps"], gap_drafts(gaps, framework_id), strict=True):
        place = place_of(g)
        subject = track.subject(d.subject_id, place, before)
        places[subject] = place
        drafts.append(replace(d, subject_id=subject))
    if event.watch_record_id is not None:
        watch = hub.get(conn, system, UUID(event.watch_record_id))
        drafts += warning_drafts(watch, framework_id)
    raised: dict[str, int] = {}
    found: dict[UUID, Sighting] = {}
    for d in drafts:
        old = before.get(d.subject_id)
        kind = verdict(d, old)
        if kind is None and old is not None:
            changed = track.version_no if d.subject_id in track.changed else old.changed_version_no
            found[d.subject_id] = Sighting(old.proposal_id, places.get(d.subject_id), changed)
            continue
        detail: Mapping[str, Any] = d.detail
        if kind == "gap_worsened" and old is not None:
            detail = {**detail, "previous_severity": old.severity}
        new = replace(d, kind=kind or d.kind, detail=detail)
        proposal = record.insert(
            conn, tenant, new, *register_for(new.lens), now,
            replaces=record.active(conn, d.subject_id),
            supersedes=None if old is None else old.proposal_id,
        )  # fmt: skip
        found[d.subject_id] = Sighting(proposal, places.get(d.subject_id))
        raised[new.kind] = raised.get(new.kind, 0) + 1
    record.observe(conn, tenant, framework_id, run_id, now, found, track.version_id)
    if raised:
        details: dict[str, Any] = {
            "framework_id": event.framework_id, "gap_record_id": event.gap_record_id,
            "watch_record_id": event.watch_record_id, "raised": raised}  # fmt: skip
        append(conn, tenant_id=tenant, actor=ACTOR, action="advisor.proposals_raised",
               resource_type="gap_run", resource_id=event.run_id, details=details,
               now=now)  # fmt: skip
    gone = track.removed - found.keys()
    if gone and track.version_no is not None and wired_versions():
        closed = record.close_removed(conn, list(gone), track.version_no, now)
        if closed:
            details = {"framework_id": event.framework_id, "version_no": track.version_no,
                       "reason": record.NODE_REMOVED,
                       "proposal_ids": [str(i) for i in closed]}  # fmt: skip
            append(conn, tenant_id=tenant, actor=ACTOR, action="advisor.proposals_closed",
                   resource_type="gap_run", resource_id=event.run_id, details=details,
                   now=now)  # fmt: skip
    return raised


def on_run(ctx: Any, event: Any) -> None:
    """قبل ضم العقد: لا أثر، والحالة تبقى فارغة فيرفع أول تشغيل بعده كل القائم."""
    if not wired():
        return
    if _runtime is None:
        raise RadarNotConfigured("رادار الفجوات غير مهيأ في العامل")
    hub, licensing = _runtime
    system = Subject.for_system(ctx.tenant_id, licensing.state_for(ctx.tenant_id))
    scan(ctx.conn, system, hub, event.payload, ctx.now)


def install(registry: Any) -> None:
    subscribe_in(registry, SUBSCRIBER, (RUN_COMPLETED_EVENT,), on_run)

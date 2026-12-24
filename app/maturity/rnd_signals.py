"""مدخلات الإشارات الأربع من سجلات الجهة (C24، T-209؛ DS-09.R009). قراءة وترتيب، والحساب في المحرك.

كل الدوال داخل ``tenant_scope``: لا صف من جهة أخرى يصل إلى مقارنة (RLS)، ولا استدعاء نموذج
في أي منها.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.advisor.api import AgentProposal, AgentRun, agent_history, missing_data
from app.agents.api import AgentDefinition, list_agents
from app.framework.api import VersionChange, published_frameworks, version_change
from app.organization.api import current_graph, unit_ids
from app.shared.tenancy import Connection
from app.studio.api import AgentScope, agent_scopes

ENGINES = {"drift": "drift.detect", "framework_change": "framework.change",
           "bottleneck": "graph.bottleneck", "peer": "peer.compare"}  # fmt: skip
Content = Mapping[str, Any]


@dataclass(frozen=True)
class Candidate:
    """ما يُحسب لموضوع واحد: إشارته، ومفتاحه الثابت، ومدخلات محركه."""

    signal: str
    key: str
    inputs: Mapping[str, Any]
    agent_id: UUID | None = None
    unit_id: UUID | None = None


def limit(content: Content, name: str) -> Any:
    return content[name]["value"]


def unit_of(agent: AgentDefinition) -> UUID | None:
    unit = (agent.placement or {}).get("organization_unit_id")
    return None if unit is None else UUID(str(unit))


def _reviews(raised: list[AgentProposal]) -> list[dict[str, Any]]:
    """ما حكم فيه إنسان بالقبول أو الرفض. التأجيل ليس حكماً على الجودة (Q-336)."""
    return [{"id": str(p.id), "adverse": p.status == "rejected"}
            for p in raised if p.status in ("accepted", "rejected")]  # fmt: skip


def _runs(runs: list[AgentRun]) -> list[dict[str, Any]]:
    return [{"id": str(r.id), "adverse": r.outcome == "refused"} for r in runs]


def performance(
    conn: Connection, tenant_id: UUID, content: Content, today: date
) -> Iterator[Candidate]:
    """الانحراف والأقران: من سجلات التشغيل نفسها، في الفترة الحالية والتي قبلها مباشرة."""
    days = timedelta(days=int(Decimal(limit(content, "window_days"))))
    first, least = today - days + timedelta(days=1), limit(content, "min_records")
    now: dict[UUID, list[dict[str, Any]]] = {}
    agents = list_agents(conn, "deployed")
    for a in agents:
        old = agent_history(conn, a.id, first - days, first - timedelta(days=1))
        new = agent_history(conn, a.id, first, today)
        now[a.id] = _reviews(new[1])
        for metric, before, after in (
            ("rejection", _reviews(old[1]), now[a.id]),
            ("refusal", _runs(old[0]), _runs(new[0])),
        ):
            yield Candidate("drift", f"agent:{a.id}:{metric}", {
                "agent_id": str(a.id), "metric": metric, "before": before, "after": after,
                "min_records": least, "threshold": limit(content, "drift_points"),
            }, agent_id=a.id, unit_id=unit_of(a))  # fmt: skip
    yield from _peers(conn, tenant_id, content, agents, now)


def _peers(
    conn: Connection, tenant_id: UUID, content: Content, agents: list[AgentDefinition],
    now: Mapping[UUID, list[dict[str, Any]]],
) -> Iterator[Candidate]:  # fmt: skip
    """القرين [افتراض]: الحزمة والمهارات نفسها، في وحدة أخرى من المستوى الإداري نفسه."""
    levels = _levels(conn, tenant_id)
    for a in agents:
        unit = unit_of(a)
        level = None if unit is None else levels.get(unit)
        if level is None:
            continue
        peers = [p for p in agents if (other := unit_of(p)) is not None and other != unit
                 and levels.get(other) == level
                 and (p.pack, set(p.skills)) == (a.pack, set(a.skills))]  # fmt: skip
        if peers:
            yield Candidate("peer", f"agent:{a.id}", {
                "agent": {"agent_id": str(a.id), "reviews": now[a.id]},
                "peers": [{"agent_id": str(p.id), "reviews": now[p.id]} for p in peers],
                "min_records": limit(content, "min_records"),
                "threshold": limit(content, "peer_points"),
            }, agent_id=a.id, unit_id=unit)  # fmt: skip


def _levels(conn: Connection, tenant_id: UUID) -> dict[UUID, str]:
    ids = unit_ids(conn)
    graph = current_graph(conn, tenant_id)
    return {ids[c]: u.level for c, u in graph.units.items() if u.status != "inactive"}


def bottlenecks(conn: Connection, tenant_id: UUID, content: Content) -> Iterator[Candidate]:
    """وحدة ينقصها بيان (فجوة بيانات ما زالت ظاهرة)، ومن يعتمد عليها في الهيكل المعتمد."""
    missing, ids = missing_data(conn), unit_ids(conn)
    if not missing:
        return
    graph = current_graph(conn, tenant_id)
    active = {c for c, u in graph.units.items() if u.status != "inactive"}
    needs = {(k.from_code, k.to_code) if k.kind == "depends_on" else (k.to_code, k.from_code)
             for k in graph.links if k.kind in ("depends_on", "provides_to")
             and {k.from_code, k.to_code} <= active}  # fmt: skip
    drawn = {
        "nodes": [{"id": f"unit:{c}", "kind": "unit"} for c in sorted(active)],
        "edges": [{"source": f"unit:{a}", "target": f"unit:{b}", "kind": "needs"}
                  for a, b in sorted(needs) if a != b],
    }  # fmt: skip
    for code in sorted(active):
        if records := missing.get(ids[code]):
            yield Candidate("bottleneck", f"unit:{ids[code]}", {
                "graph": drawn, "focus": f"unit:{code}", "missing": [str(i) for i in records],
                "threshold": limit(content, "dependent_units"),
            }, unit_id=ids[code])  # fmt: skip


def latest_changes(conn: Connection, content: Content) -> Iterator[Candidate]:
    """فروق آخر نسخة منشورة من كل إطار: ما نُشر قبل اعتماد العتبات يُرصد هنا."""
    for fw in published_frameworks(conn):
        yield from framework_changes(conn, content, version_change(conn, fw.id))


def framework_changes(
    conn: Connection, content: Content, change: VersionChange | None
) -> Iterator[Candidate]:
    """كل وكيل منشور يعمل على الإطار: معاييره من خطته المنشورة، أو الإطار كله إن لم تسمِّ معياراً.
    ومن انتقل إلى النسخة الجديدة لا يُدرس."""
    if change is None:
        return
    scopes: dict[UUID, AgentScope] = agent_scopes(conn)
    for a in list_agents(conn, "deployed"):
        scope, refs = scopes.get(a.id), set(a.framework_refs)
        mine = scope is not None and scope.framework_id == change.framework_id
        if change.to_version_id in refs or not (mine or refs & change.version_ids):
            continue
        yield Candidate(
            "framework_change", f"agent:{a.id}:{change.framework_id}:{change.to_version}", {
                "agent_id": str(a.id), "framework_id": str(change.framework_id),
                "framework_code": change.framework_code, "from_version": change.from_version,
                "to_version": change.to_version,
                "changes": [{"criterion": c, "codes": list(codes)}
                            for c, codes in change.by_criterion.items()],
                "criteria": list(scope.criteria) if mine and scope is not None else [],
                "threshold": limit(content, "framework_nodes"),
            }, agent_id=a.id, unit_id=unit_of(a))  # fmt: skip

"""الإجراء الذي بُني الوكيل على مساره المعتمد (C22، C9، T-205-link؛ DS-07.R003، Q-337 البند 5).

يقرؤه من يشغّل وكيلاً ليمرر المعرّفين معاً إلى ``CallContext``، وتقرؤه البوابة لتفحص ما مُرر. المصدر
مواصفة الخطة المنشورة نفسها (T-204)، أو خطة وكيل سابق نُسخت في دراسة (T-209-cont)، لا استنتاج من مجال
الوكيل ولا من وحدته."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from app.shared.tenancy import Connection, tenant_scope


def procedure_of(conn: Connection, agent_id: UUID) -> UUID | None:
    """``None``: وكيل لم يُبن على مسار إجراء. ``conn`` داخل ``tenant_scope``."""
    row = conn.execute(
        "SELECT coalesce(b.body #>> '{spec,procedure_id}', b.body #>> '{study,procedure_id}')"
        " FROM studio.builds b, jsonb_each_text(b.agent_ids) e"
        " WHERE b.status = 'deployed' AND b.source IN ('agent_spec', 'rnd_study') AND e.value = %s",
        (str(agent_id),),
    ).fetchone()
    return None if row is None or row[0] is None else UUID(row[0])


@dataclass(frozen=True)
class AgentScope:
    """إطار الخطة المنشورة التي خرج منها الوكيل ومعايير عضويته فيها. بلا معايير: الإطار كله."""

    build_id: UUID
    framework_id: UUID
    criteria: tuple[str, ...]


def agent_scopes(conn: Connection) -> dict[UUID, AgentScope]:
    """نطاق كل وكيل نشره المصنع على إطار (فروق الأطر، T-209). ``conn`` داخل ``tenant_scope``."""
    rows = conn.execute(
        "SELECT e.value, b.id, b.body #>> '{framework,framework_id}', m.value -> 'criterion_codes'"
        " FROM studio.builds b CROSS JOIN jsonb_each_text(b.agent_ids) e"
        " CROSS JOIN jsonb_array_elements(b.body -> 'members') m"
        " WHERE b.status = 'deployed' AND m.value ->> 'key' = e.key"
        " AND b.body #>> '{framework,framework_id}' IS NOT NULL"
    ).fetchall()
    return {UUID(r[0]): AgentScope(r[1], UUID(r[2]), tuple(r[3] or ())) for r in rows}


class AgentProcedures:
    """``WorkLinks`` البوابة، باتصال قصير خاص كسجل الاستدعاء."""

    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def procedure_of(self, tenant_id: UUID, agent_id: UUID) -> UUID | None:
        with self._connect() as conn, tenant_scope(conn, tenant_id):
            return procedure_of(conn, agent_id)

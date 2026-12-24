"""الإجراء الذي بُني الوكيل على مساره المعتمد (C22، C9، T-205-link؛ DS-07.R003، Q-337 البند 5).

يقرؤه من يشغّل وكيلاً ليمرر المعرّفين معاً إلى ``CallContext``، وتقرؤه البوابة لتفحص ما مُرر. المصدر
مواصفة الخطة المنشورة نفسها (T-204)، لا استنتاج من مجال الوكيل ولا من وحدته."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.shared.tenancy import Connection, tenant_scope


def procedure_of(conn: Connection, agent_id: UUID) -> UUID | None:
    """``None``: وكيل لم يُبن على مسار إجراء. ``conn`` داخل ``tenant_scope``."""
    row = conn.execute(
        "SELECT b.body #>> '{spec,procedure_id}'"
        " FROM studio.builds b, jsonb_each_text(b.agent_ids) e"
        " WHERE b.status = 'deployed' AND b.source = 'agent_spec' AND e.value = %s",
        (str(agent_id),),
    ).fetchone()
    return None if row is None or row[0] is None else UUID(row[0])


class AgentProcedures:
    """``WorkLinks`` البوابة، باتصال قصير خاص كسجل الاستدعاء."""

    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def procedure_of(self, tenant_id: UUID, agent_id: UUID) -> UUID | None:
        with self._connect() as conn, tenant_scope(conn, tenant_id):
            return procedure_of(conn, agent_id)

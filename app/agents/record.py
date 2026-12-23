"""تعريف الوكيل وحفظه تحت RLS (C16، S9، T-017c؛ agent-definition، DS-09.R001، DS-11.R008).

``AgentDefinition.to_contract()`` وثيقة ``agent-definition`` بلا تحويل، يُتحقق منها قبل كل كتابة وبعد
كل قراءة. الحفظ (migrations/0025) على اتصال المستدعي داخل ``tenant_scope`` لمستأجره: RLS يخفي وكلاء
غيره، ومشرف من مستأجر آخر يرفضه المفتاح الأجنبي المركب.

**بلا تشفير حقول:** الحقول كلها ``internal`` إلا ``supervisor_user_id`` (``personal``)، وهو معرّف
مستخدم مستعار يُحفظ صريحاً كبقية مراجع المستخدمين (``role_assignments`` و ``audit.events``)؛ تشفيره
يكسر المفتاح الأجنبي الذي يضمن أن المشرف من المستأجر نفسه.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from app.shared.contracts import validate
from app.shared.tenancy import Connection

_FIELDS = (
    "tenant_id, id, code, name_ar, goal_ar, pack, skills, lens, perimeter, placement,"
    " supervisor_user_id, maturity_level, maturity_score, framework_refs, autonomy_level,"
    " autonomy_mandate_ref, execution_mode, monthly_token_budget, status, version, created_at,"
    " updated_at"
)
_VALUES = ", ".join(["%s"] * 22)
_INSERT = f"INSERT INTO agents.agent_definitions ({_FIELDS}) VALUES ({_VALUES})"  # noqa: S608
_SELECT = f"SELECT {_FIELDS} FROM agents.agent_definitions"  # noqa: S608 - أعمدة ثابتة
_UPDATE = (
    "UPDATE agents.agent_definitions SET status = %s, supervisor_user_id = %s, version = %s,"
    " updated_at = %s WHERE id = %s"
)


class AgentNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا وكيل بهذا المعرّف للمستأجر (أو هو لمستأجر آخر؛ RLS لا يفرّق بينهما)."""


def format_timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class AgentDefinition:
    id: UUID
    tenant_id: UUID
    code: str
    name_ar: str
    goal_ar: str | None
    pack: str
    skills: tuple[str, ...]
    lens: str
    perimeter: str
    placement: Mapping[str, Any] | None
    supervisor_user_id: UUID
    maturity_level: str
    maturity_score: float | None
    framework_refs: tuple[UUID, ...]
    autonomy_level: str
    autonomy_mandate_ref: str | None
    execution_mode: str
    monthly_token_budget: int | None
    status: str
    version: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_contract(cls, doc: Mapping[str, Any], updated_at: datetime) -> AgentDefinition:
        """من وثيقة متحقق منها بعقدها؛ ``created_at`` بصيغة العقد."""
        created = datetime.fromisoformat(doc["created_at"].replace("Z", "+00:00"))
        return cls(
            id=UUID(doc["id"]), tenant_id=UUID(doc["tenant_id"]), code=doc["code"],
            name_ar=doc["name_ar"], goal_ar=doc.get("goal_ar"), pack=doc["pack"],
            skills=tuple(doc["skills"]), lens=doc["lens"], perimeter=doc["perimeter"],
            placement=doc.get("placement"), supervisor_user_id=UUID(doc["supervisor_user_id"]),
            maturity_level=doc["maturity_level"], maturity_score=doc.get("maturity_score"),
            framework_refs=tuple(UUID(r) for r in doc.get("framework_refs", [])),
            autonomy_level=doc["autonomy_level"],
            autonomy_mandate_ref=doc.get("autonomy_mandate_ref"),
            execution_mode=doc["execution_mode"],
            monthly_token_budget=doc.get("monthly_token_budget"), status=doc["status"],
            version=doc["version"], created_at=created, updated_at=updated_at,
        )  # fmt: skip

    def to_contract(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "code": self.code,
            "name_ar": self.name_ar,
            "goal_ar": self.goal_ar,
            "pack": self.pack,
            "skills": list(self.skills),
            "lens": self.lens,
            "perimeter": self.perimeter,
            "placement": None if self.placement is None else dict(self.placement),
            "supervisor_user_id": str(self.supervisor_user_id),
            "maturity_level": self.maturity_level,
            "maturity_score": self.maturity_score,
            "framework_refs": [str(r) for r in self.framework_refs],
            "autonomy_level": self.autonomy_level,
            "autonomy_mandate_ref": self.autonomy_mandate_ref,
            "execution_mode": self.execution_mode,
            "monthly_token_budget": self.monthly_token_budget,
            "status": self.status,
            "version": self.version,
            "created_at": format_timestamp(self.created_at),
        }

    def changed(self, now: datetime, **fields: Any) -> AgentDefinition:
        return replace(self, updated_at=now, **fields)


def _row(row: tuple[Any, ...]) -> AgentDefinition:
    score = None if row[12] is None else float(row[12])
    return AgentDefinition(
        tenant_id=row[0], id=row[1], code=row[2], name_ar=row[3], goal_ar=row[4], pack=row[5],
        skills=tuple(row[6]), lens=row[7], perimeter=row[8], placement=row[9],
        supervisor_user_id=row[10], maturity_level=row[11], maturity_score=score,
        framework_refs=tuple(row[13]), autonomy_level=row[14], autonomy_mandate_ref=row[15],
        execution_mode=row[16], monthly_token_budget=row[17], status=row[18], version=row[19],
        created_at=row[20], updated_at=row[21],
    )  # fmt: skip


def insert(conn: Connection, a: AgentDefinition) -> None:
    validate("agent-definition", a.to_contract())
    placement = None if a.placement is None else Jsonb(dict(a.placement))
    conn.execute(
        _INSERT,
        (a.tenant_id, a.id, a.code, a.name_ar, a.goal_ar, a.pack, list(a.skills), a.lens,
         a.perimeter, placement, a.supervisor_user_id, a.maturity_level, a.maturity_score,
         list(a.framework_refs), a.autonomy_level, a.autonomy_mandate_ref, a.execution_mode,
         a.monthly_token_budget, a.status, a.version, a.created_at, a.updated_at),
    )  # fmt: skip


def load(conn: Connection, agent_id: UUID, *, for_update: bool = False) -> AgentDefinition:
    lock = " FOR UPDATE" if for_update else ""
    row = conn.execute(f"{_SELECT} WHERE id = %s{lock}", (agent_id,)).fetchone()  # noqa: S608
    if row is None:
        raise AgentNotFound("لا وكيل بهذا المعرّف")
    agent = _row(row)
    validate("agent-definition", agent.to_contract())
    return agent


def list_agents(conn: Connection, status: str | None = None) -> list[AgentDefinition]:
    where, params = ("", ()) if status is None else (" WHERE status = %s", (status,))
    rows = conn.execute(f"{_SELECT}{where} ORDER BY code", params).fetchall()  # noqa: S608
    return [_row(row) for row in rows]


def update(conn: Connection, a: AgentDefinition) -> None:
    """الحالة والمشرف والإصدار فقط (منح العمود في 0025)؛ النضج لا يكتبه السجل."""
    validate("agent-definition", a.to_contract())
    conn.execute(_UPDATE, (a.status, a.supervisor_user_id, a.version, a.updated_at, a.id))


def update_level(conn: Connection, a: AgentDefinition) -> None:
    """المستوى والدرجة والتفويض والإصدار: لبوابة النضج وحدها (C24، T-208)، ومشغّل 0061 يرفض تغييراً
    بلا قراره المعتمد."""
    validate("agent-definition", a.to_contract())
    conn.execute(
        "UPDATE agents.agent_definitions SET maturity_level = %s, maturity_score = %s,"
        " autonomy_level = %s, autonomy_mandate_ref = %s, version = %s, updated_at = %s"
        " WHERE id = %s",
        (a.maturity_level, a.maturity_score, a.autonomy_level, a.autonomy_mandate_ref, a.version,
         a.updated_at, a.id),
    )  # fmt: skip


def deployed_supervised_by(conn: Connection, supervisor_id: UUID) -> list[AgentDefinition]:
    """الوكلاء المنشورون تحت إشراف مستخدم، مقفلة للتحديث بترتيب ثابت (Q-164)."""
    where = " WHERE supervisor_user_id = %s AND status = 'deployed' ORDER BY id FOR UPDATE"
    query = _SELECT + where
    rows = conn.execute(query, (supervisor_id,)).fetchall()
    return [_row(r) for r in rows]


def count_deployed(conn: Connection) -> int:
    """الوكلاء النشطون للحصة ``active_agents`` (M51: "يمنع تفعيل الوكيل رقم 16")."""
    row = conn.execute("SELECT count(*) FROM agents.agent_definitions WHERE status = 'deployed'")
    return int(row.fetchone()[0])  # type: ignore[index]

"""من يصلح مشرفاً على عضو فرقة (C22، T-211-studio؛ DS-09.R001؛ Q-351 البند 2): المعرّف واسم العرض
وحدهما، لمن يصمم المسودة.

الأهلية قرار ``authorize`` لإجراء ``studio.supervise`` على وحدة العضو نفسها، وهو ما يسأله مسار
الموافقة: من ليس في القائمة يرفضه المسار. وفصل المهام في مسودة الدراسة يبقى عند التقديم.
الأسماء بيانات شخصية (قاعدة ``org.personal.read``): كشفها يُدقَّق ``org.personal_read`` بالعدد وحده.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.audit.api import Actor, append
from app.identity.api import permitted_names
from app.organization.api import unit_path
from app.policy.api import Resource, Subject
from app.shared.tenancy import Connection, tenant_scope
from app.studio.base import StudioBase, StudioRejected

REVEALED = "org.personal_read"


class PeopleSteps(StudioBase):
    def supervisors(
        self, conn: Connection, subject: Subject, unit_id: UUID | None = None,
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``unit_id`` وحدة العضو؛ وبلا وحدة لا يصلح إلا من منحته بنطاق الجهة."""
        self._design(subject)
        with tenant_scope(conn, subject.tenant_id):
            path = None if unit_id is None else unit_path(conn, unit_id)
            if unit_id is not None and path is None:
                raise StudioRejected("unknown_unit", "وحدة خارج هيكل الجهة", "invalid")
            place = Resource("agent_build", subject.tenant_id, unit_path=path)
            people = permitted_names(conn, subject, "studio.supervise", place)
            if people:
                append(conn, tenant_id=subject.tenant_id, action=REVEALED,
                       resource_type="agent_build",
                       actor=Actor(type="user", id=str(subject.user_id), ip=ip),
                       details={"count": len(people), "purpose": "supervisor_choice"},
                       now=self._clock())  # fmt: skip
        return {"items": [{"id": str(i), "name_ar": name} for i, name in people]}

"""ما يقرؤه صندوق الاعتماد من تصدير التدقيق (C30، T-211-cont؛ CR-003): المسودة كما ستسري. قراءة فقط،
والاعتماد في ``POST /audit/siem/approve`` وحده. ``main`` يمرر الخدمة إلى غرفة القيادة."""

from __future__ import annotations

from functools import partial
from typing import Any

from app.audit.siem import destination as store
from app.policy.api import Awaiting, Deciding, Resource, Subject
from app.shared.tenancy import Connection, tenant_scope


class SiemApprovals:
    def awaiting(self, conn: Connection, subject: Subject) -> Awaiting:
        out = Awaiting()
        with tenant_scope(conn, subject.tenant_id):
            draft = store.draft(conn)
            if draft is not None:
                place = partial(Resource, store.RESOURCE, subject.tenant_id)
                verdict = Deciding(subject, "audit.siem.approve").verdict(
                    store.RESOURCE, place, draft.editors)  # fmt: skip
                out.add(verdict, partial(_waiting, conn, draft))
        return out


def _waiting(conn: Connection, draft: store.Destination) -> dict[str, Any]:
    """المضيف والمنفذ وبصمات الشهادات وإعادة الإرسال، ومعها السارية للمقارنة. لا مفتاح."""
    since = conn.execute("SELECT updated_at FROM audit.siem_destinations WHERE version = %s",
                         (draft.version,)).fetchone()  # fmt: skip
    state = conn.execute("SELECT version, enabled FROM audit.siem_state").fetchone()
    return {
        "id": str(draft.id), "since": "" if since is None else since[0].isoformat(),
        "title_ar": f"توجيه سجل التدقيق كله إلى وجهة خارج المنصة، النسخة {draft.version}",
        "destination": draft.view(),
        "current": None if state is None
        else {**store.destination(conn, state[0]).view(), "enabled": state[1]},
    }  # fmt: skip

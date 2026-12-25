"""ما يقرؤه صندوق الاعتماد من الاحتفاظ (C30، C12): مسودة المدد، ومعاينة الحذف. قراءة فقط، والاعتماد
في مساري ``/audit/retention`` وحدهما."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any
from uuid import UUID

from app.audit.retention import runs, store
from app.audit.retention.classes import CLASSES
from app.policy.api import Awaiting, Deciding, Resource, Subject
from app.shared.tenancy import Connection, tenant_scope

APPROVE = "audit.retention.approve"


class RetentionApprovals:
    def awaiting(self, conn: Connection, subject: Subject) -> dict[str, Awaiting]:
        with tenant_scope(conn, subject.tenant_id):
            draft, waiting = store.draft(conn), runs.awaiting(conn)
            deciding = Deciding(subject, APPROVE)

            def one(kind: str, authors: tuple[UUID, ...],
                    read: Callable[[], dict[str, Any]]) -> Awaiting:  # fmt: skip
                place = partial(Resource, kind, subject.tenant_id)
                out = Awaiting()
                out.add(deciding.verdict(kind, place, authors), read)
                return out

            return {
                "policies": Awaiting()
                if draft is None
                else one(store.POLICY, draft.editors, partial(_policy, conn, draft)),
                "runs": Awaiting()
                if waiting is None
                else one(store.RUN, (waiting[1],), partial(_run, waiting[0])),
            }


def _policy(conn: Connection, draft: store.Policy) -> dict[str, Any]:
    current = store.current(conn)
    return {
        "id": str(draft.id), "since": draft.updated_at.isoformat(),
        "title_ar": f"مدد الاحتفاظ بالبيانات، النسخة {draft.version}",
        "text_ar": "، ".join(f"{CLASSES[n].label}: {d} يوماً" for n, d in draft.periods.items())
        or "لا مدة لأي فئة: لا شيء يُحذف",
        "draft": draft.view(), "current": None if current is None else current.view(),
    }  # fmt: skip


def _run(run: dict[str, Any]) -> dict[str, Any]:
    parts = [f"{CLASSES[n].label}: {c['delete']}" for n, c in run["counts"].items() if c["delete"]]
    return {
        "id": run["id"], "since": run["as_of"],
        "title_ar": f"حذف نهائي لـ {run['item_count']} عنصراً مضت مدتها",
        "text_ar": "، ".join(parts), "run": run,
    }  # fmt: skip

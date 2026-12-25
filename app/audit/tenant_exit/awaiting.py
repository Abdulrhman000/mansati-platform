"""ما يقرؤه صندوق الاعتماد من طلبات خروج الجهة (C30، C12). قراءة فقط."""

from __future__ import annotations

from functools import partial
from typing import Any

from app.audit.tenant_exit import store
from app.policy.api import Awaiting, Deciding, Resource, Subject
from app.shared.tenancy import Connection, tenant_scope

APPROVE = "audit.tenant_exit.approve"
_TITLES = {store.EXPORT: "تصدير كل بيانات الجهة", store.DELETION: "حذف كل بيانات الجهة نهائياً"}


class TenantExitApprovals:
    def awaiting(self, conn: Connection, subject: Subject) -> Awaiting:
        out = Awaiting()
        with tenant_scope(conn, subject.tenant_id):
            deciding = Deciding(subject, APPROVE)
            place = partial(Resource, store.KIND, subject.tenant_id)
            for found in store.awaiting(conn, subject.tenant_id):
                verdict = deciding.verdict(store.KIND, place, (found.requested_by,))
                out.add(verdict, partial(_shown, found))
        return out


def _shown(found: store.Exit) -> dict[str, Any]:
    return {
        "id": str(found.id), "since": found.requested_at.isoformat(),
        "title_ar": _TITLES[found.kind], "text_ar": found.reason_ar, "exit": found.view(),
    }  # fmt: skip

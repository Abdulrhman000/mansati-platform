"""قائمة المسودات وما حول المسودة في الرد (C6، T-117؛ Q-318؛ DS-05.R008).

- ``drafts`` (``GET /drafts``): قرار ``draft.read`` واحد لكل معيار فيه مسودات، وما لا تغطيه منح
  القارئ لا يُعد ولا يُذكر: عددها ``total`` عدد ما يقرؤه وحده، ومن لا منحة له يرى قائمة فارغة لا رفضاً
  يفرّق بين وجود مسودات وعدمه. ومرشح ``framework_id`` لإطار لا يعرفه المستأجر يعيد قائمة
  فارغة. بلا فك نص؛ أعلام تغيّر الدليل تُحسب عند فتح المسودة لا هنا.
- ``around``: مكان المسودة (الإطار والبند)، ومن كتبها بأسمائهم، وهل للقارئ أن يقرر ولماذا لا. خارج
  وثيقة ``draft-section`` لأنه ليس من عقدها. الأسماء لمن يقرأ المسودة: فصل المهام لا يُفهم بلا اسم
  [افتراض].
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any
from uuid import UUID

from app.drafting import record
from app.drafting.base import Base, DraftInvalid
from app.drafting.record import DraftRow
from app.framework.api import Place, places
from app.identity.api import display_names
from app.policy.api import (
    Awaiting,
    Deciding,
    PermissionDenied,
    Subject,
    Verdict,
    authorize,
    require,
)
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

DECIDERS = ("draft.approve", "draft.review")
PAGE, MAX_PAGE = 20, 100
"""ثابتا واجهة كحدود القوائم الأخرى، لا إعداد جهة."""


def _place(row: DraftRow, place: Place) -> dict[str, Any]:
    return {
        "framework_id": str(row.framework_id),
        "framework_code": place.framework_code,
        "framework_name_ar": place.framework_name_ar,
        "node_id": str(row.node_id),
        "node_code": row.node_code,
        "node_title_ar": place.title_ar,
        "criterion_key": row.criterion_key,
    }


def _waiting(r: DraftRow, place: Place) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "title_ar": f"{place.framework_name_ar}: {r.node_code} {place.title_ar}",
        "since": r.created_at.isoformat(),
        "criterion_key": r.criterion_key,
    }


class Listing(Base):
    def drafts(
        self, conn: Connection, subject: Subject, status: str | None = None,
        limit: int | None = None, offset: int = 0, framework_id: UUID | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        if status is not None and status not in _statuses():
            raise DraftInvalid("invalid_status", "حالة المسودة غير معروفة")
        size = PAGE if limit is None else limit
        if not 1 <= size <= MAX_PAGE or offset < 0:
            raise DraftInvalid("invalid_page", f"حد الصفحة من 1 إلى {MAX_PAGE}")
        with tenant_scope(conn, subject.tenant_id):
            keys = [
                k for k in record.criteria(conn)
                if authorize(subject, "draft.read", self._resource(subject, k)).allowed
            ]  # fmt: skip
            total, rows = record.page(conn, keys, status, framework_id, size, offset)
            market = self.ports.markets.market(subject.tenant_id)
            where = places(conn, {r.node_id for r in rows})
            items = [
                {
                    "id": str(r.id),
                    **_place(r, where[r.node_id]),
                    "status": r.status,
                    "document_type": r.document_type,
                    "revision": r.revision,
                    "invalidated": r.invalidated_at is not None or market != r.market,
                    "authored_by_me": subject.user_id in r.authors,
                    "created_at": r.created_at.isoformat(),
                    "reviewed_at": None if r.reviewed_at is None else r.reviewed_at.isoformat(),
                }
                for r in rows
            ]
        return {"total": total, "limit": size, "offset": offset, "items": items}

    def awaiting(self, conn: Connection, subject: Subject) -> Awaiting:
        """مسودات بانتظار المراجعة يبت فيها القارئ ولم يكتبها (صندوق الاعتماد، T-211)."""
        out, may = Awaiting(), [Deciding(subject, a) for a in DECIDERS]
        with tenant_scope(conn, subject.tenant_id):
            keys = record.criteria(conn)
            _, rows = record.page(conn, keys, "awaiting_review", None, None, 0)
            where = places(conn, {r.node_id for r in rows})
            for r in rows:
                found = [d.verdict(r.criterion_key, partial(self._resource, subject,
                                                            r.criterion_key), r.authors)
                         for d in may]  # fmt: skip
                verdict: Verdict = next((v for v in found if v != "no"), "no")
                out.add(verdict, partial(_waiting, r, where[r.node_id]))
        return out

    def _around(self, conn: Connection, subject: Subject, row: DraftRow) -> dict[str, Any]:
        names = display_names(conn, row.authors)
        return {
            "place": _place(row, places(conn, {row.node_id})[row.node_id]),
            "authors": [
                {
                    "user_id": str(a),
                    "name": names.get(a),
                    "requested": a == row.requested_by,
                    "edited": a in row.editors,
                }
                for a in row.authors
            ],
            "decision": self._decision(subject, row),
        }

    def _decision(self, subject: Subject, row: DraftRow) -> Mapping[str, Any]:
        """هل للقارئ منحة البت في هذه المسودة؟ لا يحكم على حالتها. ``author``: منعه فصل المهام."""
        try:
            self._decider(subject, row)
        except PermissionDenied:
            mine = subject.user_id in row.authors
            return {"can_decide": False, "reason": "author" if mine else "no_grant"}
        return {"can_decide": True, "reason": None}

    def _decider(self, subject: Subject, row: DraftRow) -> None:
        """منحة القرار في النطاق، ثم فصل المهام عن كل من كتب المسودة."""
        resource = self._resource(subject, row.criterion_key, row.id)
        granted = [a for a in DECIDERS if authorize(subject, a, resource).allowed]
        if not granted:
            raise PermissionDenied(authorize(subject, DECIDERS[0], resource))
        for author in row.authors:
            require(subject, granted[0], resource, {"submitted_by": author})


def _statuses() -> list[str]:
    found: list[str] = load_schema("draft-section")["properties"]["status"]["enum"]
    return found

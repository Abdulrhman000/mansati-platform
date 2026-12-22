"""حالة تطبيق بنود معيار أيزو (C3، T-105-cont2؛ DS-06.R002، DS-06.R003).

بنود أيزو تُطبَّق ولا تُوزن. لكل بند في النسخة المنشورة حالة يحكم بها إنسان: مطبق، أو مطبق جزئياً، أو
غير مطبق، أو لا ينطبق بسبب إلزامي. الحكم رأي مسجل باسم صاحبه: لا يدخل حساب التغطية، ولا يُستنتج منها،
ولا يحل محل دليل معتمد.

- ``record_status`` (``framework.clause_assess`` على معيار البند): سطر جديد في
  ``framework.clause_statuses``؛ لا تعديل ولا حذف، والأحدث هو الحالي. يذكر صاحب الحكم رقم النسخة
  التي قرأها، فإن نُشرت بعدها نسخة رُفض. مُدقَّق ``framework.clause_status_set`` بلا نص السبب.
- ``statuses`` (``framework.read``): بنود النسخة المنشورة بحالتها، ضمن معايير القارئ. البند الذي لم
  يُحكم فيه ``null`` لا «غير مطبق»، و ``stale`` لحكم على نسخة سابقة.

لا نموذج ولا فاعل نظام يملك الإجراء. قبل ضم إجراء التدقيق إلى العقد: 409 ``contract_pending``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.framework import record
from app.framework.issues import Issue
from app.framework.model import UNWEIGHTED_TYPE
from app.framework.refs import NodeRef, published
from app.policy.api import PermissionDenied, Resource, Subject, authorize, require
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

ACTION = "framework.clause_assess"
AUDIT = "framework.clause_status_set"
STATUSES = {"applied": "مطبق", "partial": "مطبق جزئياً", "not_applied": "غير مطبق",
            "not_applicable": "لا ينطبق"}  # fmt: skip
NOTE_AR = "حالة البند حكم إنسان، وليست تغطية أدلة ولا تحل محلها."
MAX_REASON = 2000


class ClauseConflict(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class ClauseInvalid(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, issue: Issue) -> None:
        super().__init__(issue.message)
        self.issue = issue


def _nodes(conn: Connection, framework_id: UUID) -> list[NodeRef]:
    if record.framework(conn, framework_id).framework_type != UNWEIGHTED_TYPE:
        raise ClauseConflict("not_iso_standard", "حالة التطبيق لبنود معايير أيزو وحدها")
    return published(conn, framework_id)


def _resource(subject: Subject, framework_id: UUID, key: str | None = None) -> Resource:
    return Resource("framework", subject.tenant_id, str(framework_id), criterion_id=key)


def _checked(status: object, reason: object) -> tuple[str, str | None]:
    text = reason.strip() if isinstance(reason, str) else ""
    if not isinstance(status, str) or status not in STATUSES:
        hint = "، ".join(f"{k} ({v})" for k, v in STATUSES.items())
        raise ClauseInvalid(Issue("الطلب", 0, "invalid_status", f"الحالة واحدة من {hint}"))
    if len(text) > MAX_REASON or not (reason is None or isinstance(reason, str)):
        raise ClauseInvalid(Issue("الطلب", 0, "invalid_reason",
                                  f"السبب نص لا يتجاوز {MAX_REASON} حرف"))  # fmt: skip
    if status == "not_applicable" and not text:
        raise ClauseInvalid(Issue("الطلب", 0, "reason_required",
                                  "بند لا ينطبق يتطلب سبباً مكتوباً"))  # fmt: skip
    return status, text or None


def _latest(conn: Connection, framework_id: UUID) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        "SELECT DISTINCT ON (s.node_code) s.node_code, s.status, s.reason, s.set_by, s.set_at,"
        " v.version_no FROM framework.clause_statuses s JOIN framework.versions v"
        " ON v.tenant_id = s.tenant_id AND v.id = s.version_id WHERE s.framework_id = %s"
        " ORDER BY s.node_code, s.seq DESC", (framework_id,),
    )  # fmt: skip
    return {r[0]: {"status": r[1], "status_ar": STATUSES[r[1]], "reason": r[2],
                   "set_by": str(r[3]), "set_at": r[4].isoformat(), "version_no": r[5]}
            for r in rows.fetchall()}  # fmt: skip


def record_status(
    conn: Connection, subject: Subject, framework_id: UUID, code: str, *, version_no: object,
    status: object, reason: object, clock: Callable[[], datetime], ip: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    with tenant_scope(conn, subject.tenant_id):
        try:
            nodes = _nodes(conn, framework_id)
        except (ClauseConflict, record.FrameworkNotFound):
            require(subject, ACTION, _resource(subject, framework_id))  # المنع قبل كشف الحالة
            raise
        found = next((n for n in nodes if n.code == code), None)
        require(
            subject,
            ACTION,
            _resource(subject, framework_id, None if found is None else found.criterion_key),
        )
        if found is None:
            raise record.FrameworkNotFound("لا بند بهذا الرمز في النسخة المنشورة")
        value, text = _checked(status, reason)
        if isinstance(version_no, bool) or version_no != found.version_no:
            raise ClauseConflict("version_changed", "اذكر رقم النسخة المنشورة الحالية "
                                 f"(version_no = {found.version_no}) بعد قراءتها")  # fmt: skip
        if AUDIT not in load_schema("audit-event")["properties"]["action"]["enum"]:
            raise ClauseConflict("contract_pending", "تسجيل حالة البند بانتظار اعتماد حدث التدقيق")
        previous, now = _latest(conn, framework_id).get(code), clock()
        conn.execute(
            "INSERT INTO framework.clause_statuses (tenant_id, id, framework_id, version_id,"
            " node_code, status, reason, set_by, set_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s,"
            " %s)",
            (subject.tenant_id, uuid4(), framework_id, found.version_id, code, value, text,
             subject.user_id, now),
        )  # fmt: skip
        details = {"version_no": found.version_no, "code": code, "status": value,
                   "previous": None if previous is None else previous["status"],
                   "has_reason": text is not None}  # fmt: skip
        append(conn, tenant_id=subject.tenant_id,
               actor=Actor(type="user", id=str(subject.user_id), ip=ip), action=AUDIT,
               resource_type="framework", resource_id=str(framework_id), details=details,
               now=now)  # fmt: skip
        return _row(found, _latest(conn, framework_id).get(code))


def _order(node: NodeRef) -> list[tuple[int, str]]:
    """ترتيب البنود كما في الوثيقة: 4 قبل 10."""
    return [(int(p) if p.isdecimal() else 0, p) for p in node.code.split(".")]


def _row(node: NodeRef, current: dict[str, Any] | None) -> dict[str, Any]:
    return {"node_id": str(node.id), "code": node.code, "title_ar": node.title_ar,
            "criterion_key": node.criterion_key, "assessment": current,
            "stale": current is not None and current["version_no"] != node.version_no,
            "note_ar": NOTE_AR}  # fmt: skip


def statuses(conn: Connection, subject: Subject, framework_id: UUID) -> dict[str, Any]:
    whole = authorize(subject, "framework.read", _resource(subject, framework_id))
    with tenant_scope(conn, subject.tenant_id):
        try:
            nodes = _nodes(conn, framework_id)
        except (ClauseConflict, record.FrameworkNotFound) as exc:
            if not whole.allowed:
                raise PermissionDenied(whole) from exc
            raise
        if not whole.allowed:
            keys = {k for k in {n.criterion_key for n in nodes}
                    if authorize(subject, "framework.read",
                                 _resource(subject, framework_id, k)).allowed}  # fmt: skip
            if not keys:
                raise PermissionDenied(whole)
            nodes = [n for n in nodes if n.criterion_key in keys]
        current = _latest(conn, framework_id)
    rows = [_row(n, current.get(n.code)) for n in sorted(nodes, key=_order)]
    counts = Counter(r["assessment"]["status"] if r["assessment"] else "not_assessed"
                     for r in rows)  # fmt: skip
    return {"framework_id": str(framework_id), "version_no": nodes[0].version_no,
            "partial": not whole.allowed, "clauses": rows,
            "counts": {k: counts[k] for k in (*STATUSES, "not_assessed")},
            "note_ar": NOTE_AR}  # fmt: skip

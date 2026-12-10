"""واجهات سجل التدقيق (C10، T-020؛ DS-11.R013، DS-11.R003، DS-11.R001، Q-07، Q-08):

- ``GET /audit``: صفحات بالمؤشر ومرشحات (``app/audit/query.py``)، والحقول الشخصية محجوبة ما لم يملك
  الفاعل ``audit.personal.read``. الإجراء ``audit.read``. القراءة غير المقنّعة فعلاً (صفحة غير فارغة
  بحقولها الشخصية، Q-198) تُدقَّق في معاملة القراءة نفسها بـ ``audit.personal_read`` إن ضمّه العقد
  (``audit_wired``؛ المقترح في وصف الـ PR)، وإلا لا كتابة لإجراء خارج العقد.
- ``POST /audit/verify``: يتحقق من السلسلة أو نطاق منها ويعيد أول رابط مكسور وسببه، ويسجل
  ``audit.verified``. محدود بالعدد والزمن؛ ما يتجاوزهما مهمة (202). الإجراء ``audit.verify``.
- ``GET /audit/export``: ملف JSON Lines حتمي ببيان موقع (``app/audit/export.py``) في لقطة واحدة
  متسقة (``REPEATABLE READ``). الإجراء ``audit.export``. التصدير يُدقَّق قبل كتابة البيان:
  ``audit.exported`` إن ضمّه العقد، وإلا ``export.generated`` بمورد ``audit_log`` (لا تصدير بلا أثر).

كلها خلف ``authorize()`` بحالة الرخصة: في ``expired`` و ``clock_rollback`` تبقى (تدقيق وتصدير، Q-59،
Q-71)، وفي ``invalid`` تُرفض (Q-139). المستأجر من الجلسة دائماً، والقراءة داخل ``tenant_scope`` (RLS).
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import fields
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg import IsolationLevel
from pydantic import BaseModel, ConfigDict, Field

from app.audit.chain import GENESIS_HASH
from app.audit.export import ExportKeyMissing, ExportSigner, stream
from app.audit.jobs import REGISTRY, JobSettings, enqueue, utc_now
from app.audit.jobs import verify as verify_job
from app.audit.log import _ROWS, Actor, VerifyTimeout, _row_to_event, append, verify
from app.audit.query import AuditFilter, Order, head, list_events
from app.audit.settings import AuditApiSettings
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, Resource, Subject, authorize, denial_detail, require
from app.shared.contracts import load_schema
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

router = APIRouter(prefix="/audit", tags=["audit"])
RESOURCE_TYPE = "audit_log"
EXPORTED_ACTION = "audit.exported"
FALLBACK_EXPORT_ACTION = "export.generated"
PERSONAL_READ_ACTION = "audit.personal_read"
ActorType = Literal["user", "system", "job", "agent"]


def audit_wired(action: str) -> bool:
    """هل يضم عقد ``audit-event`` الإجراء؟ لا كتابة لإجراء خارج العقد."""
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def export_action() -> str:
    return EXPORTED_ACTION if audit_wired(EXPORTED_ACTION) else FALLBACK_EXPORT_ACTION


def record_personal_read(
    conn: Connection, subject: Subject, ip: str | None, items: list[dict[str, Any]],
    flt: AuditFilter,
) -> bool:  # fmt: skip
    """Q-198: يُدقَّق كشف الحقول الشخصية حين يُستعمل فعلاً (صفحة غير فارغة غير مقنّعة). التفاصيل
    مدى الصفحة وأسماء المرشحات لا قيمها (قيمة ``actor_id`` شخصية). يعيد هل كُتب."""
    if not items or not audit_wired(PERSONAL_READ_ACTION):
        return False
    seqs = [int(item["seq"]) for item in items]
    filters = sorted(f.name for f in fields(flt) if getattr(flt, f.name) is not None)
    append(conn, tenant_id=subject.tenant_id,
           actor=Actor(type="user", id=str(subject.user_id), ip=ip),
           action=PERSONAL_READ_ACTION, resource_type=RESOURCE_TYPE,
           resource_id=str(subject.tenant_id),
           details={"count": len(seqs), "first_seq": min(seqs), "last_seq": max(seqs),
                    "filters": filters})  # fmt: skip
    return True


class VerifyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_seq: int = Field(default=1, ge=1)
    to_seq: int | None = Field(default=None, ge=1)


def _resource(subject: Subject) -> Resource:
    return Resource(RESOURCE_TYPE, subject.tenant_id, str(subject.tenant_id))


def _require(subject: Subject, action: str) -> None:
    try:
        require(subject, action, _resource(subject))
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc


def _settings(request: Request) -> AuditApiSettings:
    settings: AuditApiSettings | None = getattr(request.app.state, "audit_settings", None)
    if settings is None:
        settings = request.app.state.audit_settings = AuditApiSettings.from_defaults()
    return settings


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _aware(name: str, value: datetime | None) -> datetime | None:
    if value is not None and value.utcoffset() is None:
        raise _invalid(f"{name} يجب أن يحمل منطقة زمنية")
    return value


@router.get("")
def list_audit(
    request: Request, subject: SubjectDep, conn: ConnDep,
    action: str | None = None, actor_id: str | None = None, actor_type: ActorType | None = None,
    resource_type: str | None = None, resource_id: str | None = None,
    since: datetime | None = None, until: datetime | None = None,
    cursor: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int | None, Query(ge=1)] = None, order: Order = "desc",
) -> dict[str, Any]:  # fmt: skip
    _require(subject, "audit.read")
    settings = _settings(request)
    size = settings.page_default if limit is None else limit
    if size > settings.page_max:
        raise _invalid(f"حجم الصفحة أكبر من السقف {settings.page_max}")
    flt = AuditFilter(action, actor_id, actor_type, resource_type, resource_id,
                      _aware("since", since), _aware("until", until))  # fmt: skip
    unmask = authorize(subject, "audit.personal.read", _resource(subject)).allowed
    with tenant_scope(conn, subject.tenant_id):
        page = list_events(conn, subject.tenant_id, flt, limit=size, cursor=cursor, order=order,
                           unmask=unmask)  # fmt: skip
        if unmask and not page.masked:
            record_personal_read(conn, subject, client_ip(request), page.items, flt)
    return {"items": page.items, "next_cursor": page.next_cursor, "masked": page.masked}


def _enqueue_verify(
    conn: ConnDep, subject: Subject, from_seq: int, to_seq: int | None, ip: str | None
) -> JSONResponse:
    payload = verify_job.VerifyPayload(from_seq=from_seq, to_seq=to_seq,
                                       requested_by=subject.user_id, ip=ip)  # fmt: skip
    job = enqueue(conn, REGISTRY, JobSettings.from_defaults(), subject.tenant_id,
                  verify_job.JOB_TYPE, payload, now=utc_now())  # fmt: skip
    body = {"status": "queued", "job_id": str(job.job_id), "from_seq": from_seq, "to_seq": to_seq}
    return JSONResponse(body, status.HTTP_202_ACCEPTED)


@router.post("/verify", response_model=None)
def verify_audit(
    request: Request, subject: SubjectDep, conn: ConnDep, body: VerifyBody | None = None
) -> dict[str, Any] | JSONResponse:
    _require(subject, "audit.verify")
    body = body or VerifyBody()
    settings, ip = _settings(request), client_ip(request)
    tenant = subject.tenant_id
    with tenant_scope(conn, tenant):
        top = head(conn, tenant)
        end = body.to_seq if body.to_seq is not None else (top[0] if top else 0)
        if top is not None and (end > top[0] or body.from_seq > end):
            raise _invalid(f"النطاق خارج السلسلة (رأسها {top[0]})")
        if end - body.from_seq + 1 > settings.verify_sync_max_events:
            return _enqueue_verify(conn, subject, body.from_seq, end, ip)
        stop = time.perf_counter() + settings.verify_sync_max_seconds
        actor = Actor(type="user", id=str(subject.user_id), ip=ip)
        try:
            result = verify(conn, tenant, actor=actor, from_seq=body.from_seq, to_seq=body.to_seq,
                            deadline=lambda: time.perf_counter() > stop)  # fmt: skip
        except VerifyTimeout:
            return _enqueue_verify(conn, subject, body.from_seq, end or None, ip)
    return {"status": "done", "intact": result.intact, "checked": result.checked,
            "first_broken_seq": result.first_broken_seq, "reason": result.reason,
            "from_seq": body.from_seq, "to_seq": body.to_seq}  # fmt: skip


def _signer(request: Request) -> ExportSigner:
    signer: ExportSigner | None = getattr(request.app.state, "audit_export_signer", None)
    if signer is None:
        try:
            signer = ExportSigner.from_env()
        except ExportKeyMissing as exc:
            detail = {"code": "export_key_missing", "message": "لا مفتاح توقيع لتصدير التدقيق"}
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail) from exc
    return signer


def _db(request: Request) -> DbSettings:
    db: DbSettings | None = getattr(request.app.state, "db_settings", None)
    return db or DbSettings.from_env("app")


@router.get("/export")
def export_audit(
    request: Request, subject: SubjectDep, conn: ConnDep,
    from_seq: Annotated[int, Query(ge=1)] = 1, to_seq: Annotated[int | None, Query(ge=1)] = None,
) -> StreamingResponse:  # fmt: skip
    _require(subject, "audit.export")
    signer, settings, db, ip = (
        _signer(request),
        _settings(request),
        _db(request),
        client_ip(request),
    )
    tenant = subject.tenant_id
    with tenant_scope(conn, tenant):
        top = head(conn, tenant)
    end = to_seq if to_seq is not None else (top[0] if top else 0)
    if top is None or end > top[0] or from_seq > end:
        raise _invalid("النطاق خارج السلسلة")
    if end - from_seq + 1 > settings.export_max_events:
        raise _invalid(f"النطاق أكبر من سقف التصدير {settings.export_max_events}؛ صدّره أجزاءً")

    def record(manifest: dict[str, Any]) -> None:
        details = {key: manifest[key] for key in ("from_seq", "to_seq", "count", "last_hash",
                                                  "events_sha256")}  # fmt: skip
        details["head_seq"] = manifest["head"]["seq"] if manifest["head"] else None
        details["kid"] = signer.kid
        with db.connect() as writer, tenant_scope(writer, tenant):
            actor = Actor(type="user", id=str(subject.user_id), ip=ip)
            append(writer, tenant_id=tenant, actor=actor, action=export_action(),
                   resource_type=RESOURCE_TYPE, resource_id=str(tenant),
                   details=details)  # fmt: skip

    def body() -> Iterator[bytes]:
        with db.connect() as snap:
            snap.isolation_level = IsolationLevel.REPEATABLE_READ
            with tenant_scope(snap, tenant), snap.cursor(name="audit_export") as cur:
                anchor = GENESIS_HASH
                if from_seq > 1:
                    row = snap.execute("SELECT hash FROM audit.events WHERE tenant_id = %s AND"
                                       " seq = %s", (tenant, from_seq - 1)).fetchone()  # fmt: skip
                    anchor = str(row[0]) if row else GENESIS_HASH
                now_head = head(snap, tenant)
                cur.execute(_ROWS, (tenant, from_seq, end, end))
                yield from stream((_row_to_event(r) for r in cur), signer=signer,
                                  tenant_id=tenant, from_seq=from_seq, to_seq=end,
                                  prev_hash=anchor, head=now_head, exported_at=utc_now(),
                                  on_complete=record)  # fmt: skip

    filename = f"audit-{from_seq}-{end}.jsonl"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return StreamingResponse(body(), media_type="application/jsonl", headers=headers)

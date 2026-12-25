"""``/audit/retention``: مدد الاحتفاظ والحجز والحذف (C12، T-213-cont). لا شاشة في هذه المهمة.

- ``GET /audit/retention`` (``audit.retention.read``): المدد وفئاتها، والحجوز، وآخر تشغيل.
- ``PUT /policy`` و ``POST /preview`` (``audit.retention.manage``): المسودة، ومعاينة ما يُحذف.
- ``POST /policy/approve`` و ``/runs/{id}/approve`` (``audit.retention.approve``): غير المحرر أو
  الطالب.
- ``POST /holds`` (``audit.retention.hold``)، ورفعه ``/holds/{id}/release``
  (``audit.retention.approve``): غير من وضعه.
- ``GET /runs/{id}/items`` (``audit.retention.read``): معرّفات ما في المعاينة، صفحة صفحة.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.audit.jobs import utc_now
from app.audit.log import Actor
from app.audit.retention import files, runs, store
from app.audit.retention.awaiting import APPROVE
from app.audit.retention.classes import CLASSES, KEPT, MAX_DAYS, MIN_DAYS, NOT_DELETED
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, Resource, Subject, denial_detail, require
from app.shared.crypto import CryptoError
from app.shared.tenancy import Connection, tenant_scope

router = APIRouter(prefix="/audit/retention", tags=["audit"])
READ, MANAGE, HOLD = "audit.retention.read", "audit.retention.manage", "audit.retention.hold"
Text = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]
Sha = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PolicyBody(_Body):
    periods: dict[str, Annotated[int, Field(strict=True, ge=MIN_DAYS, le=MAX_DAYS)]] = Field(
        max_length=len(CLASSES)
    )
    basis_ar: Text
    """من أين جاءت المدد: بند العقد أو سياسة الجهة."""
    base_version: int | None = Field(default=None, ge=1)


class ApproveBody(_Body):
    version: int = Field(ge=1)
    content_sha256: Sha


class RunBody(_Body):
    items_sha256: Sha


class HoldBody(_Body):
    name: str | None = Field(default=None, alias="class", max_length=50)
    item_id: UUID | None = None
    reason_ar: Text


class ReleaseBody(_Body):
    reason_ar: Text


def _view(conn: Connection) -> dict[str, Any]:
    policy, draft = store.current(conn), store.draft(conn)
    return {
        "policy": None if policy is None else policy.view(),
        "draft": None if draft is None else draft.view(),
        "classes": [{"class": n, "label_ar": c.label, "document_ar": c.document}
                    for n, c in CLASSES.items()],
        "not_deleted": [{"label_ar": k, "reason_ar": v} for k, v in NOT_DELETED.items()],
        "kept_reasons": KEPT, "holds": store.holds(conn), "run": runs.latest(conn),
        "files_waiting": files.waiting(conn),
        "backup_note_ar": "ما حُذف هنا يبقى في النسخ الاحتياطية السابقة حتى تنتهي.",
    }  # fmt: skip


def _run(
    conn: Connection, subject: Subject, action: str, kind: str = store.POLICY,
    work: Callable[[], object] = lambda: None, read: Callable[[Connection], Any] = _view,
    author: Callable[[], bool] = lambda: False,
) -> dict[str, Any]:  # fmt: skip
    """الصلاحية وفصل المهام، ثم العمل في نطاق المستأجر، ثم الحال بعده. ``work`` يعيد ``False`` حين
    تغيّر ما عُوين: يثبت إغلاق المعاينة ثم يُرد 409."""
    try:
        with tenant_scope(conn, subject.tenant_id):
            context = {"submitted_by": subject.user_id} if author() else {}
            require(subject, action, Resource(kind, subject.tenant_id), context)
            refused = work() is False
            shown = read(conn)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except store.RetentionConflict as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except CryptoError as exc:  # لا نعرف ما في الحقل، فلا نعد بحذف
        detail = {"code": "unreadable_field",
                  "message": "حقل مشفر في بيانات الجهة لا يُفتح، فلا حذف قبل إصلاحه"}  # fmt: skip
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except store.RetentionInvalid as exc:
        detail = {"code": "invalid_request", "field": exc.field, "message": exc.message}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc
    if refused:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "code": "preview_changed",
            "message": "تغيّر ما شملته المعاينة، فلم يُحذف شيء؛ اطلب معاينة جديدة"})  # fmt: skip
    return dict(shown)


def _actor(request: Request, subject: Subject) -> Actor:
    return Actor(type="user", id=str(subject.user_id), ip=client_ip(request))


@router.get("")
def read(subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _run(conn, subject, READ)


@router.get("/runs/{run_id}/items")
def run_items(
    run_id: UUID, subject: SubjectDep, conn: ConnDep, after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, Any]:  # fmt: skip
    return _run(conn, subject, READ, store.RUN,
                read=lambda c: {"items": runs.items(c, run_id, after, limit)})  # fmt: skip


@router.put("/policy")
def save(request: Request, subject: SubjectDep, conn: ConnDep, body: PolicyBody) -> dict[str, Any]:
    return _run(conn, subject, MANAGE, work=lambda: store.save(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), body.periods,
        body.basis_ar, body.base_version, utc_now()))  # fmt: skip


@router.post("/policy/approve")
def approve(
    request: Request, subject: SubjectDep, conn: ConnDep, body: ApproveBody
) -> dict[str, Any]:
    def mine() -> bool:
        found = store.draft(conn)
        return found is not None and subject.user_id in found.editors

    return _run(conn, subject, APPROVE, author=mine, work=lambda: store.approve(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), body.version,
        body.content_sha256, utc_now()))  # fmt: skip


@router.post("/holds")
def place(request: Request, subject: SubjectDep, conn: ConnDep, body: HoldBody) -> dict[str, Any]:
    return _run(conn, subject, HOLD, store.HOLD, lambda: store.place_hold(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), body.name,
        body.item_id, body.reason_ar, utc_now()))  # fmt: skip


@router.post("/holds/{hold_id}/release")
def release(
    hold_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: ReleaseBody
) -> dict[str, Any]:
    return _run(conn, subject, APPROVE, store.HOLD,
                author=lambda: store.placer(conn, hold_id) == subject.user_id,
                work=lambda: store.release_hold(
                    conn, subject.tenant_id, subject.user_id, _actor(request, subject), hold_id,
                    body.reason_ar, utc_now()))  # fmt: skip


@router.post("/preview")
def preview(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _run(conn, subject, MANAGE, store.RUN, lambda: runs.preview(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), utc_now()))  # fmt: skip


@router.post("/runs/{run_id}/approve")
def approve_run(
    run_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: RunBody
) -> dict[str, Any]:
    def mine() -> bool:
        found = runs.awaiting(conn)
        return found is not None and found[1] == subject.user_id

    return _run(conn, subject, APPROVE, store.RUN, author=mine, work=lambda: runs.approve(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), run_id,
        body.items_sha256, utc_now()))  # fmt: skip

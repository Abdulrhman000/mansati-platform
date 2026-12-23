"""واجهة المعرفة المؤسسية (C2، T-103؛ DS-02.R007، DS-05.R005). النوع في المسار: القاموس
``/org/lexicon``، والدروس ``/org/lessons``، والملفات القيادية ``/org/personas``.

- ``GET /org/<النوع>?status=&limit=&offset=`` (``org.read`` بنطاق المستأجر): المعتمد افتراضياً.
  تفضيلات الملف القيادي ``***`` لمن لا يملك ``org.personal.read``.
- ``POST /org/<النوع>`` و ``PUT /org/<النوع>/{entry_id}``: نسخة معلقة لمدخل جديد أو قائم. الملف
  القيادي بـ ``PUT`` وحدها ومدخله معرّف الشخص.
- ``POST /org/<النوع>/{version_id}/decision``: ``approve`` أو ``reject`` أو ``retire`` بإنسان آخر.
- ``GET /org/lessons?similar_to=<معرّف نسخة درس>`` و ``POST /org/lessons/similar`` (بند لم يُسجل بعد:
  نصه في الجسم لا في العنوان فلا يصل سجل الخادم): تنبيه التشابه وسببه.

الأخطاء بالعربية: 403 بلا منحة، و 404 لما ليس في المستأجر، و 409 للحالة أو فصل المهام أو العقد
المعلّق، و 422 للمحتوى بأسماء حقوله.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Request, status

from app.identity.api import ConnDep, SubjectDep, client_ip
from app.organization.knowledge import (
    KnowledgeConflict,
    KnowledgeService,
    KnowledgeSettings,
)
from app.organization.knowledge_content import KnowledgeInvalid
from app.organization.record import OrgNotFound
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/org", tags=["organization"])
JsonBody = Annotated[dict[str, Any], Body()]


def _call(request: Request, name: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
    ledger = getattr(request.app.state, "evidence", None)
    service = KnowledgeService(ledger, KnowledgeSettings.from_defaults())
    return answered(getattr(service, name), *args, **kwargs)


def answered(run: Callable[..., dict[str, Any]], *args: Any, **kwargs: Any) -> dict[str, Any]:
    """النتيجة، أو الرفض بحالة HTTP ورسالته العربية."""
    try:
        return run(*args, **kwargs)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except OrgNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except KnowledgeConflict as exc:
        conflict = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, conflict) from exc
    except KnowledgeInvalid as exc:
        invalid = {"code": exc.code, "message": exc.message, "errors": exc.errors}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, invalid) from exc


@router.post("/lessons/similar")
def similar(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "similar", conn, subject, body)


@router.get("/lessons")
def list_lessons(
    request: Request, subject: SubjectDep, conn: ConnDep, similar_to: UUID | None = None,
    status: str = "approved", limit: int | None = None, offset: int = 0,
) -> dict[str, Any]:  # fmt: skip
    if similar_to is not None:
        return _call(request, "similar_to", conn, subject, similar_to)
    return _call(request, "entries", conn, subject, "lesson", status, limit, offset)


def _mount(section: str, kind: str, creates: bool) -> None:
    """مسارات نوع واحد: القائمة، والنسخة الجديدة، والقرار."""

    def entries(
        request: Request, subject: SubjectDep, conn: ConnDep, status: str = "approved",
        limit: int | None = None, offset: int = 0,
    ) -> dict[str, Any]:  # fmt: skip
        return _call(request, "entries", conn, subject, kind, status, limit, offset,
                     client_ip(request))  # fmt: skip

    def create(
        request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
    ) -> dict[str, Any]:
        return _call(request, "save", conn, subject, kind, body, None, client_ip(request))

    def revise(
        entry_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
    ) -> dict[str, Any]:
        return _call(request, "save", conn, subject, kind, body, entry_id, client_ip(request))

    def decide(
        version_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
    ) -> dict[str, Any]:
        return _call(request, "decide", conn, subject, kind, version_id, body, client_ip(request))

    if kind != "lesson":  # قائمة الدروس أعلاه، بـ similar_to
        router.add_api_route(f"/{section}", entries, methods=["GET"], name=f"list_{section}")
    if creates:
        router.add_api_route(f"/{section}", create, methods=["POST"], name=f"create_{kind}",
                             status_code=status.HTTP_201_CREATED)  # fmt: skip
    router.add_api_route(f"/{section}/{{entry_id}}", revise, methods=["PUT"],
                         name=f"revise_{kind}")  # fmt: skip
    router.add_api_route(f"/{section}/{{version_id}}/decision", decide, methods=["POST"],
                         name=f"decide_{kind}")  # fmt: skip


_mount("lexicon", "lexicon", creates=True)
_mount("lessons", "lesson", creates=True)
_mount("personas", "persona", creates=False)

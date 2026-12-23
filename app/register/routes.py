"""واجهة السجل وبطاقات التبرير (C26، T-206؛ DS-05.R004، DS-05.R006).

- ``GET`` و ``POST /register/matrix``، و ``POST /register/matrix/approve``: مصفوفة الجهة.
- ``GET /justification-cards/{kind}/{id}``: بطاقة اقتراح بسجل المتلقي (``reader_code`` أو
  ``audience_level``)، لمن يقرأ الاقتراح نفسه.

الأخطاء بالعربية: 403 بلا منحة، و 404 لما ليس في المستأجر، و 409 لشرط ناقص أو العقد المعلّق، و 422
لطلب مرفوض، و 503 حين لا خدمة.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Query, Request, status

from app.advisor.api import AdvisorRejected, ProposalNotFound
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail
from app.register.choice import RegisterUnresolved
from app.register.matrix import MatrixError
from app.register.tenant import MatrixConflict
from app.zero_bureaucracy.api import ProcedureNotFound

router = APIRouter(tags=["register"])
JsonBody = Annotated[dict[str, Any], Body()]


def _call(request: Request, service_name: str, name: str, *args: Any) -> dict[str, Any]:
    service = getattr(request.app.state, service_name, None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة السجل غير مهيأة")
    try:
        result: dict[str, Any] = getattr(service, name)(*args)
        return result
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except (ProcedureNotFound, ProposalNotFound) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except RegisterUnresolved as exc:
        unresolved = {"code": exc.reason, "message": str(exc)}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, unresolved) from exc
    except (MatrixConflict, AdvisorRejected) as exc:
        conflict = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, conflict) from exc
    except MatrixError as exc:
        invalid = {"code": "invalid_request", "message": str(exc)}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, invalid) from exc


@router.get("/register/matrix")
def matrix(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "register", "matrix", conn, subject)


@router.post("/register/matrix")
def save(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "register", "save", conn, subject, body, client_ip(request))


@router.post("/register/matrix/approve")
def approve(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "register", "approve", conn, subject, body, client_ip(request))


@router.get("/justification-cards/{kind}/{subject_id}")
def card(
    kind: Literal["zb-decision", "advisor-proposal"], subject_id: UUID, request: Request,
    subject: SubjectDep, conn: ConnDep,
    reader_code: Annotated[str | None, Query(min_length=1, max_length=60)] = None,
    audience_level: Annotated[str | None, Query(min_length=1, max_length=60)] = None,
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "cards", "card", conn, subject, kind, subject_id, reader_code,
                 audience_level)  # fmt: skip

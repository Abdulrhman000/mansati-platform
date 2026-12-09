"""نقاط الدخول (C1، T-006b): ``/auth/login``، ثم ``/auth/mfa/enroll`` أو ``/auth/mfa/verify``،
ثم ``/auth/logout``.

كل فشل دخول أو تحقق يعيد 401 برسالة واحدة (``GENERIC_FAILURE``) لا تكشف السبب ولا وجود الحساب.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.identity import auth
from app.identity.web import (
    CSRF_HEADER,
    SESSION_COOKIE,
    AuthDep,
    ConnDep,
    clear_session_cookies,
    client_ip,
    now,
    set_session_cookies,
)
from app.shared.tenancy import tenant_scope

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginBody(BaseModel):
    tenant: str = Field(min_length=1, max_length=63)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class SessionOut(BaseModel):
    state: Literal["enroll_pending", "mfa_pending", "active"]
    csrf_token: str
    recovery_codes: list[str] = []


class EnrollOut(BaseModel):
    secret: str
    provisioning_uri: str


class CodeBody(BaseModel):
    code: str = Field(min_length=1, max_length=64)


def _failed() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, auth.GENERIC_FAILURE)


@router.post("/login", response_model=SessionOut)
def login(body: LoginBody, request: Request, response: Response, conn: ConnDep) -> SessionOut:
    try:
        issued = auth.login(
            conn,
            tenant_slug=body.tenant,
            email=body.email,
            password=body.password,
            ip=client_ip(request),
            now=now(),
        )
    except auth.AuthFailed as exc:
        raise _failed() from exc
    set_session_cookies(response, issued)
    return SessionOut(state=issued.state, csrf_token=issued.csrf)  # type: ignore[arg-type]


def _pending_token(request: Request) -> tuple[str, str | None]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise _failed()
    return token, request.headers.get(CSRF_HEADER)


@router.post("/mfa/enroll", response_model=EnrollOut)
def mfa_enroll(request: Request, conn: ConnDep) -> EnrollOut:
    token, csrf = _pending_token(request)
    try:
        enrollment = auth.begin_enrollment(conn, token, csrf, now=now())
    except auth.AuthFailed as exc:
        raise _failed() from exc
    return EnrollOut(secret=enrollment.secret, provisioning_uri=enrollment.provisioning_uri)


@router.post("/mfa/verify", response_model=SessionOut)
def mfa_verify(body: CodeBody, request: Request, response: Response, conn: ConnDep) -> SessionOut:
    token, csrf = _pending_token(request)
    try:
        result = auth.complete_mfa(conn, token, csrf, body.code, ip=client_ip(request), now=now())
    except auth.AuthFailed as exc:
        raise _failed() from exc
    set_session_cookies(response, result.session)
    return SessionOut(
        state="active", csrf_token=result.session.csrf, recovery_codes=result.recovery_codes
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, current: AuthDep, conn: ConnDep) -> Response:
    subject = current.subject
    with tenant_scope(conn, subject.tenant_id):
        auth.logout(
            conn,
            subject.tenant_id,
            current.session.id,
            subject.user_id,
            ip=client_ip(request),
            now=now(),
        )
    response.status_code = status.HTTP_204_NO_CONTENT
    clear_session_cookies(response)
    return response

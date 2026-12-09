"""تبعيات HTTP المشتركة للهوية (C1، T-006b): الاتصال، والجلسة من الـ cookie، و CSRF.

- الـ cookie ``__Host-mansati_session``: ``HttpOnly`` و ``Secure`` و ``SameSite=Strict``
  و ``Path=/``.
- رمز CSRF يُعاد في جسم الرد وفي cookie مقروء (``__Host-mansati_csrf``)، ويُرسل في الترويسة
  ``X-CSRF-Token`` مع كل طلب يغيّر حالة؛ يُطابق بصمته المخزنة مع الجلسة.
- ``tenant_id`` من الجلسة دائماً، ولا يُقبل من العميل.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status

from app.identity import sessions
from app.identity.auth import Authenticated, authenticate
from app.identity.sessions import IssuedSession
from app.policy.api import Subject
from app.shared.db import DbSettings
from app.shared.tenancy import Connection

SESSION_COOKIE = "__Host-mansati_session"
CSRF_COOKIE = "__Host-mansati_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def now() -> datetime:
    return datetime.now(UTC)


def _db_settings(request: Request) -> DbSettings:
    settings: DbSettings | None = getattr(request.app.state, "db_settings", None)
    if settings is None:
        settings = DbSettings.from_env("app")
        request.app.state.db_settings = settings
    return settings


def connection(request: Request) -> Iterator[Connection]:
    """اتصال بدور التطبيق. المعاملة تُفتح وتُحفظ داخل النقطة نفسها (``tenant_scope``)."""
    with _db_settings(request).connect() as conn:
        yield conn


ConnDep = Annotated[Connection, Depends(connection)]


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def session_token(request: Request) -> str:
    """الـ cookie أولاً: بلا جلسة ← 401 قبل فتح أي اتصال بالقاعدة."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "يتطلب تسجيل الدخول")
    return token


def current_auth(
    request: Request,
    token: Annotated[str, Depends(session_token)],
    conn: ConnDep,
) -> Authenticated:
    """جلسة نشطة صالحة، ومعها CSRF لكل طلب يغيّر حالة. وإلا 401 (أو 403 لـ CSRF)."""
    auth = authenticate(conn, token, now=now())
    if auth is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "يتطلب تسجيل الدخول")
    if request.method not in SAFE_METHODS and not sessions.csrf_matches(
        auth.session.csrf_hash, request.headers.get(CSRF_HEADER)
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "رمز CSRF مفقود أو غير صحيح")
    return auth


AuthDep = Annotated[Authenticated, Depends(current_auth)]


def current_subject(auth: AuthDep) -> Subject:
    return auth.subject


SubjectDep = Annotated[Subject, Depends(current_subject)]


def set_session_cookies(response: Response, issued: IssuedSession) -> None:
    common = {"secure": True, "samesite": "strict", "path": "/"}
    response.set_cookie(SESSION_COOKIE, issued.token, httponly=True, **common)  # type: ignore[arg-type]
    response.set_cookie(CSRF_COOKIE, issued.csrf, httponly=False, **common)  # type: ignore[arg-type]


def clear_session_cookies(response: Response) -> None:
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=True, samesite="strict")

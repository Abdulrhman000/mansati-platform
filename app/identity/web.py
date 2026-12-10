"""تبعيات HTTP المشتركة للهوية (C1، T-006b): الاتصال، والجلسة من الـ cookie، و CSRF.

- الـ cookie ``__Host-mansati_session``: ``HttpOnly`` و ``Secure`` و ``SameSite=Strict``
  و ``Path=/``.
- رمز CSRF يُعاد في جسم الرد وفي cookie مقروء (``__Host-mansati_csrf``)، ويُرسل في الترويسة
  ``X-CSRF-Token`` مع كل طلب يغيّر حالة؛ يُطابق بصمته المخزنة مع الجلسة.
- ``tenant_id`` من الجلسة دائماً، ولا يُقبل من العميل.
- ``SubjectDep`` = الفاعل ومعه حالة رخصة مستأجره (``licensed_subject``، C11، Q-59): بها يقرر
  ``authorize()`` كل مسار. بلا خدمة رخصة في ``app.state.licensing`` ← حالة غير معروفة، فرفض.
"""

from __future__ import annotations

import ipaddress
import tomllib
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response, status

from app.commercial.api import LicenseState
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


TRUSTED_PROXIES_PATH = Path(__file__).resolve().parents[2] / "config" / "trusted_proxies.toml"
IpNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@cache
def trusted_proxies(path: Path = TRUSTED_PROXIES_PATH) -> tuple[IpNetwork, ...]:
    with path.open("rb") as handle:
        values = tomllib.load(handle)["value"]
    return tuple(ipaddress.ip_network(cidr) for cidr in values)


def _trusted(address: str, proxies: tuple[IpNetwork, ...]) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in proxies)


def resolve_client_ip(
    peer: str | None, forwarded_for: str | None, proxies: tuple[IpNetwork, ...]
) -> str | None:
    """عنوان العميل (Q-18). ``X-Forwarded-For`` يُقرأ فقط إن جاء الطلب من وكيل موثوق، ومن اليمين:
    أول عنوان غير موثوق هو العميل؛ ما قبله أضافه العميل نفسه فلا يُصدَّق.
    أي قيمة غير صالحة ← عنوان الوكيل."""
    if peer is None or not forwarded_for or not _trusted(peer, proxies):
        return peer
    hops = [hop.strip() for hop in forwarded_for.split(",")]
    for hop in reversed(hops):
        try:
            ipaddress.ip_address(hop)
        except ValueError:
            return peer
        if not _trusted(hop, proxies):
            return hop
    return hops[0]


def client_ip(request: Request) -> str | None:
    peer = request.client.host if request.client else None
    return resolve_client_ip(peer, request.headers.get("x-forwarded-for"), trusted_proxies())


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


class LicenseStates(Protocol):
    """``LicenseService.state_for`` من ``app.commercial.api``."""

    def state_for(self, tenant_id: UUID) -> LicenseState: ...


def licensed_subject(
    request: Request, subject: Annotated[Subject, Depends(current_subject)]
) -> Subject:
    licensing: LicenseStates | None = getattr(request.app.state, "licensing", None)
    state = None if licensing is None else licensing.state_for(subject.tenant_id)
    return replace(subject, license_state=state)


SubjectDep = Annotated[Subject, Depends(licensed_subject)]


def set_session_cookies(response: Response, issued: IssuedSession) -> None:
    common = {"secure": True, "samesite": "strict", "path": "/"}
    response.set_cookie(SESSION_COOKIE, issued.token, httponly=True, **common)  # type: ignore[arg-type]
    response.set_cookie(CSRF_COOKIE, issued.csrf, httponly=False, **common)  # type: ignore[arg-type]


def clear_session_cookies(response: Response) -> None:
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=True, samesite="strict")

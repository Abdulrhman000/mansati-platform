"""نقاط الدخول (C1، T-006b): ``/auth/login``، ثم ``/auth/mfa/verify``، ثم ``/auth/logout``.
بعد إعادة تعيين MFA: ``/auth/mfa/reenroll/begin`` ثم ``/auth/mfa/reenroll`` (T-022).
الاكتشاف (T-026a، Q-108): ``GET /auth/sso/discover?tenant=<slug>`` عامة محدودة المعدل، تعيد معرّف
المزود واسمه المعروض فقط، فيبدأ الدخول الموحد بلا رابط يوزعه المدير.
OIDC (T-019a): ``GET /auth/sso/{id}/start`` ثم ``POST /auth/sso/{id}/callback`` (من صفحة العودة في
الواجهة بـ ``code`` و ``state``)، ثم ``/auth/mfa/verify`` إن لم يثبت المزود عاملاً ثانياً.
SAML (T-019b): ``GET /auth/sso/{id}/start`` نفسها، ثم ``POST /auth/saml/acs`` من مزود الهوية (ربط
HTTP-POST) تعيد التوجيه إلى ``/sso/callback?saml=<active|mfa_pending|failed>``.

كل فشل دخول أو تحقق يعيد 401 برسالة واحدة (``GENERIC_FAILURE``) لا تكشف السبب ولا وجود الحساب.
"""

from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app.identity import auth, invitations, oidc, saml, sessions, sso
from app.identity.passwords import PasswordPolicyError
from app.identity.ratelimit import RateLimiter
from app.identity.routes import GrantBody
from app.identity.settings import identity_settings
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
    state: Literal["mfa_pending", "active"]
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


class SessionInfoOut(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    tenant_id: UUID
    tenant_slug: str
    tenant_name: str
    roles: list[GrantBody]
    mfa_enabled: bool
    csrf_token: str


@router.get("/session", response_model=SessionInfoOut)
def session(request: Request, current: AuthDep, conn: ConnDep) -> SessionInfoOut:
    """حالة الجلسة للواجهة (Q-21). رمز CSRF مشتق من رمز الجلسة، فيُعاد دون تخزينه."""
    subject = current.subject
    info = auth.session_info(conn, subject)
    roles = sorted(
        (
            GrantBody(role=g.role, scope_kind=g.scope.kind, scope_id=g.scope.id)
            for g in subject.grants
        ),
        key=lambda g: (g.role.value, g.scope_kind.value, g.scope_id),
    )
    return SessionInfoOut(
        user_id=subject.user_id,
        email=info.email,
        display_name=info.display_name,
        tenant_id=subject.tenant_id,
        tenant_slug=info.tenant_slug,
        tenant_name=info.tenant_name,
        roles=roles,
        mfa_enabled=info.mfa_enabled,
        csrf_token=sessions.csrf_for(request.cookies[SESSION_COOKIE]),
    )


class InvitationBody(BaseModel):
    token: str = Field(min_length=16, max_length=128)


class InvitationAccept(InvitationBody):
    password: str = Field(min_length=1, max_length=1024)
    code: str = Field(min_length=1, max_length=64)


class RecoveryCodesOut(BaseModel):
    recovery_codes: list[str]


@router.post("/invitation/begin", response_model=EnrollOut)
def invitation_begin(body: InvitationBody, conn: ConnDep) -> EnrollOut:
    """الخطوة الأولى لقبول الدعوة: سر TOTP لتطبيق المصادقة. الرمز في الجسم يثبت الحق (بلا جلسة)."""
    try:
        enrollment = auth.begin_invitation(conn, body.token, now=now())
    except auth.AuthFailed as exc:
        raise _failed() from exc
    return EnrollOut(secret=enrollment.secret, provisioning_uri=enrollment.provisioning_uri)


@router.post("/invitation/accept", response_model=RecoveryCodesOut)
def invitation_accept(body: InvitationAccept, request: Request, conn: ConnDep) -> RecoveryCodesOut:
    """كلمة المرور وأول رمز TOTP معاً (Q-17)؛ بعدها دخول عادي من ``/auth/login``."""
    try:
        codes = auth.accept_invitation(
            conn, body.token, body.password, body.code, ip=client_ip(request), now=now()
        )
    except auth.AuthFailed as exc:
        raise _failed() from exc
    except PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return RecoveryCodesOut(recovery_codes=codes)


@router.post("/mfa/reenroll/begin", response_model=EnrollOut)
def mfa_reenroll_begin(body: InvitationBody, conn: ConnDep) -> EnrollOut:
    """بعد إعادة تعيين MFA (Q-24): سر TOTP جديد لصاحب رمز إعادة التسجيل (بلا جلسة)."""
    try:
        enrollment = auth.begin_invitation(
            conn, body.token, now=now(), purpose=invitations.MFA_RESET
        )
    except auth.AuthFailed as exc:
        raise _failed() from exc
    return EnrollOut(secret=enrollment.secret, provisioning_uri=enrollment.provisioning_uri)


@router.post("/mfa/reenroll", response_model=RecoveryCodesOut)
def mfa_reenroll(body: InvitationAccept, request: Request, conn: ConnDep) -> RecoveryCodesOut:
    """الرمز وكلمة المرور الحالية وأول رمز TOTP معاً؛ بعدها دخول عادي من ``/auth/login``."""
    try:
        codes = auth.reenroll_mfa(
            conn, body.token, body.password, body.code, ip=client_ip(request), now=now()
        )
    except auth.AuthFailed as exc:
        raise _failed() from exc
    return RecoveryCodesOut(recovery_codes=codes)


SSO_COOKIE = "__Host-mansati_sso"
SAML_COOKIE = "__Host-mansati_saml"
SAML_DONE = "/sso/callback?saml="
_FORM_LIMIT = 2 * saml.MAX_RESPONSE_BYTES


def _transport(request: Request) -> oidc.Transport:
    """النقل المحقون في ``app.state.sso_transport`` (الاختبارات)، وإلا HTTPS بالمكتبة القياسية."""
    injected: oidc.Transport | None = getattr(request.app.state, "sso_transport", None)
    return injected or sso.default_transport()


class DiscoveredProvider(BaseModel):
    id: UUID
    name: str


class DiscoverOut(BaseModel):
    providers: list[DiscoveredProvider]


def _discover_limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter | None = getattr(request.app.state, "sso_discover_limiter", None)
    if limiter is None:
        settings = identity_settings()
        limiter = RateLimiter(settings.sso_discover_rate_limit, settings.sso_discover_rate_window,
                              now)  # fmt: skip
        request.app.state.sso_discover_limiter = limiter
    return limiter


@router.get("/sso/discover", response_model=DiscoverOut)
def sso_discover(
    request: Request,
    response: Response,
    conn: ConnDep,
    tenant: str = Query(min_length=1, max_length=63),
) -> DiscoverOut:
    """عامة بلا جلسة. الرد واحد الشكل لمستأجر مجهول ولمستأجر بلا مزود (قائمة فارغة)، ولا يُخزَّن.
    تجاوز حد المعدل لعنوان العميل ← 429 مع ``Retry-After`` قبل أي استعلام."""
    retry = _discover_limiter(request).hit(client_ip(request) or "unknown")
    if retry is not None:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "طلبات كثيرة؛ أعد المحاولة بعد قليل",
                            headers={"Retry-After": str(retry)})  # fmt: skip
    response.headers["Cache-Control"] = "no-store"
    found = sso.discover(conn, tenant)
    return DiscoverOut(providers=[DiscoveredProvider(id=p.id, name=p.name) for p in found])


class SsoStartOut(BaseModel):
    authorization_url: str


@router.get("/sso/{provider_id}/start", response_model=SsoStartOut)
def sso_start(
    provider_id: UUID,
    request: Request,
    response: Response,
    conn: ConnDep,
    tenant: str = Query(min_length=1, max_length=63),
) -> SsoStartOut:
    """رابط مزود الهوية، و cookie ربط المتصفح ``HttpOnly``: ``SameSite=Strict`` لـ OIDC (العودة من
    الواجهة نفسها)، و ``SameSite=None`` لـ SAML لأن مزود الهوية يرسل التأكيد بـ POST من موقعه."""
    try:
        started = sso.start(
            conn, tenant_slug=tenant, provider_id=provider_id, transport=_transport(request),
            now=now(),
        )  # fmt: skip
    except auth.AuthFailed as exc:
        raise _failed() from exc
    if started.protocol == "saml":
        response.set_cookie(
            SAML_COOKIE, started.binding, httponly=True, secure=True, samesite="none", path="/"
        )
    else:
        response.set_cookie(
            SSO_COOKIE, started.binding, httponly=True, secure=True, samesite="strict", path="/"
        )
    return SsoStartOut(authorization_url=started.authorization_url)


class SsoCallbackBody(BaseModel):
    state: str = Field(min_length=16, max_length=128)
    code: str = Field(min_length=1, max_length=4096)


@router.post("/sso/{provider_id}/callback", response_model=SessionOut)
def sso_callback(
    provider_id: UUID, body: SsoCallbackBody, request: Request, response: Response, conn: ConnDep
) -> SessionOut:
    """جلسة نشطة إن أثبت ``amr`` عاملاً ثانياً، وإلا ``mfa_pending`` تكملها ``/auth/mfa/verify``."""
    try:
        issued = sso.callback(
            conn, provider_id=provider_id, state=body.state, code=body.code,
            binding=request.cookies.get(SSO_COOKIE), transport=_transport(request),
            ip=client_ip(request), now=now(),
        )  # fmt: skip
    except auth.AuthFailed as exc:
        raise _failed() from exc
    response.delete_cookie(SSO_COOKIE, path="/", secure=True, samesite="strict")
    set_session_cookies(response, issued)
    return SessionOut(state=issued.state, csrf_token=issued.csrf)  # type: ignore[arg-type]


async def _saml_form(request: Request) -> dict[str, str]:
    """جسم ``application/x-www-form-urlencoded`` بحد للحجم (بلا مكتبة multipart)؛ غيره ← فارغ."""
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        return {}
    body, size = bytearray(), 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > _FORM_LIMIT:
            return {}
        body.extend(chunk)
    try:
        fields = parse_qs(body.decode("ascii"), max_num_fields=10)
    except ValueError:  # غير ASCII أو حقول كثيرة
        return {}
    return {name: values[0] for name, values in fields.items()}


@router.post("/saml/acs", status_code=status.HTTP_303_SEE_OTHER)
def saml_acs(
    request: Request, conn: ConnDep, form: Annotated[dict[str, str], Depends(_saml_form)]
) -> Response:
    """يعيد التوجيه دائماً (303) دون كشف السبب؛ النجاح يضع cookies الجلسة كما في ``/auth/login``.
    لا RelayState (رد يبدأ من المزود) ← فشل بلا مستأجر يُكتب في سلسلته."""
    relay, encoded = form.get("RelayState", ""), form.get("SAMLResponse", "")
    redirect = RedirectResponse(f"{SAML_DONE}failed", status.HTTP_303_SEE_OTHER)
    if 16 <= len(relay) <= 128 and encoded:
        try:
            issued = sso.acs(
                conn, relay_state=relay, saml_response=encoded,
                binding=request.cookies.get(SAML_COOKIE), ip=client_ip(request), now=now(),
            )  # fmt: skip
        except auth.AuthFailed:
            pass
        else:
            redirect = RedirectResponse(f"{SAML_DONE}{issued.state}", status.HTTP_303_SEE_OTHER)
            redirect.delete_cookie(SAML_COOKIE, path="/", secure=True, httponly=True,
                                   samesite="none")  # fmt: skip
            set_session_cookies(redirect, issued)
    return redirect

"""بروتوكول OIDC (T-019a، DS-11.R004): الاكتشاف و JWKS بذاكرة مؤقتة، و PKCE، والتحقق من رمز الهوية.

- مكتبة JOSE واحدة (``joserfc``، Q-41) للتوقيع والمفاتيح؛ لا SDK لمزود بعينه.
- الخوارزميات RS256 و ES256 وحدها: لا ``none`` ولا HS*، ومفاتيح JWKS غير RSA/EC تُهمل.
- النقل (``Transport``) يُحقن، فلا اتصال شبكي في الاختبارات. الإنتاج: HTTPS فقط، بلا تحويل،
  وبمهلة وحد لحجم الرد، وإلى عناوين مُصدِر يضبطه مدير المستأجر وحده.
- كل فشل ``OidcError`` بسبب مختصر يُكتب في التدقيق؛ لا يصل نصه إلى المستخدم.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol
from urllib.parse import quote

from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

ALGORITHMS = ("RS256", "ES256")
# RFC 8176: طرق تثبت عاملاً ثانياً (أو عاملاً قوياً) لدى مزود الهوية (Q-12).
SECOND_FACTOR_AMR = frozenset(
    {"mfa", "otp", "hwk", "swk", "sc", "fpt", "face", "iris", "retina", "vbm"}
)
MAX_RESPONSE_BYTES = 1_000_000


class OidcError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Transport(Protocol):
    def get_json(self, url: str) -> dict[str, Any]: ...

    def post_form(self, url: str, form: dict[str, str], auth: tuple[str, str]) -> dict[str, Any]:
        """``auth``: ``client_secret_basic`` (RFC 6749 §2.3.1)."""
        ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class UrllibTransport:
    """النقل الإنتاجي بالمكتبة القياسية (لا تبعية HTTP جديدة)."""

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect)

    def send(self, request: urllib.request.Request) -> dict[str, Any]:
        if not request.full_url.startswith("https://"):
            raise OidcError("insecure_url")
        request.add_header("Accept", "application/json")
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
        except OSError as exc:
            raise OidcError("idp_unavailable") from exc
        except (http.client.HTTPException, ValueError) as exc:  # رد ليس HTTP، أو عنوان غير صالح
            raise OidcError("idp_bad_response") from exc
        if len(body) > MAX_RESPONSE_BYTES:
            raise OidcError("idp_response_too_large")
        return _json_object(body)

    def get_json(self, url: str) -> dict[str, Any]:  # pragma: no cover - شبكة حقيقية
        return self.send(urllib.request.Request(url))  # noqa: S310 - send يقصرها على https

    def post_form(
        self, url: str, form: dict[str, str], auth: tuple[str, str]
    ) -> dict[str, Any]:  # pragma: no cover - شبكة حقيقية
        basic = base64.b64encode(f"{quote(auth[0], safe='')}:{quote(auth[1], safe='')}".encode())
        data = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in form.items())
        request = urllib.request.Request(url, data=data.encode(), method="POST")  # noqa: S310
        request.add_header("Authorization", f"Basic {basic.decode()}")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        return self.send(request)


def _json_object(body: bytes) -> dict[str, Any]:
    try:
        value = json.loads(body)
    except (ValueError, RecursionError) as exc:
        raise OidcError("idp_bad_response") from exc
    if not isinstance(value, dict):
        raise OidcError("idp_bad_response")
    return value


def pkce_challenge(verifier: str) -> str:
    """S256 (RFC 7636 §4.2)."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class Metadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str


_cache: dict[str, tuple[datetime, Any]] = {}


def clear_cache() -> None:
    _cache.clear()


def _cached(key: str, now: datetime, ttl: timedelta, load: Callable[[], Any], fresh: bool) -> Any:
    hit = _cache.get(key)
    if hit is None or fresh or now >= hit[0]:
        hit = (now + ttl, load())
        _cache[key] = hit
    return hit[1]


def discover(transport: Transport, issuer: str, now: datetime, ttl: timedelta) -> Metadata:
    def load() -> Metadata:
        doc = transport.get_json(f"{issuer}/.well-known/openid-configuration")
        if doc.get("issuer") != issuer:
            raise OidcError("issuer_mismatch")
        fields = ("authorization_endpoint", "token_endpoint", "jwks_uri")
        urls = [doc.get(name) for name in fields]
        https = [url for url in urls if isinstance(url, str) and url.startswith("https://")]
        if len(https) != len(fields):
            raise OidcError("bad_metadata")
        return Metadata(issuer, *https)

    result: Metadata = _cached(f"meta|{issuer}", now, ttl, load, fresh=False)
    return result


def _keys(transport: Transport, uri: str, now: datetime, ttl: timedelta, fresh: bool) -> KeySet:
    def load() -> KeySet:
        keys = transport.get_json(uri).get("keys")
        if not isinstance(keys, list):
            raise OidcError("bad_jwks")
        usable = [k for k in keys if isinstance(k, dict) and k.get("kty") in ("RSA", "EC")]
        try:
            return KeySet.import_key_set({"keys": usable})
        except (JoseError, ValueError) as exc:
            raise OidcError("bad_jwks") from exc

    result: KeySet = _cached(f"jwks|{uri}", now, ttl, load, fresh)
    return result


@dataclass(frozen=True)
class Expected:
    issuer: str
    client_id: str
    nonce_hash: str
    skew_seconds: int


def _decode(id_token: str, keys: KeySet) -> dict[str, Any]:
    try:
        return jwt.decode(id_token, keys, algorithms=ALGORITHMS).claims
    except (JoseError, ValueError) as exc:
        raise OidcError("bad_signature") from exc


def validate_id_token(
    transport: Transport,
    meta: Metadata,
    id_token: object,
    expected: Expected,
    now: datetime,
    ttl: timedelta,
) -> dict[str, Any]:
    """التوقيع، ثم ``iss`` و ``aud`` و ``azp`` و ``exp`` و ``iat`` (بسماحية الساعة) و ``nonce``.

    مفتاح غير معروف ← إعادة جلب JWKS مرة واحدة (تدوير مفاتيح المزود)."""
    if not isinstance(id_token, str):
        raise OidcError("missing_id_token")
    try:
        claims = _decode(id_token, _keys(transport, meta.jwks_uri, now, ttl, fresh=False))
    except OidcError:
        claims = _decode(id_token, _keys(transport, meta.jwks_uri, now, ttl, fresh=True))
    registry = jwt.JWTClaimsRegistry(
        now=int(now.timestamp()),
        leeway=expected.skew_seconds,
        iss={"essential": True, "value": expected.issuer},
        aud={"essential": True, "value": expected.client_id},
        sub={"essential": True},
        exp={"essential": True},
        iat={"essential": True},
    )
    try:
        registry.validate(claims)
    except JoseError as exc:
        raise OidcError(f"{exc.error}:{getattr(exc, 'claim', '')}") from exc
    audience = claims["aud"]
    multiple = isinstance(audience, list) and len(audience) > 1
    if ("azp" in claims or multiple) and claims.get("azp") != expected.client_id:
        raise OidcError("invalid_claim:azp")
    nonce = claims.get("nonce")
    nonce_hash = hashlib.sha256(nonce.encode()).hexdigest() if isinstance(nonce, str) else ""
    if not hmac.compare_digest(nonce_hash, expected.nonce_hash):
        raise OidcError("invalid_claim:nonce")
    return claims


def has_second_factor(claims: dict[str, Any]) -> bool:
    amr = claims.get("amr")
    return isinstance(amr, list) and any(value in SECOND_FACTOR_AMR for value in amr)

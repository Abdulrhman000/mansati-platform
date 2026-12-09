"""مزود OIDC محلي للاختبار (T-019a): مفاتيح RSA و EC، و JWKS، ورموز هوية موقعة، ونقطة رمز تتحقق من
PKCE وسر العميل. ينفذ ``oidc.Transport``، فلا اتصال شبكي في الاختبارات."""

from __future__ import annotations

import base64
import json
import secrets
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

from joserfc import jwt
from joserfc.jwk import ECKey, OctKey, RSAKey

from app.identity import oidc

CLIENT_ID = "mansati-test-client"
CLIENT_SECRET = "test-client-secret"  # noqa: S105 - سر اختبار
_DROP = object()


def _b64(data: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


class FakeIdP:
    def __init__(self, label: str = "idp") -> None:
        self.issuer = f"https://{label}-{secrets.token_hex(4)}.idp.test"
        self.rsa = RSAKey.generate_key(2048, parameters={"kid": "rsa-1"})
        self.ec = ECKey.generate_key("P-256", parameters={"kid": "ec-1"})
        self.codes: dict[str, dict[str, Any]] = {}
        self.calls: list[str] = []
        self.down = False
        self.metadata_overrides: dict[str, Any] = {}

    # --- oidc.Transport ---

    def get_json(self, url: str) -> dict[str, Any]:
        self.calls.append(url)
        if self.down:
            raise oidc.OidcError("idp_unavailable")
        if url == f"{self.issuer}/.well-known/openid-configuration":
            return {
                "issuer": self.issuer,
                "authorization_endpoint": f"{self.issuer}/authorize",
                "token_endpoint": f"{self.issuer}/token",
                "jwks_uri": f"{self.issuer}/jwks",
            } | self.metadata_overrides
        if url == f"{self.issuer}/jwks":
            secret = OctKey.generate_key(256).as_dict(private=True)  # يُهمل: ليس RSA/EC
            return {
                "keys": [self.rsa.as_dict(private=False), self.ec.as_dict(private=False), secret]
            }
        raise oidc.OidcError("not_found")

    def post_form(self, url: str, form: dict[str, str], auth: tuple[str, str]) -> dict[str, Any]:
        self.calls.append(url)
        grant = self.codes.pop(form.get("code", ""), None)  # الرمز لمرة واحدة
        if (
            url != f"{self.issuer}/token"
            or auth != (CLIENT_ID, CLIENT_SECRET)
            or grant is None
            or form.get("grant_type") != "authorization_code"
            or form.get("redirect_uri") != grant["redirect_uri"]
            or oidc.pkce_challenge(form.get("code_verifier", "")) != grant["challenge"]
        ):
            raise oidc.OidcError("token_error")
        return {"token_type": "Bearer", "access_token": "opaque", "id_token": grant["id_token"]}

    # --- المتصفح لدى المزود ---

    def authorize(
        self,
        authorization_url: str,
        *,
        sub: str,
        email: str,
        alg: str = "RS256",
        challenge: str | None = None,
        **overrides: Any,
    ) -> tuple[str, str]:
        """يحاكي دخول المستخدم: يعيد (code، state) لصفحة العودة. ``overrides`` تعدل المطالبات،
        و ``_DROP`` يحذف مطالبة."""
        query = {k: v[0] for k, v in parse_qs(urlsplit(authorization_url).query).items()}
        assert authorization_url.startswith(f"{self.issuer}/authorize?")
        assert query["response_type"] == "code" and query["code_challenge_method"] == "S256"
        assert query["client_id"] == CLIENT_ID and "openid" in query["scope"].split()
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": self.issuer,
            "aud": CLIENT_ID,
            "sub": sub,
            "email": email,
            "email_verified": True,
            "nonce": query["nonce"],
            "iat": now,
            "exp": now + 300,
            "amr": ["pwd", "mfa"],
        }
        claims = {k: v for k, v in (claims | overrides).items() if v is not _DROP}
        code = secrets.token_urlsafe(16)
        self.codes[code] = {
            "redirect_uri": query["redirect_uri"],
            "challenge": challenge or query["code_challenge"],
            "id_token": self.sign(claims, alg),
        }
        return code, query["state"]

    def sign(self, claims: dict[str, Any], alg: str = "RS256") -> str:
        if alg == "none":
            return f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(claims)}."
        if alg == "HS256":
            key: Any = OctKey.import_key(b"x" * 32)
            return jwt.encode({"alg": "HS256"}, claims, key, algorithms=["HS256"])
        if alg == "forged":  # المفتاح نفسه بالاسم، لكنه ليس مفتاح المزود
            key = RSAKey.generate_key(2048, parameters={"kid": "rsa-1"})
            return jwt.encode({"alg": "RS256", "kid": "rsa-1"}, claims, key)
        key = self.ec if alg == "ES256" else self.rsa
        return jwt.encode({"alg": alg, "kid": key.kid}, claims, key)

    def rotate(self) -> None:
        self.rsa = RSAKey.generate_key(2048, parameters={"kid": f"rsa-{secrets.token_hex(2)}"})


DROP = _DROP

"""توقيع الرخصة والتحقق منها دون اتصال بـ Ed25519 (C11، DS-12.R001، ADR-001؛ T-007a).

**الصيغة:** JWT مضغوط (JWS، RFC 7515) بخوارزمية ``EdDSA`` (RFC 8037):
``base64url(header).base64url(payload).base64url(signature)``، والترويسة بالضبط
``{"alg": "EdDSA", "kid": ..., "typ": "mansati-license+jwt"}``. أي ترويسة أخرى مرفوضة (لا ``none``
ولا خلط خوارزميات). كتبناه بـ ``cryptography`` مباشرة، بلا مكتبة JOSE، لأن الصيغة ثابتة وصغيرة.

**المفاتيح الموثوقة (``TrustedKeys``):**
- المفتاح العام الإنتاجي يُشحن مع المنتج في ``config/licensing/production_public_key.pem``، والمفتاح
  الخاص لا يغادر المالك (ADR-001 §5). غيابه في ``production`` ← لا إقلاع.
- في ``development`` و ``test`` فقط: مفتاح تطوير إضافي من ``MANSATI_LICENSE_DEV_PUBLIC_KEY``
  (base64url لـ 32 بايت). يُرفض هذا المتغير في ``production`` بدل تجاهله.

``kid`` = أول 16 خانة hex من sha256 للمفتاح العام الخام؛ مفتاح غير معروف ← رخصة مرفوضة.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ENVIRONMENTS = frozenset({"development", "test", "production"})
PRODUCTION_PUBLIC_KEY_PATH = (
    Path(__file__).resolve().parents[3] / "config" / "licensing" / "production_public_key.pem"
)
DEV_PUBLIC_KEY_ENV = "MANSATI_LICENSE_DEV_PUBLIC_KEY"
TOKEN_TYPE = "mansati-license+jwt"  # noqa: S105 - نوع الوسيط في الترويسة، لا سر
# ثوابت صيغة وأمن لا إعدادات تشغيل (كما Q-46): حد حجم الرمز، وطول kid.
MAX_TOKEN_BYTES = 16_384
KID_HEX = 16


class LicenseConfigError(ValueError):
    """المفاتيح الموثوقة ناقصة أو غير صالحة، أو مفتاح تطوير في الإنتاج."""


class LicenseInvalid(Exception):
    """رخصة مرفوضة (فشل مغلق). ``code`` رمز ثابت للاختبارات والواجهة، والرسالة عربية."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def key_id(public_key: Ed25519PublicKey) -> str:
    raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()[:KID_HEX]


def encode_public_key(public_key: Ed25519PublicKey) -> str:
    """base64url بلا حشو لـ 32 بايت: قيمة ``MANSATI_LICENSE_DEV_PUBLIC_KEY``."""
    raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return _b64encode(raw)


def decode_public_key(text: str) -> Ed25519PublicKey:
    try:
        return Ed25519PublicKey.from_public_bytes(_b64decode(text.strip()))
    except (ValueError, LicenseInvalid) as exc:
        raise LicenseConfigError(f"{DEV_PUBLIC_KEY_ENV} ليس مفتاح Ed25519 عاماً صالحاً") from exc


@dataclass(frozen=True)
class TrustedKeys:
    """المفاتيح العامة الموثوقة للبيئة، و ``production_kid`` مفتاح الإنتاج إن وُجد."""

    environment: str
    keys: Mapping[str, Ed25519PublicKey]
    production_kid: str | None

    @classmethod
    def load(
        cls,
        environment: str,
        production_key_path: Path = PRODUCTION_PUBLIC_KEY_PATH,
        dev_public_key: str | None = None,
    ) -> TrustedKeys:
        if environment not in ENVIRONMENTS:
            raise LicenseConfigError(
                f"MANSATI_ENVIRONMENT مطلوب، وقيمه: {', '.join(sorted(ENVIRONMENTS))}"
            )
        keys: dict[str, Ed25519PublicKey] = {}
        production_kid = None
        if production_key_path.is_file():
            loaded = serialization.load_pem_public_key(production_key_path.read_bytes())
            if not isinstance(loaded, Ed25519PublicKey):
                raise LicenseConfigError(f"المفتاح الإنتاجي ليس Ed25519: {production_key_path}")
            production_kid = key_id(loaded)
            keys[production_kid] = loaded
        if environment == "production":
            if dev_public_key:
                raise LicenseConfigError(f"{DEV_PUBLIC_KEY_ENV} مرفوض في الإنتاج")
            if production_kid is None:
                raise LicenseConfigError(
                    f"المفتاح العام الإنتاجي غير مضمّن في المنتج: {production_key_path}"
                )
        elif dev_public_key:
            dev = decode_public_key(dev_public_key)
            keys[key_id(dev)] = dev
        return cls(environment, keys, production_kid)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> TrustedKeys:
        env = os.environ if env is None else env
        return cls.load(
            env.get("MANSATI_ENVIRONMENT", ""), dev_public_key=env.get(DEV_PUBLIC_KEY_ENV)
        )


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    if not text or "=" in text or len(text) % 4 == 1:
        raise LicenseInvalid("malformed", "ترميز base64url غير صالح في الرخصة")
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise LicenseInvalid("malformed", "ترميز base64url غير صالح في الرخصة") from exc


def _json_part(data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise LicenseInvalid("malformed", "جزء الرخصة ليس JSON صالحاً") from exc
    if not isinstance(value, dict):
        raise LicenseInvalid("malformed", "جزء الرخصة ليس كائن JSON")
    return value


def sign(private_key: Ed25519PrivateKey, payload: Mapping[str, Any], typ: str = TOKEN_TYPE) -> str:
    """يوقّع الحمولة. للاختبارات وأدوات التطوير؛ إصدار الرخص الإنتاجية أداة لدى المالك.

    ``typ`` يميّز الوثيقة الموقعة (الرخصة، أو كتالوج الباقات في C15) فلا تُقبل إحداهما مكان الأخرى."""
    header = {"alg": "EdDSA", "kid": key_id(private_key.public_key()), "typ": typ}
    parts = [
        _b64encode(json.dumps(part, ensure_ascii=False, sort_keys=True).encode("utf-8"))
        for part in (header, payload)
    ]
    signing_input = ".".join(parts).encode("ascii")
    return f"{signing_input.decode('ascii')}.{_b64encode(private_key.sign(signing_input))}"


def verify(token: str, trusted: TrustedKeys, typ: str = TOKEN_TYPE) -> tuple[str, dict[str, Any]]:
    """يتحقق من الصيغة والتوقيع ويعيد ``(kid, payload)``. لا يفحص المطالبات (claims.py)."""
    token = token.strip()
    if not token:
        raise LicenseInvalid("missing", "لا رخصة مثبتة")
    if len(token.encode("utf-8")) > MAX_TOKEN_BYTES or token.count(".") != 2:
        raise LicenseInvalid("malformed", "صيغة الرخصة غير صالحة")
    header_b64, payload_b64, signature_b64 = token.split(".")
    header = _json_part(_b64decode(header_b64))
    if set(header) != {"alg", "kid", "typ"} or header["alg"] != "EdDSA" or (header["typ"] != typ):
        raise LicenseInvalid("malformed", "ترويسة الرخصة غير مقبولة")
    kid = header["kid"]
    public_key = trusted.keys.get(kid) if isinstance(kid, str) else None
    if public_key is None:
        raise LicenseInvalid("unknown_key", "الرخصة موقعة بمفتاح غير موثوق في هذه البيئة")
    try:
        public_key.verify(_b64decode(signature_b64), f"{header_b64}.{payload_b64}".encode("ascii"))
    except InvalidSignature as exc:
        raise LicenseInvalid("bad_signature", "توقيع الرخصة غير صالح") from exc
    return kid, _json_part(_b64decode(payload_b64))

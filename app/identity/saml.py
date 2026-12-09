"""بروتوكول SAML 2.0 لمزود الخدمة (T-019b، DS-11.R004): AuthnRequest بربط HTTP-Redirect، والتحقق من
Response يصل بربط HTTP-POST. لا جلب Metadata: عناوين المزود وشهاداته يضبطها مدير المستأجر.

فشل مغلق في كل خطوة، وكل فشل ``SamlError`` بسبب مختصر يُكتب في التدقيق ولا يصل إلى المستخدم:
- XML مُحصَّن: لا DTD ولا كيانات ولا شبكة، وحد للحجم.
- التوقيع بمكتبة واحدة (``signxml`` فوق ``lxml``، Q-41) وبشهادات المزود المضبوطة وحدها، RSA-SHA256
  فأقوى؛ SHA-1 مرفوض. توقيع التأكيد إلزامي، إلا أن يغطيه توقيع الـ Response كله.
- منع التغليف (Signature Wrapping): تأكيد واحد فقط في الوثيقة ابناً مباشراً للـ Response، والتوقيع
  ابن مباشر للعنصر الموقّع ومرجعه معرّفه، ولا يُقرأ بعد التحقق إلا العنصر الذي أعادته المكتبة من
  النص الموقّع (``signed_xml``).
- ``Issuer`` و ``Audience`` و ``Destination``/``Recipient`` و ``InResponseTo`` (معرّف طلب مخزن
  مجزأً)، و ``NotBefore``/``NotOnOrAfter`` بسماحية الساعة، و ``SubjectConfirmation`` بطريقة bearer.
  رد بلا ``InResponseTo`` (يبدأ من المزود) مرفوض.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode
from xml.sax.saxutils import escape, quoteattr

from lxml import etree
from signxml.algorithms import DigestAlgorithm, SignatureMethod
from signxml.exceptions import SignXMLException
from signxml.verifier import SignatureConfiguration, XMLVerifier

NS = {
    "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
    "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
}
SIGNATURE_METHODS = frozenset(
    {SignatureMethod.RSA_SHA256, SignatureMethod.RSA_SHA384, SignatureMethod.RSA_SHA512}
)
DIGEST_ALGORITHMS = frozenset(
    {DigestAlgorithm.SHA256, DigestAlgorithm.SHA384, DigestAlgorithm.SHA512}
)
# AuthnContextClassRef تثبت عاملين (Q-12): ملف REFEDS، وما تعلنه المزودات الشائعة للعامل الثاني.
MFA_CONTEXTS = frozenset(
    {
        "https://refeds.org/profile/mfa",
        "http://schemas.microsoft.com/claims/multipleauthn",
        "urn:oasis:names:tc:SAML:2.0:ac:classes:MobileTwoFactorContract",
        "urn:oasis:names:tc:SAML:2.0:ac:classes:MobileTwoFactorUnregistered",
        "urn:oasis:names:tc:SAML:2.0:ac:classes:TimeSyncToken",
        "urn:oasis:names:tc:SAML:2.0:ac:classes:SmartcardPKI",
    }
)
MAX_RESPONSE_BYTES = 256_000
SUCCESS = "urn:oasis:names:tc:SAML:2.0:status:Success"
BEARER = "urn:oasis:names:tc:SAML:2.0:cm:bearer"
EMAIL_FORMAT = "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"
POST_BINDING = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
_FRACTION = re.compile(r"(\.\d{6})\d+")


class SamlError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def new_request_id() -> str:
    """``xs:ID`` يبدأ بحرف أو شرطة سفلية."""
    return f"_{secrets.token_hex(20)}"


def request_id_hash(request_id: str) -> str:
    return hashlib.sha256(request_id.encode()).hexdigest()


def _instant(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def authn_request(
    request_id: str, *, sp_entity_id: str, acs_url: str, destination: str, now: datetime
) -> str:
    return (
        f'<samlp:AuthnRequest xmlns:samlp="{NS["samlp"]}" xmlns:saml="{NS["saml"]}" '
        f'ID={quoteattr(request_id)} Version="2.0" IssueInstant="{_instant(now)}" '
        f"Destination={quoteattr(destination)} AssertionConsumerServiceURL={quoteattr(acs_url)} "
        f'ProtocolBinding="{POST_BINDING}"><saml:Issuer>{escape(sp_entity_id)}</saml:Issuer>'
        "</samlp:AuthnRequest>"
    )


def redirect_url(sso_url: str, request_xml: str, relay_state: str) -> str:
    """ربط HTTP-Redirect: DEFLATE خام ثم Base64 في ``SAMLRequest``، ومعه ``RelayState``."""
    deflater = zlib.compressobj(9, zlib.DEFLATED, -15)
    raw = deflater.compress(request_xml.encode()) + deflater.flush()
    query = urlencode({"SAMLRequest": base64.b64encode(raw).decode(), "RelayState": relay_state})
    return f"{sso_url}{'&' if '?' in sso_url else '?'}{query}"


@dataclass(frozen=True)
class Expected:
    idp_entity_id: str
    sp_entity_id: str
    acs_url: str
    request_id_hash: str
    skew_seconds: int


@dataclass(frozen=True)
class Assertion:
    name_id: str
    name_id_format: str | None
    attributes: dict[str, tuple[str, ...]]
    authn_contexts: tuple[str, ...]

    def email(self, attribute: str | None) -> str | None:
        """من السمة المضبوطة، وإلا من NameID بصيغة emailAddress."""
        if attribute:
            values = self.attributes.get(attribute, ())
            return values[0] if values else None
        return self.name_id if self.name_id_format == EMAIL_FORMAT else None

    @property
    def has_mfa(self) -> bool:
        return any(ref in MFA_CONTEXTS for ref in self.authn_contexts)


def _parser() -> Any:
    return etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False,
        huge_tree=False,
    )  # fmt: skip


def _parse(data: bytes) -> Any:
    try:
        root = etree.fromstring(data, parser=_parser())
    except etree.XMLSyntaxError as exc:
        raise SamlError("bad_xml") from exc
    docinfo = root.getroottree().docinfo
    if docinfo.doctype or docinfo.internalDTD is not None or docinfo.externalDTD is not None:
        raise SamlError("dtd_forbidden")
    if next(root.iter(etree.Entity), None) is not None:  # pragma: no cover - لا كيان بلا DTD
        raise SamlError("dtd_forbidden")
    return root


def _decode(encoded: str) -> bytes:
    compact = "".join(encoded.split())
    if len(compact) > (MAX_RESPONSE_BYTES // 3 + 1) * 4:
        raise SamlError("response_too_large")
    try:
        return base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SamlError("bad_encoding") from exc


def _q(prefix: str, name: str) -> str:
    return f"{{{NS[prefix]}}}{name}"


def _check_algorithms(signature: Any) -> None:
    method = signature.find("ds:SignedInfo/ds:SignatureMethod", NS)
    digests = signature.findall("ds:SignedInfo/ds:Reference/ds:DigestMethod", NS)
    allowed_methods = {m.value for m in SIGNATURE_METHODS}
    allowed_digests = {d.value for d in DIGEST_ALGORITHMS}
    if method is None or method.get("Algorithm") not in allowed_methods:
        raise SamlError("weak_algorithm")
    if not digests or any(d.get("Algorithm") not in allowed_digests for d in digests):
        raise SamlError("weak_algorithm")


def _verify(element: Any, certificates: tuple[str, ...]) -> Any:
    """التوقيع ابن مباشر لـ ``element`` ومرجعه هو نفسه؛ يُعاد العنصر الموقّع كما أعادته المكتبة."""
    _check_algorithms(element.find("ds:Signature", NS))
    data = etree.tostring(element, with_tail=False)
    config = SignatureConfiguration(
        location="./", expect_references=1, signature_methods=SIGNATURE_METHODS,
        digest_algorithms=DIGEST_ALGORITHMS,
    )  # fmt: skip
    for pem in certificates:  # أكثر من شهادة: تدوير مفاتيح المزود
        try:
            result = XMLVerifier().verify(
                data, x509_cert=pem, expect_config=config, parser=_parser()
            )
        except (SignXMLException, ValueError):
            continue
        signed = result.signed_xml  # type: ignore[union-attr]
        if signed is None or signed.tag != element.tag or signed.get("ID") != element.get("ID"):
            raise SamlError("signature_reference")
        return signed
    raise SamlError("bad_signature")


def _time(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(_FRACTION.sub(r"\1", value.strip()))
    except ValueError as exc:
        raise SamlError("bad_time") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _text(element: Any) -> str:
    return (element.text or "").strip() if element is not None else ""


def _matches_request(value: str | None, expected: Expected) -> bool:
    return value is not None and hmac.compare_digest(
        request_id_hash(value), expected.request_id_hash
    )


def _signed_parts(root: Any, certificates: tuple[str, ...]) -> tuple[Any, Any]:
    """(الـ Response، والتأكيد) من النص الموقّع وحده."""
    if root.tag != _q("samlp", "Response"):
        raise SamlError("bad_response")
    if root.find(".//saml:EncryptedAssertion", NS) is not None:
        raise SamlError("encrypted_assertion")
    found = root.findall(".//saml:Assertion", NS)
    if len(found) != 1 or found[0].getparent() is not root:
        raise SamlError("assertion_count")
    response = root
    if root.find("ds:Signature", NS) is not None:
        response = _verify(root, certificates)
    if found[0].find("ds:Signature", NS) is not None:
        return response, _verify(found[0], certificates)
    if response is root:
        raise SamlError("unsigned_assertion")
    return response, response.find("saml:Assertion", NS)


def _check_response(response: Any, expected: Expected) -> None:
    status = response.find("samlp:Status/samlp:StatusCode", NS)
    if status is None or status.get("Value") != SUCCESS:
        raise SamlError("idp_status")
    if response.get("Destination") != expected.acs_url:
        raise SamlError("invalid_destination")
    in_response_to = response.get("InResponseTo")
    if in_response_to is None:
        raise SamlError("unsolicited")
    if not _matches_request(in_response_to, expected):
        raise SamlError("invalid_in_response_to")
    issuer = response.find("saml:Issuer", NS)
    if issuer is not None and _text(issuer) != expected.idp_entity_id:
        raise SamlError("invalid_issuer")


def _check_window(element: Any, now: datetime, skew: timedelta, require_end: bool) -> None:
    not_before, not_after = element.get("NotBefore"), element.get("NotOnOrAfter")
    if not_before is not None and now + skew < _time(not_before):
        raise SamlError("not_yet_valid")
    if not_after is None:
        if require_end:
            raise SamlError("missing_expiry")
    elif now - skew >= _time(not_after):
        raise SamlError("expired")


def _check_bearer(assertion: Any, expected: Expected, now: datetime, skew: timedelta) -> None:
    confirmations = [
        c
        for c in assertion.findall("saml:Subject/saml:SubjectConfirmation", NS)
        if c.get("Method") == BEARER
    ]
    if not confirmations:
        raise SamlError("no_bearer")
    reason = ""
    for confirmation in confirmations:  # يكفي تأكيد bearer واحد صالح
        data = confirmation.find("saml:SubjectConfirmationData", NS)
        try:
            if data is None or data.get("Recipient") != expected.acs_url:
                raise SamlError("invalid_recipient")
            if data.get("InResponseTo") is None:
                raise SamlError("unsolicited")
            if not _matches_request(data.get("InResponseTo"), expected):
                raise SamlError("invalid_in_response_to")
            _check_window(data, now, skew, require_end=True)
            return
        except SamlError as exc:
            reason = exc.reason
    raise SamlError(reason)


def _check_assertion(assertion: Any, expected: Expected, now: datetime) -> Assertion:
    skew = timedelta(seconds=expected.skew_seconds)
    if _text(assertion.find("saml:Issuer", NS)) != expected.idp_entity_id:
        raise SamlError("invalid_issuer")
    conditions = assertion.find("saml:Conditions", NS)
    if conditions is None:
        raise SamlError("missing_conditions")
    _check_window(conditions, now, skew, require_end=False)
    restrictions = conditions.findall("saml:AudienceRestriction", NS)
    audiences = [[_text(a) for a in r.findall("saml:Audience", NS)] for r in restrictions]
    if not audiences or any(expected.sp_entity_id not in group for group in audiences):
        raise SamlError("invalid_audience")
    _check_bearer(assertion, expected, now, skew)
    name_id = assertion.find("saml:Subject/saml:NameID", NS)
    if not _text(name_id) or len(_text(name_id)) > 255:
        raise SamlError("bad_name_id")
    if assertion.find("saml:AuthnStatement", NS) is None:
        raise SamlError("missing_authn_statement")
    refs = "saml:AuthnStatement/saml:AuthnContext/saml:AuthnContextClassRef"
    attributes: dict[str, tuple[str, ...]] = {}
    for attribute in assertion.iterfind("saml:AttributeStatement/saml:Attribute", NS):
        values = (_text(v) for v in attribute.findall("saml:AttributeValue", NS))
        attributes[attribute.get("Name", "")] = tuple(v for v in values if v)
    return Assertion(
        name_id=_text(name_id),
        name_id_format=name_id.get("Format"),
        attributes=attributes,
        authn_contexts=tuple(_text(ref) for ref in assertion.iterfind(refs, NS)),
    )


def validate_response(
    encoded: str, certificates: tuple[str, ...], expected: Expected, now: datetime
) -> Assertion:
    """``SAMLResponse`` (Base64) ← تأكيد متحقق منه، أو ``SamlError``."""
    response, assertion = _signed_parts(_parse(_decode(encoded)), certificates)
    _check_response(response, expected)
    return _check_assertion(assertion, expected, now)

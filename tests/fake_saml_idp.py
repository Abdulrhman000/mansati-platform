"""مزود SAML 2.0 محلي للاختبار (T-019b): مفتاح RSA وشهادة ذاتية التوقيع، واستقبال AuthnRequest
بربط HTTP-Redirect، وإصدار Response موقّع (التأكيد أو الرد أو كلاهما) بـ signxml. لا اتصال شبكي.

``response(...)`` يعيد XML (bytes) ليعدّله الاختبار (هجمات التغليف وغيرها)، و ``encode`` يحوله إلى
قيمة ``SAMLResponse``."""

from __future__ import annotations

import base64
import secrets
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape, quoteattr

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from lxml import etree
from signxml import XMLSigner

from app.identity import saml

REFEDS_MFA = "https://refeds.org/profile/mfa"
PASSWORD_CONTEXT = "urn:oasis:names:tc:SAML:2.0:ac:classes:PasswordProtectedTransport"  # noqa: S105 - صنف سياق لا سر
EXC_C14N = "http://www.w3.org/2001/10/xml-exc-c14n#"
_PLACEHOLDER = f'<ds:Signature xmlns:ds="{saml.NS["ds"]}" Id="placeholder"/>'


def key_and_cert(cn: str = "fake-saml-idp") -> tuple[rsa.RSAPrivateKey, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    return key, cert.public_bytes(serialization.Encoding.PEM).decode()


class _WeakSigner(XMLSigner):
    """يسمح بـ SHA-1 (ترفضه signxml افتراضياً) لاختبار رفضه عند التحقق."""

    def check_deprecated_methods(self) -> None:
        return None


def sign(element: Any, key: Any, cert: str, algorithm: str = "rsa-sha256") -> Any:
    digest = "sha1" if algorithm.endswith("sha1") else "sha256"
    signer_class = _WeakSigner if digest == "sha1" else XMLSigner
    signer = signer_class(
        signature_algorithm=algorithm, digest_algorithm=digest, c14n_algorithm=EXC_C14N
    )
    return signer.sign(element, key=key, cert=cert, reference_uri=element.get("ID"))


def encode(xml: bytes) -> str:
    return base64.b64encode(xml).decode()


def find(root: Any, path: str) -> Any:
    return root.find(path, saml.NS)


@dataclass(frozen=True)
class Request:
    id: str
    acs_url: str
    issuer: str
    destination: str


class FakeSamlIdP:
    def __init__(self, label: str = "saml") -> None:
        self.entity_id = f"https://{label}-{secrets.token_hex(4)}.idp.test/saml"
        self.sso_url = f"{self.entity_id}/sso"
        self.key, self.cert = key_and_cert(label)

    def receive(self, redirect_url: str) -> tuple[Request, str]:
        """المتصفح لدى المزود: يفك AuthnRequest (DEFLATE خام + Base64) ويعيده مع RelayState."""
        assert redirect_url.startswith(f"{self.sso_url}?")
        query = {k: v[0] for k, v in parse_qs(urlsplit(redirect_url).query).items()}
        xml = zlib.decompress(base64.b64decode(query["SAMLRequest"]), -15)
        root = etree.fromstring(xml)
        assert root.tag == f"{{{saml.NS['samlp']}}}AuthnRequest"
        assert root.get("ProtocolBinding") == saml.POST_BINDING
        request = Request(
            root.get("ID"),
            root.get("AssertionConsumerServiceURL"),
            find(root, "saml:Issuer").text,
            root.get("Destination"),
        )
        return request, query["RelayState"]

    def response(
        self,
        request: Request,
        *,
        name_id: str,
        name_id_format: str = saml.EMAIL_FORMAT,
        attributes: dict[str, str] | None = None,
        context: str = REFEDS_MFA,
        sign_assertion: bool = True,
        sign_response: bool = False,
        algorithm: str = "rsa-sha256",
        key: Any = None,
        cert: str | None = None,
        **overrides: Any,
    ) -> bytes:
        """``overrides``: issuer و audience و destination و recipient و in_response_to
        و assertion_in_response_to و not_before و not_on_or_after و bearer_not_on_or_after
        و status و method؛ ``None`` يحذف السمة."""
        now = datetime.now(UTC)
        stamp = saml._instant  # noqa: SLF001 - التنسيق نفسه
        values: dict[str, Any] = {
            "issuer": self.entity_id,
            "audience": request.issuer,
            "destination": request.acs_url,
            "recipient": request.acs_url,
            "in_response_to": request.id,
            "assertion_in_response_to": request.id,
            "not_before": stamp(now - timedelta(seconds=5)),
            "not_on_or_after": stamp(now + timedelta(minutes=5)),
            "bearer_not_on_or_after": stamp(now + timedelta(minutes=5)),
            "status": saml.SUCCESS,
            "method": saml.BEARER,
        } | overrides

        def attr(name: str, key_: str) -> str:
            value = values[key_]
            return "" if value is None else f" {name}={quoteattr(value)}"

        attrs = "".join(
            f"<saml:Attribute Name={quoteattr(k)}><saml:AttributeValue>{escape(v)}"
            "</saml:AttributeValue></saml:Attribute>"
            for k, v in (attributes or {}).items()
        )
        assertion_id, response_id = f"_a{secrets.token_hex(8)}", f"_r{secrets.token_hex(8)}"
        assertion = etree.fromstring(
            f'<saml:Assertion xmlns:saml="{saml.NS["saml"]}" ID="{assertion_id}" Version="2.0" '
            f'IssueInstant="{stamp(now)}"><saml:Issuer>{escape(values["issuer"])}</saml:Issuer>'
            f"{_PLACEHOLDER}<saml:Subject>"
            f"<saml:NameID Format={quoteattr(name_id_format)}>{escape(name_id)}</saml:NameID>"
            f"<saml:SubjectConfirmation{attr('Method', 'method')}><saml:SubjectConfirmationData"
            f"{attr('Recipient', 'recipient')}{attr('InResponseTo', 'assertion_in_response_to')}"
            f"{attr('NotOnOrAfter', 'bearer_not_on_or_after')}/></saml:SubjectConfirmation>"
            f"</saml:Subject><saml:Conditions{attr('NotBefore', 'not_before')}"
            f"{attr('NotOnOrAfter', 'not_on_or_after')}><saml:AudienceRestriction>"
            f"<saml:Audience>{escape(values['audience'])}</saml:Audience>"
            "</saml:AudienceRestriction></saml:Conditions>"
            f'<saml:AuthnStatement AuthnInstant="{stamp(now)}"><saml:AuthnContext>'
            f"<saml:AuthnContextClassRef>{escape(context)}</saml:AuthnContextClassRef>"
            "</saml:AuthnContext></saml:AuthnStatement>"
            f"<saml:AttributeStatement>{attrs}</saml:AttributeStatement></saml:Assertion>"
        )
        key, cert = key or self.key, cert or self.cert
        if sign_assertion:
            assertion = sign(assertion, key, cert, algorithm)
        else:
            assertion.remove(find(assertion, "ds:Signature"))
        response = etree.fromstring(
            f'<samlp:Response xmlns:samlp="{saml.NS["samlp"]}" xmlns:saml="{saml.NS["saml"]}" '
            f'ID="{response_id}" Version="2.0" IssueInstant="{stamp(now)}"'
            f"{attr('Destination', 'destination')}{attr('InResponseTo', 'in_response_to')}>"
            f"<saml:Issuer>{escape(values['issuer'])}</saml:Issuer>"
            f"{_PLACEHOLDER if sign_response else ''}<samlp:Status>"
            f"<samlp:StatusCode Value={quoteattr(values['status'])}/></samlp:Status>"
            "</samlp:Response>"
        )
        response.append(assertion)
        if sign_response:
            response = sign(response, key, cert, algorithm)
        return etree.tostring(response)

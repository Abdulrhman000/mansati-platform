"""T-019b2: التحقق من SAML Response دون قاعدة (app/identity/saml.py) بمزود محلي
(tests/fake_saml_idp.py): التوقيع وخوارزمياته، والتغليف، والشروط، و XML المحصّن، وتدوير الشهادات."""

from __future__ import annotations

import base64
import copy
from datetime import UTC, datetime, timedelta

import pytest
from lxml import etree

from app.identity import saml
from tests.fake_saml_idp import (
    PASSWORD_CONTEXT,
    FakeSamlIdP,
    Request,
    encode,
    find,
    key_and_cert,
    sign,
)

IDP = FakeSamlIdP()
SP = "https://mansati.test/saml"
ACS = "https://mansati.test/api/auth/saml/acs"
REQUEST = Request(saml.new_request_id(), ACS, SP, IDP.sso_url)
EMAIL = "user@example.test"


def _expected(request: Request = REQUEST) -> saml.Expected:
    return saml.Expected(IDP.entity_id, SP, ACS, saml.request_id_hash(request.id), 120)


def _validate(xml: bytes, certs=(IDP.cert,), now=None) -> saml.Assertion:
    return saml.validate_response(encode(xml), certs, _expected(), now or datetime.now(UTC))


def _reason(xml: bytes, **kwargs) -> str:
    with pytest.raises(saml.SamlError) as caught:
        _validate(xml, **kwargs)
    return caught.value.reason


def _response(**kwargs) -> bytes:
    return IDP.response(REQUEST, name_id=kwargs.pop("name_id", EMAIL), **kwargs)


# --- المسار السعيد ---


@pytest.mark.parametrize(
    ("sign_assertion", "sign_response"), [(True, False), (False, True), (True, True)]
)
def test_signed_assertion_or_signed_response_is_accepted(sign_assertion, sign_response):
    xml = _response(
        sign_assertion=sign_assertion, sign_response=sign_response, attributes={"mail": "M@x.test"}
    )
    assertion = _validate(xml)
    assert assertion.name_id == EMAIL and assertion.name_id_format == saml.EMAIL_FORMAT
    assert assertion.has_mfa and assertion.authn_contexts == ("https://refeds.org/profile/mfa",)
    assert assertion.email(None) == EMAIL
    assert assertion.email("mail") == "M@x.test" and assertion.email("missing") is None


def test_password_context_is_not_mfa_and_opaque_name_id_has_no_email():
    persistent = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
    xml = _response(context=PASSWORD_CONTEXT, name_id="opaque-1", name_id_format=persistent)
    assertion = _validate(xml)
    assert not assertion.has_mfa and assertion.email(None) is None


def test_authn_request_round_trips_through_the_redirect_binding():
    request_id = saml.new_request_id()
    assert request_id.startswith("_") and len(request_id) == 41
    now = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    xml = saml.authn_request(request_id, sp_entity_id=SP, acs_url=ACS, destination=IDP.sso_url,
                             now=now)  # fmt: skip
    assert 'IssueInstant="2026-12-09T10:00:00Z"' in xml
    received, relay = IDP.receive(saml.redirect_url(IDP.sso_url, xml, "relay-123"))
    assert received == Request(request_id, ACS, SP, IDP.sso_url) and relay == "relay-123"
    with_query = saml.redirect_url(f"{IDP.sso_url}?tenant=x", xml, "r")
    assert with_query.startswith(f"{IDP.sso_url}?tenant=x&SAMLRequest=")


# --- التوقيع ---


def test_unsigned_assertion_is_rejected():
    assert _reason(_response(sign_assertion=False)) == "unsigned_assertion"


def test_signature_by_another_key_is_rejected():
    other_key, other_cert = key_and_cert("attacker")
    assert _reason(_response(key=other_key, cert=other_cert)) == "bad_signature"
    # شهادة المهاجم داخل KeyInfo لا تُعتمد: الشهادات المضبوطة وحدها
    assert _reason(_response(key=other_key, cert=other_cert, sign_response=True)) == "bad_signature"


def test_tampered_signed_content_is_rejected():
    root = etree.fromstring(_response())
    find(root, "saml:Assertion/saml:Subject/saml:NameID").text = "admin@example.test"
    assert _reason(etree.tostring(root)) == "bad_signature"
    signed_response = etree.fromstring(_response(sign_assertion=False, sign_response=True))
    find(signed_response, "saml:Assertion/saml:Subject/saml:NameID").text = "admin@example.test"
    assert _reason(etree.tostring(signed_response)) == "bad_signature"


def test_sha1_is_rejected_before_verification():
    assert _reason(_response(algorithm="rsa-sha1")) == "weak_algorithm"
    root = etree.fromstring(_response())  # التوقيع SHA-256 لكن الملخص معلن SHA-1
    digest = find(root, "saml:Assertion/ds:Signature/ds:SignedInfo/ds:Reference/ds:DigestMethod")
    digest.set("Algorithm", "http://www.w3.org/2000/09/xmldsig#sha1")
    assert _reason(etree.tostring(root)) == "weak_algorithm"


def test_certificate_rotation_accepts_any_configured_certificate():
    new_key, new_cert = key_and_cert("rotated")
    old_and_new = (IDP.cert, new_cert)
    assert _validate(_response(), certs=old_and_new).name_id == EMAIL
    assert _validate(_response(key=new_key, cert=new_cert), certs=old_and_new).name_id == EMAIL
    assert _reason(_response(key=new_key, cert=new_cert)) == "bad_signature"  # الجديدة غير مضبوطة


# --- التغليف (Signature Wrapping) ---


def _evil_assertion(signed: etree._Element) -> etree._Element:
    evil = copy.deepcopy(signed)
    evil.set("ID", "_evil")
    find(evil, "saml:Subject/saml:NameID").text = "admin@example.test"
    return evil


def test_injected_unsigned_assertion_is_rejected():
    root = etree.fromstring(_response())
    evil = _evil_assertion(find(root, "saml:Assertion"))
    evil.remove(find(evil, "ds:Signature"))
    root.insert(2, evil)  # قبل التأكيد الموقّع
    assert _reason(etree.tostring(root)) == "assertion_count"


def test_moved_signed_assertion_is_rejected():
    root = etree.fromstring(_response())
    signed = find(root, "saml:Assertion")
    evil = _evil_assertion(signed)  # يحمل توقيعاً مرجعه التأكيد الأصلي
    root.remove(signed)
    extensions = etree.SubElement(root, f"{{{saml.NS['samlp']}}}Extensions")
    extensions.append(signed)
    root.append(evil)
    assert _reason(etree.tostring(root)) == "assertion_count"
    # والتوقيع المنقول وحده (التأكيد الأصلي محذوف) لا يجد مرجعه
    root = etree.fromstring(_response())
    signed = find(root, "saml:Assertion")
    evil = _evil_assertion(signed)
    root.remove(signed)
    root.append(evil)
    assert _reason(etree.tostring(root)) == "bad_signature"


def test_signature_must_reference_the_element_that_carries_it():
    root = etree.fromstring(_response(sign_assertion=False))
    assertion = find(root, "saml:Assertion")
    subject = find(assertion, "saml:Subject")
    subject.set("ID", "_subject")
    signed_subject = sign(copy.deepcopy(subject), IDP.key, IDP.cert)
    signature = find(signed_subject, "ds:Signature")
    assertion.insert(1, signature)  # توقيع صالح لـ Subject وحده داخل التأكيد
    assert _reason(etree.tostring(root)) == "signature_reference"


def test_nested_or_encrypted_assertions_are_rejected():
    root = etree.fromstring(_response())
    signed = find(root, "saml:Assertion")
    root.remove(signed)
    wrapper = etree.SubElement(root, f"{{{saml.NS['samlp']}}}Extensions")
    wrapper.append(signed)
    assert _reason(etree.tostring(root)) == "assertion_count"
    encrypted = etree.fromstring(_response())
    etree.SubElement(encrypted, f"{{{saml.NS['saml']}}}EncryptedAssertion")
    assert _reason(etree.tostring(encrypted)) == "encrypted_assertion"


# --- الشروط ---


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"issuer": "https://evil.idp.test"}, "invalid_issuer"),
        ({"audience": "https://someone-else.test"}, "invalid_audience"),
        ({"destination": "https://evil.test/acs"}, "invalid_destination"),
        ({"destination": None}, "invalid_destination"),
        ({"recipient": "https://evil.test/acs"}, "invalid_recipient"),
        ({"in_response_to": None}, "unsolicited"),
        ({"in_response_to": "_unknown"}, "invalid_in_response_to"),
        ({"assertion_in_response_to": None}, "unsolicited"),
        ({"assertion_in_response_to": "_unknown"}, "invalid_in_response_to"),
        ({"status": "urn:oasis:names:tc:SAML:2.0:status:Requester"}, "idp_status"),
        ({"method": "urn:oasis:names:tc:SAML:2.0:cm:holder-of-key"}, "no_bearer"),
        ({"bearer_not_on_or_after": None}, "missing_expiry"),
        ({"bearer_not_on_or_after": "2020-01-01T00:00:00Z"}, "expired"),
        ({"not_on_or_after": "2020-01-01T00:00:00.1234567Z"}, "expired"),
        ({"not_before": "2999-01-01T00:00:00Z"}, "not_yet_valid"),
        ({"not_before": "yesterday"}, "bad_time"),
    ],
)
def test_conditions_are_enforced(overrides, reason):
    assert _reason(_response(**overrides)) == reason


def test_clock_skew_is_tolerated_both_ways():
    now = datetime.now(UTC)
    soon = (now + timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")  # بلا منطقة ← UTC
    assert _validate(_response(not_before=soon)).name_id == EMAIL
    late = now + timedelta(minutes=5, seconds=60)
    assert _validate(_response(), now=late).name_id == EMAIL
    assert _reason(_response(), now=now + timedelta(minutes=8)) == "expired"


def test_structural_requirements():
    for path, reason in (
        ("saml:Assertion/saml:Conditions", "missing_conditions"),
        ("saml:Assertion/saml:AuthnStatement", "missing_authn_statement"),
    ):
        root = etree.fromstring(_response(sign_assertion=False))
        node = find(root, path)
        node.getparent().remove(node)
        assertion = find(root, "saml:Assertion")
        root.replace(assertion, sign(assertion, IDP.key, IDP.cert))
        assert _reason(etree.tostring(root)) == reason
    assert _reason(_response(name_id="x" * 300)) == "bad_name_id"


# --- الترميز و XML المحصّن ---


def test_bad_encoding_size_and_root():
    with pytest.raises(saml.SamlError, match="bad_encoding"):
        saml.validate_response("not base64!", (IDP.cert,), _expected(), datetime.now(UTC))
    with pytest.raises(saml.SamlError, match="response_too_large"):
        saml.validate_response("A" * 400_000, (IDP.cert,), _expected(), datetime.now(UTC))
    assert _reason(b"<not-closed") == "bad_xml"
    assert _reason(f'<saml:Assertion xmlns:saml="{saml.NS["saml"]}"/>'.encode()) == "bad_response"


@pytest.mark.parametrize(
    "payload",
    [
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol">&x;</samlp:Response>',
        b'<!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        b'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol">&b;</samlp:Response>',
        b'<!DOCTYPE r SYSTEM "http://attacker.test/x.dtd">'
        b'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol"/>',
    ],
)
def test_dtds_and_entities_are_rejected(payload):
    assert _reason(payload) == "dtd_forbidden"


def test_whitespace_in_the_encoded_value_is_ignored():
    encoded = base64.encodebytes(_response()).decode()  # أسطر بطول 76 كما ترسلها بعض المزودات
    assertion = saml.validate_response(encoded, (IDP.cert,), _expected(), datetime.now(UTC))
    assert assertion.name_id == EMAIL


def test_assertion_issuer_is_checked_even_without_a_response_issuer():
    root = etree.fromstring(_response(issuer="https://evil.idp.test"))
    root.remove(find(root, "saml:Issuer"))  # Issuer الـ Response اختياري
    assert _reason(etree.tostring(root)) == "invalid_issuer"
    assert _validate(_response(not_on_or_after=None)).name_id == EMAIL  # NotOnOrAfter اختياري

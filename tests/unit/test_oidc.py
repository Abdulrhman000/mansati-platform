"""T-019a: بروتوكول OIDC بلا شبكة (مزود محلي ونقل محقون)."""

from __future__ import annotations

import http.client
import io
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest

from app.identity import oidc
from tests.fake_idp import FakeIdP

NOW = datetime(2030, 1, 1, tzinfo=UTC)
TTL = timedelta(minutes=5)


@pytest.fixture(autouse=True)
def _fresh_cache():
    oidc.clear_cache()
    yield
    oidc.clear_cache()


def test_pkce_s256_matches_rfc7636_appendix_b():
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert oidc.pkce_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_discovery_is_cached_until_its_ttl():
    idp = FakeIdP()
    oidc.discover(idp, idp.issuer, NOW, TTL)
    oidc.discover(idp, idp.issuer, NOW + TTL - timedelta(seconds=1), TTL)
    assert len(idp.calls) == 1
    oidc.discover(idp, idp.issuer, NOW + TTL, TTL)
    assert len(idp.calls) == 2


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"issuer": "https://other.test"}, "issuer_mismatch"),
        ({"token_endpoint": "http://plain.test/token"}, "bad_metadata"),
        ({"jwks_uri": None}, "bad_metadata"),
    ],
)
def test_discovery_rejects_bad_metadata(overrides, reason):
    idp = FakeIdP()
    idp.metadata_overrides = overrides
    with pytest.raises(oidc.OidcError, match=reason):
        oidc.discover(idp, idp.issuer, NOW, TTL)


class _Jwks(FakeIdP):
    def __init__(self, document):
        super().__init__()
        self.document = document

    def get_json(self, url):
        return self.document if url.endswith("/jwks") else super().get_json(url)


@pytest.mark.parametrize(
    "document",
    [{}, {"keys": "x"}, {"keys": [{"kty": "RSA", "n": "!", "e": "AQAB"}]}],
)
def test_malformed_jwks_is_rejected(document):
    idp = _Jwks(document)
    meta = oidc.discover(idp, idp.issuer, NOW, TTL)
    expected = oidc.Expected(idp.issuer, "c", "0" * 64, 60)
    with pytest.raises(oidc.OidcError, match="bad_jwks"):
        oidc.validate_id_token(idp, meta, idp.sign({"sub": "x"}), expected, NOW, TTL)


def test_missing_id_token_is_rejected():
    idp = FakeIdP()
    meta = oidc.discover(idp, idp.issuer, NOW, TTL)
    expected = oidc.Expected(idp.issuer, "c", "0" * 64, 60)
    with pytest.raises(oidc.OidcError, match="missing_id_token"):
        oidc.validate_id_token(idp, meta, None, expected, NOW, TTL)


@pytest.mark.parametrize(
    ("amr", "expected"),
    [
        (["pwd", "mfa"], True),
        (["otp"], True),
        (["hwk"], True),
        (["face"], True),
        (["pwd"], False),
        (["pwd", "sms"], False),
        ("mfa", False),
        (None, False),
    ],
)
def test_second_factor_from_amr(amr, expected):
    assert oidc.has_second_factor({"amr": amr}) is expected


# --- النقل الإنتاجي: HTTPS فقط، بلا تحويل، وبحد للحجم ---


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _transport(monkeypatch, body: bytes | Exception) -> oidc.UrllibTransport:
    transport = oidc.UrllibTransport(timeout=1)

    def fake_open(request, timeout):
        assert timeout == 1 and request.get_header("Accept") == "application/json"
        if isinstance(body, Exception):
            raise body
        return _Response(body)

    monkeypatch.setattr(transport._opener, "open", fake_open)
    return transport


def _request(url="https://idp.test/x"):
    return urllib.request.Request(url)  # noqa: S310 - لا يُفتح


def test_transport_returns_json_objects(monkeypatch):
    assert _transport(monkeypatch, b'{"a": 1}').send(_request()) == {"a": 1}


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b"[1]", "idp_bad_response"),
        (b"not json", "idp_bad_response"),
        (b" " * (oidc.MAX_RESPONSE_BYTES + 1), "idp_response_too_large"),
        (OSError("down"), "idp_unavailable"),
        (b"[" * 100_000, "idp_bad_response"),
        (http.client.BadStatusLine("x"), "idp_bad_response"),
        (http.client.LineTooLong("header line"), "idp_bad_response"),
        (http.client.IncompleteRead(b"{"), "idp_bad_response"),
        (http.client.InvalidURL("port"), "idp_bad_response"),
        (ValueError("Invalid IPv6 URL"), "idp_bad_response"),
    ],
)
def test_transport_failures_are_closed(monkeypatch, body, reason):
    with pytest.raises(oidc.OidcError, match=reason):
        _transport(monkeypatch, body).send(_request())


def test_transport_refuses_plain_http_and_redirects(monkeypatch):
    with pytest.raises(oidc.OidcError, match="insecure_url"):
        _transport(monkeypatch, b"{}").send(_request("http://idp.test/x"))
    handler = oidc._NoRedirect()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://evil.test") is None

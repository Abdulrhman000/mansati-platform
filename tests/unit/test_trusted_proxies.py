"""Q-18: X-Forwarded-For يُصدَّق فقط من الوكلاء الموثوقين في config/trusted_proxies.toml."""

import ipaddress

import pytest

from app.identity.sessions import csrf_for, token_hash
from app.identity.web import resolve_client_ip, trusted_proxies

PROXIES = (ipaddress.ip_network("172.30.0.0/24"),)


def test_config_lists_the_compose_backend_network():
    assert trusted_proxies() == PROXIES


@pytest.mark.parametrize(
    ("peer", "header", "expected"),
    [
        ("203.0.113.9", "198.51.100.1", "203.0.113.9"),  # ليس وكيلاً: الترويسة مزورة
        ("172.30.0.5", None, "172.30.0.5"),
        ("172.30.0.5", "198.51.100.1", "198.51.100.1"),
        ("172.30.0.5", "6.6.6.6, 198.51.100.1", "198.51.100.1"),  # ما أضافه العميل يُتجاهل
        ("172.30.0.5", "198.51.100.1, 172.30.0.7", "198.51.100.1"),
        ("172.30.0.5", "172.30.0.8", "172.30.0.8"),
        ("172.30.0.5", "not-an-ip", "172.30.0.5"),
        ("172.30.0.5", "2001:db8::1", "2001:db8::1"),
        ("testclient", "198.51.100.1", "testclient"),
        (None, "198.51.100.1", None),
    ],
)
def test_resolve_client_ip(peer, header, expected):
    assert resolve_client_ip(peer, header, PROXIES) == expected


def test_csrf_is_derived_from_but_does_not_reveal_the_session_token():
    token = "opaque-session-token"  # noqa: S105 - رمز اختبار
    assert csrf_for(token) == csrf_for(token) != csrf_for("other")
    assert csrf_for(token) != token_hash(token) and token not in csrf_for(token)

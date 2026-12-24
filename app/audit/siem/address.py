"""حارس عنوان الوجهة من SSRF (C10، T-210؛ DS-11.R013، CR-003 §1).

- **عند الحفظ** يُفحص شكل المضيف، والعنوان الرقمي نفسه. لا استعلام DNS قبل الاعتماد.
- **عند كل اتصال** يُحل الاسم مرة، وتُفحص **كل** عناوينه، ثم يُتصل بالعنوان المفحوص نفسه لا بالاسم،
  فلا يبدّله استعلام ثان (DNS rebinding).

المرفوض دائماً: loopback، و link-local ومنه عناوين بيانات الخوادم السحابية، وغير المحدد، والبث،
والمحجوز، وقاعدة المنصة ومحرك سياساتها بمنفذيهما. والعنوان الخاص مقبول: SIEM الجهة داخلي غالباً. وفي
``air_gapped`` لا يُقبل إلا عنوان داخلي (RFC 1918 و RFC 4193).
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
from collections.abc import Callable, Collection, Mapping
from urllib.parse import urlsplit

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], list[str]]
Endpoint = tuple[str, int]

_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
_NUMERIC = re.compile(r"0x[0-9a-f]*|[0-9]+")
INTERNAL = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                                            "fc00::/7")))  # fmt: skip
METADATA = frozenset(map(ipaddress.ip_address, (
    "169.254.169.254", "100.100.100.200", "168.63.129.16", "192.0.0.192", "fd00:ec2::254",
)))  # fmt: skip
"""خدمات بيانات الخوادم السحابية المعروفة؛ بعضها خارج link-local."""


class AddressRefused(Exception):  # noqa: N818 - قرار لا خطأ
    """``code``: ``bad_host`` أو ``dns_failed`` أو ``address_refused`` أو ``not_internal``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _literal(host: str) -> Address | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def _carried(address: Address) -> list[Address]:
    """العنوان، وعنوان IPv4 الذي يحمله عنوان IPv6 إن وُجد."""
    found: list[Address] = [address]
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return [address.ipv4_mapped]
        if address.sixtofour is not None:
            found.append(address.sixtofour)
        if address.teredo is not None:
            found.extend(address.teredo)
    return found


def check_address(text: str, *, internal_only: bool) -> None:
    """يرفع ``AddressRefused`` إن كان العنوان ممنوعاً."""
    try:
        address = ipaddress.ip_address(text.partition("%")[0])
    except ValueError:
        raise AddressRefused("address_refused") from None
    carried = _carried(address)
    for item in carried:
        if (item.is_loopback or item.is_link_local or item.is_unspecified or item.is_multicast
                or item.is_reserved or item in METADATA
                or (item.version == 4 and int(item) >> 24 == 0)):  # fmt: skip
            raise AddressRefused("address_refused")
    if internal_only and not all(any(item in net for net in INTERNAL) for item in carried):
        raise AddressRefused("not_internal")


def check_host(host: str) -> str:
    """المضيف موحّداً: عنوان رقمي، أو اسم كامل بنقطة. ولا يُحل الاسم هنا."""
    name = host.strip().lower().rstrip(".")
    literal = _literal(name)
    if literal is not None:
        check_address(name, internal_only=False)
        return str(literal)
    labels = name.split(".")
    if (len(name) > 253 or len(labels) < 2 or not all(map(_LABEL.fullmatch, labels))
            or _NUMERIC.fullmatch(labels[-1]) or labels[-1] == "localhost"):  # fmt: skip
        raise AddressRefused("bad_host")
    return name


def resolve(host: str, port: int) -> list[str]:
    """عناوين المضيف بترتيب النظام، بلا تكرار."""
    try:
        rows = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    return list(dict.fromkeys(str(row[4][0]) for row in rows))


def checked_addresses(
    host: str, port: int, *, resolver: Resolver, internal_only: bool,
    denied: Collection[Endpoint] = (),
) -> list[str]:  # fmt: skip
    """عناوين يجوز الاتصال بها الآن. عنوان واحد ممنوع يرفض الاسم كله."""
    found = [host] if _literal(host) is not None else resolver(host, port)
    if not found:
        raise AddressRefused("dns_failed")
    for address in found:
        check_address(address, internal_only=internal_only)
        if (address, port) in denied:
            raise AddressRefused("address_refused")
    return found


def platform_endpoints(
    resolver: Resolver = resolve, env: Mapping[str, str] | None = None
) -> frozenset[Endpoint]:
    """قاعدة المنصة ومحرك سياساتها كما يراهما العامل: ليسا وجهة تصدير."""
    env = os.environ if env is None else env
    pairs: list[tuple[str, int]] = []
    if env.get("MANSATI_DB_HOST") and env.get("MANSATI_DB_PORT", "").isdigit():
        pairs.append((env["MANSATI_DB_HOST"], int(env["MANSATI_DB_PORT"])))
    opa = urlsplit(env.get("MANSATI_OPA_URL", ""))
    if opa.hostname:
        pairs.append((opa.hostname, opa.port or 80))
    return frozenset((ip, port) for host, port in pairs for ip in resolver(host, port))

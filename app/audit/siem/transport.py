"""إرسال دفعة على TLS (RFC 5425) بالمكتبة القياسية (C10، T-210؛ CR-003).

TLS 1.2 فأعلى، وثقة بمراسي الجهة وحدها لا بمخزن النظام، والشهادة والاسم يُتحقق منهما دائماً: لا إعداد
يوقف ذلك.

**ما يعنيه «سُلّم»:** لا تأكيد في syslog على مستوى التطبيق. بعد آخر رسالة نرسل ``close_notify``
وننتظر رد المستقبل بمثله: يصل بعد أن قرأت طبقة TLS عنده كل ما سبقه. هذا أقوى مما تعطيه الكتابة إلى
المقبس، ولا يثبت أن المستقبل حفظ الرسائل على قرصه. ويبقى احتمال ضيق: مستقبل يغلق إغلاقاً صحيحاً
وآخر الدفعة في الطريق إليه. ``confirm_close = false`` لمستقبل لا يرد: يكتفي بالكتابة وبألا يقطع
المستقبل الاتصال (RST). القطع فشل في الحالين: هو ما يصل أحياناً بدل تنبيه الرفض حين يرفض المستقبل
شهادتنا في TLS 1.3، بعد أن كتبنا الدفعة ولم يقرأها.
"""

from __future__ import annotations

import os
import secrets
import socket
import ssl
import tempfile
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field

from cryptography.hazmat.primitives import serialization

from app.audit.siem.address import (
    AddressRefused,
    Endpoint,
    Resolver,
    checked_addresses,
    resolve,
)
from app.audit.siem.message import frame

EXPIRED, NAME_MISMATCH, IP_MISMATCH = 10, 62, 64
"""رموز ``X509_V_ERR_*`` في OpenSSL."""


class DeliveryFailed(Exception):  # noqa: N818 - حالة متوقعة
    """لم تُسلَّم الدفعة. ``code`` ثابت، وشرحه العربي في ``status.py``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Target:
    host: str
    port: int
    trust_anchors: str
    client_certificate: str | None
    client_key: str | None = field(repr=False)
    confirm_close: bool


def dial(address: str, port: int, timeout: float) -> socket.socket:
    return socket.create_connection((address, port), timeout)


@dataclass(frozen=True)
class Network:
    """ما يلمس الشبكة. الاختبار يستبدله ليصل إلى مستقبل محلي من عنوان مقبول."""

    resolver: Resolver = resolve
    dial: Callable[[str, int, float], socket.socket] = dial
    denied: Callable[[], Collection[Endpoint]] = frozenset


def tls_context(target: Target) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # يتحقق من الشهادة والاسم افتراضاً
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cadata=target.trust_anchors)
    if target.client_certificate is not None and target.client_key is not None:
        _load_client(context, target.client_certificate, target.client_key)
    return context


def _load_client(context: ssl.SSLContext, certificate: str, key: str) -> None:
    """``ssl`` لا يقرأ المفتاح إلا من ملف: يُكتب مشفراً بكلمة تُنسى، ثم يُحذف."""
    phrase = secrets.token_hex(32)
    loaded = serialization.load_pem_private_key(key.encode(), password=None)
    sealed = loaded.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(phrase.encode()),
    )  # fmt: skip
    handle, path = tempfile.mkstemp(prefix="mansati-siem-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(certificate.encode() + b"\n" + sealed)
        context.load_cert_chain(path, password=phrase)
    finally:
        os.unlink(path)


def _connect(addresses: Sequence[str], port: int, network: Network, connect_timeout: float,
             left: Callable[[], float]) -> socket.socket:  # fmt: skip
    code = "unreachable"
    for address in addresses:
        try:
            return network.dial(address, port, min(connect_timeout, left()))
        except TimeoutError:
            code = "connect_timeout"
        except OSError:
            code = "unreachable"
    raise DeliveryFailed(code)


def _still_open(tls: ssl.SSLSocket) -> None:
    """مستقبل أغلق قبلنا لم يقرأ بقية الدفعة، ولو كان إغلاقه صحيحاً."""
    tls.settimeout(0)
    try:
        while tls.recv(4096):
            pass
    except ssl.SSLWantReadError:
        return
    raise DeliveryFailed("send_failed")


def _close(tls: ssl.SSLSocket, left: Callable[[], float]) -> None:
    """``close_notify`` منا ثم منه، ثم إغلاق TCP من الطرفين: RST هنا يعني بايتات لم تُقرأ."""
    raw = tls.unwrap()
    raw.shutdown(socket.SHUT_WR)
    raw.settimeout(left())
    while raw.recv(4096):
        pass


def _tls_code(exc: ssl.SSLError) -> str:
    if isinstance(exc, ssl.SSLCertVerificationError):
        return {EXPIRED: "certificate_expired", NAME_MISMATCH: "name_mismatch",
                IP_MISMATCH: "name_mismatch"}.get(exc.verify_code, "untrusted")  # fmt: skip
    reason = exc.reason or ""
    if "ALERT" in reason and ("CERTIFICATE" in reason or "UNKNOWN_CA" in reason):
        return "client_certificate_refused"
    return "tls_failed"


def send(
    target: Target, bodies: Sequence[bytes], *, network: Network, internal_only: bool,
    connect_timeout: float, total_timeout: float,
) -> None:  # fmt: skip
    """يرسل الرسائل بترتيبها على اتصال واحد. يعود إن سُلّمت الدفعة، وإلا ``DeliveryFailed``."""
    stop = time.monotonic() + total_timeout

    def left() -> float:
        remaining = stop - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        return remaining

    try:
        addresses = checked_addresses(target.host, target.port, resolver=network.resolver,
                                      internal_only=internal_only,
                                      denied=network.denied())  # fmt: skip
    except AddressRefused as exc:
        raise DeliveryFailed(exc.code) from None
    context = tls_context(target)
    stage = "tls_failed"
    try:
        raw = _connect(addresses, target.port, network, connect_timeout, left)
        with raw:
            raw.settimeout(left())
            with context.wrap_socket(raw, server_hostname=target.host) as tls:
                stage = "send_failed"
                for body in bodies:
                    tls.settimeout(left())
                    tls.sendall(frame(body))
                _still_open(tls)
                stage = "close_unconfirmed"
                tls.settimeout(left())
                try:
                    _close(tls, left)
                except ConnectionError:  # RST: بايتات لم تُقرأ
                    stage = "send_failed"
                    raise
                except OSError as exc:
                    refused = isinstance(exc, ssl.SSLError) and _tls_code(exc) != "tls_failed"
                    if target.confirm_close or refused:
                        raise
    except ssl.SSLError as exc:
        code = _tls_code(exc)
        raise DeliveryFailed(stage if code == "tls_failed" else code) from None
    except TimeoutError:
        late = stage == "close_unconfirmed"
        raise DeliveryFailed(stage if late else "send_timeout") from None
    except (OSError, ValueError):
        raise DeliveryFailed(stage) from None

"""مستقبل Syslog-TLS محلي بالمكتبة القياسية (T-210)، وشهادات اختبار تُولَّد لكل جلسة.

العنوان المحلي ممنوع على المنصة، فالاختبار يستبدل طبقة الشبكة وحدها (``Receiver.network``): الاسم
يُحل إلى عنوان خاص مقبول، والاتصال به يصل إلى هذا المنفذ. فحص العنوان وTLS يعملان كما هما.
"""

from __future__ import annotations

import ipaddress
import socket
import ssl
import struct
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from app.audit.siem.transport import Network, Target

HOST = "siem.example.test"
ADDRESS = "10.20.30.40"
PEM = serialization.Encoding.PEM


_CA_USAGE = x509.KeyUsage(
    digital_signature=False, content_commitment=False, key_encipherment=False,
    data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
    encipher_only=False, decipher_only=False,
)  # fmt: skip


class Authority:
    def __init__(self, name: str = "test authority") -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        now = datetime.now(UTC)
        self.certificate = (
            x509.CertificateBuilder().subject_name(self.name).issuer_name(self.name)
            .public_key(self.key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=30)).not_valid_after(now + timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(self.key.public_key()),
                           critical=False)
            .add_extension(_CA_USAGE, critical=True)
            .sign(self.key, hashes.SHA256())
        )  # fmt: skip
        self.pem = self.certificate.public_bytes(PEM).decode()

    def issue(self, name: str, *, days: int = 20, client: bool = False) -> tuple[str, str]:
        """شهادة ومفتاحها (PEM)."""
        key = ec.generate_private_key(ec.SECP256R1())
        now = datetime.now(UTC)
        usage = ExtendedKeyUsageOID.CLIENT_AUTH if client else ExtendedKeyUsageOID.SERVER_AUTH
        try:
            alt: x509.GeneralName = x509.IPAddress(ipaddress.ip_address(name))
        except ValueError:
            alt = x509.DNSName(name)
        certificate = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
            .issuer_name(self.name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=25)).not_valid_after(now + timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName([alt]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                self.key.public_key()), critical=False)
            .sign(self.key, hashes.SHA256())
        )  # fmt: skip
        private = key.private_bytes(PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()).decode()  # fmt: skip
        return certificate.public_bytes(PEM).decode(), private


class Receiver:
    """يحفظ كل رسالة اكتملت، ووقت وصولها. ``behaviour`` لما يفعله بعد ``after`` رسائل:

    ``reset`` يقطع، و ``close`` يغلق إغلاقاً صحيحاً قبل قراءة الباقي، و ``mute`` لا يرد على الإغلاق.
    """

    def __init__(self, folder: Path, authority: Authority, *, name: str = HOST, days: int = 20,
                 client_ca: str | None = None,
                 maximum: ssl.TLSVersion | None = None) -> None:  # fmt: skip
        certificate, key = authority.issue(name, days=days)
        path = folder / f"receiver-{x509.random_serial_number():x}.pem"
        path.write_text(certificate + key, encoding="ascii")
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(path)
        if maximum is not None:
            self.context.minimum_version = ssl.TLSVersion.MINIMUM_SUPPORTED
            self.context.maximum_version = maximum
            self.context.set_ciphers("ALL:@SECLEVEL=0")
        if client_ca is not None:
            self.context.verify_mode = ssl.CERT_REQUIRED
            self.context.load_verify_locations(cadata=client_ca)
        self.messages: list[bytes] = []
        self.arrived: list[float] = []
        self.connections = 0
        self.behaviour: str | None = None
        self.after = 0
        self.up = True
        self._socket = socket.create_server(("127.0.0.1", 0))
        self.port = self._socket.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while True:
            try:
                raw, _ = self._socket.accept()
            except OSError:
                return
            self.connections += 1
            raw.settimeout(5)
            try:
                with self.context.wrap_socket(raw, server_side=True) as tls:
                    self._read(tls)
            except OSError:
                raw.close()

    def _read(self, tls: ssl.SSLSocket) -> None:
        buffer, seen = b"", 0
        while True:
            chunk = tls.recv(4096)
            if not chunk:
                break
            buffer += chunk
            while b" " in buffer:
                size, _, rest = buffer.partition(b" ")
                if len(rest) < int(size):
                    break
                self.messages.append(rest[: int(size)])
                self.arrived.append(time.monotonic())
                buffer = rest[int(size) :]
                seen += 1
                if self.behaviour in ("reset", "close") and seen >= self.after:
                    if self.behaviour == "reset":
                        linger = struct.pack("hh" if _windows() else "ii",
                                             1, 0)  # fmt: skip
                        tls.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
                        tls.close()
                        return
                    tls.unwrap().close()
                    return
        if self.behaviour == "mute":
            tls.close()
            return
        tls.unwrap().close()

    @property
    def lines(self) -> list[str]:
        return [m.decode("utf-8") for m in self.messages]

    def network(self, address: str = ADDRESS) -> Network:
        def dial(target: str, port: int, timeout: float) -> socket.socket:
            assert target == address  # يُتصل بالعنوان المفحوص لا بالاسم
            if not self.up:
                raise ConnectionRefusedError
            return socket.create_connection(("127.0.0.1", self.port), timeout)

        return Network(resolver=lambda host, port: [address], dial=dial)

    def target(self, anchors: str, **changes: object) -> Target:
        values = {"host": HOST, "port": 6514, "trust_anchors": anchors, "client_certificate": None,
                  "client_key": None, "confirm_close": True} | changes  # fmt: skip
        return Target(**values)  # type: ignore[arg-type]

    def close(self) -> None:
        self._socket.close()
        self._thread.join(timeout=5)


def _windows() -> bool:
    import sys

    return sys.platform == "win32"

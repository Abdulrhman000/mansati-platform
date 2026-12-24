"""وجهة SIEM للجهة: مسودة، ثم اعتماد من غير محررها، ثم إيقاف واستئناف (C10، T-210؛ CR-003 §1).

الوجهة تستقبل سجل التدقيق كاملاً بحقوله الشخصية، فلا يكفي مدير واحد لتوجيهه إلى مكان جديد. الإيقاف
يقلّص ما يخرج فلا يلزمه معتمد، والاستئناف إلى الوجهة المعتمدة نفسها كذلك [افتراض].

**من أين يبدأ التصدير:** أول اعتماد يبدأ من حدث الاعتماد نفسه، و ``replay`` يبدأ من أول السلسلة.
وتغيير الوجهة يكمل من موضعه، والإيقاف لا يُسقط حدثاً: الاستئناف يرسل ما تراكم.

مفتاح شهادة العميل مشفر بمفتاح بيانات المستأجر، ولا يعود في رد ولا سجل ولا حدث تدقيق.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from app.audit.api import Actor, append
from app.audit.chain import canonical_json
from app.audit.query import head
from app.audit.siem.address import AddressRefused, check_host
from app.audit.siem.transport import Target
from app.shared.contracts import load_schema
from app.shared.keyring import decrypt_field, encrypt_field
from app.shared.tenancy import Connection

DELIVERED, FAILED = "audit.siem_delivered", "audit.siem_failed"
OWN_ACTIONS = (DELIVERED, FAILED)
"""حدثا التصدير نفسه: يُرسلان مع غيرهما ولا يطلقان إرسالاً."""
SAVED, APPROVED = "audit.siem_destination_saved", "audit.siem_destination_approved"
SWITCHED = "audit.siem_switched"
ACTIONS = (*OWN_ACTIONS, SAVED, APPROVED, SWITCHED)
RESOURCE = "siem_destination"
KEY_COLUMN = "audit.siem_destinations.client_key"
MAX_ANCHORS = 10
_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('siem-config:' || %s::text, 0))"
_COLUMNS = ("id, version, status, host, port, trust_anchors, client_certificate, client_key_enc,"
            " confirm_close, replay, content_sha256, editors, approved_at")  # fmt: skip
_DESTINATIONS = f"SELECT {_COLUMNS} FROM audit.siem_destinations"  # noqa: S608 - أعمدة ثابتة


class SiemConflict(Exception):  # noqa: N818 - حالة لا خطأ برمجة
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class SiemInvalid(Exception):  # noqa: N818 - رفض مدخل
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field, self.message = field, message


@dataclass(frozen=True)
class Destination:
    id: UUID
    version: int
    status: str
    host: str
    port: int
    trust_anchors: str
    client_certificate: str | None
    client_key_enc: bytes | None
    confirm_close: bool
    replay: bool
    content_sha256: str
    editors: tuple[UUID, ...]
    approved_at: datetime | None

    def view(self) -> dict[str, Any]:
        """ما يُعرض: بصمات الشهادات ومددها، ولا مفتاح ولا نصه المشفر."""
        certificate = self.client_certificate
        return {
            "version": self.version, "status": self.status, "host": self.host, "port": self.port,
            "trust_anchors": [_shown(c) for c in _certificates(self.trust_anchors)],
            "client_certificate": None if certificate is None else _shown(
                _certificates(certificate)[0]),
            "confirm_close": self.confirm_close, "replay": self.replay,
            "content_sha256": self.content_sha256,
            "approved_at": None if self.approved_at is None else self.approved_at.isoformat(),
        }  # fmt: skip

    def target(self, conn: Connection, tenant_id: UUID) -> Target:
        """الوجهة بمفتاحها مفكوكاً، للإرسال وحده."""
        key = None
        if self.client_key_enc is not None:
            key = decrypt_field(conn, tenant_id, KEY_COLUMN, self.id, self.client_key_enc)
        return Target(self.host, self.port, self.trust_anchors, self.client_certificate, key,
                      self.confirm_close)  # fmt: skip


def wired() -> bool:
    """هل يضم عقد ``audit-event`` أحداث التصدير؟ لا وجهة ولا إرسال قبلها."""
    known = load_schema("audit-event")["properties"]["action"]["enum"]
    return set(ACTIONS) <= set(known)


def _require_wired() -> None:
    if not wired():
        raise SiemConflict("contract_pending", "تصدير SIEM ينتظر ضم أحداث تدقيقه إلى العقد")


def _certificates(pem: str) -> list[x509.Certificate]:
    return x509.load_pem_x509_certificates(pem.encode())


def _shown(certificate: x509.Certificate) -> dict[str, str]:
    return {"sha256": certificate.fingerprint(hashes.SHA256()).hex(),
            "subject": certificate.subject.rfc4514_string()[:300],
            "expires_at": certificate.not_valid_after_utc.isoformat()}  # fmt: skip


def _pem(field: str, text: str, limit: int) -> tuple[str, list[x509.Certificate]]:
    """الشهادات وحدها بصيغة موحدة: أي نص آخر في الملف، ولو مفتاحاً أُلصق خطأً، لا يُحفظ."""
    try:
        found = _certificates(text)
    except ValueError:
        raise SiemInvalid(field, "ليست شهادة PEM صالحة") from None
    if len(found) > limit:
        raise SiemInvalid(field, f"أكثر من {limit} شهادات")
    return "".join(c.public_bytes(serialization.Encoding.PEM).decode() for c in found), found


def _client(values: Mapping[str, Any]) -> tuple[str | None, str | None]:
    certificate, key = values.get("client_certificate"), values.get("client_key")
    if certificate is None and key is None:
        return None, None
    if certificate is None or key is None:
        raise SiemInvalid("client_key", "شهادة العميل ومفتاحها يُرسلان معاً")
    pem, chain = _pem("client_certificate", certificate, MAX_ANCHORS)
    spki = (serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    try:
        loaded = serialization.load_pem_private_key(key.encode(), password=None)
        same = loaded.public_key().public_bytes(*spki) == chain[0].public_key().public_bytes(*spki)
    except (ValueError, TypeError):  # ومنه مفتاح بكلمة مرور: لا نطلبها ولا نحفظها
        raise SiemInvalid("client_key", "ليس مفتاح PEM خاصاً بلا كلمة مرور") from None
    if not same:
        raise SiemInvalid("client_key", "المفتاح ليس لهذه الشهادة")
    plain = loaded.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption()).decode()  # fmt: skip
    return pem, plain


def _row(row: tuple[Any, ...]) -> Destination:
    (row_id, version, status, host, port, anchors, certificate, key, confirm, replay, digest,
     editors, approved_at) = row  # fmt: skip
    return Destination(row_id, version, status, host, port, anchors, certificate,
                       None if key is None else bytes(key), confirm, replay, digest,
                       tuple(editors), approved_at)  # fmt: skip


def destinations(conn: Connection) -> list[Destination]:
    return [_row(r) for r in conn.execute(_DESTINATIONS + " ORDER BY version").fetchall()]


def destination(conn: Connection, version: int) -> Destination:
    row = conn.execute(_DESTINATIONS + " WHERE version = %s", (version,)).fetchone()
    assert row is not None  # noqa: S101 - مفتاح أجنبي من audit.siem_state
    return _row(row)


def draft(conn: Connection) -> Destination | None:
    """المسودة المفتوحة (داخل نطاق المستأجر)."""
    row = conn.execute(_DESTINATIONS + " WHERE status = 'draft'").fetchone()
    return None if row is None else _row(row)


def _audit(conn: Connection, tenant_id: UUID, actor: Actor, action: str, version: int,
           now: datetime, **details: object) -> None:  # fmt: skip
    """رقم النسخة وأسماء الحقول وحدها: لا مضيف ولا شهادة."""
    append(conn, tenant_id=tenant_id, actor=actor, action=action, resource_type=RESOURCE,
           resource_id=str(version), details={"version": version, **details}, now=now)  # fmt: skip


def save(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor,
         values: Mapping[str, Any], now: datetime) -> Destination:  # fmt: skip
    """يكتب المسودة كاملة. ``base_version`` رقم آخر نسخة قُرئت، أو ``None`` لأول وجهة."""
    _require_wired()
    try:
        host = check_host(values["host"])
    except AddressRefused as exc:
        raise SiemInvalid("host", {
            "bad_host": "اكتب اسم المضيف كاملاً بنطاقه، أو عنوانه الرقمي",
        }.get(exc.code, "هذا العنوان لا يُقبل وجهة")) from None  # fmt: skip
    anchors, _ = _pem("trust_anchors", values["trust_anchors"], MAX_ANCHORS)
    certificate, key = _client(values)
    conn.execute(_LOCK, (tenant_id,))
    known = destinations(conn)
    latest = known[-1] if known else None
    if values.get("base_version") != (None if latest is None else latest.version):
        raise SiemConflict("destination_changed", "تغيّرت الوجهة بعد قراءتك؛ اقرأها من جديد")
    fields = {
        "host": host, "port": values["port"], "trust_anchors": anchors,
        "client_certificate": certificate, "confirm_close": values["confirm_close"],
        "replay": values["replay"],
    }  # fmt: skip
    digest = hashlib.sha256(canonical_json(fields)).hexdigest()
    editing = latest is not None and latest.status == "draft"
    row_id = latest.id if latest is not None and editing else uuid4()
    sealed = None if key is None else encrypt_field(conn, tenant_id, KEY_COLUMN, row_id, key)
    columns = {**fields, "client_key_enc": sealed, "content_sha256": digest, "updated_at": now}
    if latest is not None and editing:
        version = latest.version
        editors = list(dict.fromkeys((*latest.editors, user_id)))
        assignments = ", ".join(f"{name} = %s" for name in columns)
        conn.execute(
            f"UPDATE audit.siem_destinations SET {assignments}, editors = %s"  # noqa: S608
            " WHERE version = %s", (*columns.values(), editors, version),
        )  # fmt: skip
    else:
        version = 1 if latest is None else latest.version + 1
        names = ("tenant_id", "id", "version", "editors", *columns)
        conn.execute(
            f"INSERT INTO audit.siem_destinations ({', '.join(names)})"  # noqa: S608
            f" VALUES ({', '.join(['%s'] * len(names))})",
            (tenant_id, row_id, version, [user_id], *columns.values()),
        )
    _audit(conn, tenant_id, actor, SAVED, version, now, content_sha256=digest,
           client_certificate=certificate is not None, replay=fields["replay"])  # fmt: skip
    return destination(conn, version)


def approve(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, version: int,
            content_sha256: str, now: datetime) -> None:  # fmt: skip
    """يعتمد المسودة التي قُرئت، فتصير الوجهة السارية ويبدأ التصدير إليها."""
    _require_wired()
    conn.execute(_LOCK, (tenant_id,))
    found = draft(conn)
    if found is None or (found.version, found.content_sha256) != (version, content_sha256):
        raise SiemConflict("destination_changed", "هذه ليست المسودة الحالية؛ اقرأها ثم اعتمدها")
    conn.execute(
        "UPDATE audit.siem_destinations SET status = 'approved', approved_by = %s, approved_at = %s"
        " WHERE version = %s", (user_id, now, version),
    )  # fmt: skip
    top = head(conn, tenant_id)
    start = 0 if found.replay or top is None else top[0]
    conn.execute(
        "INSERT INTO audit.siem_state AS s (tenant_id, version, enabled, position)"
        " VALUES (%s, %s, true, %s) ON CONFLICT (tenant_id) DO UPDATE SET"
        " version = excluded.version, enabled = true, epoch = s.epoch + 1,"
        " position = CASE WHEN %s THEN 0 ELSE s.position END, failures = 0, circuit_open = false,"
        " next_attempt_at = NULL, failing_since = NULL, failure_reported_at = NULL",
        (tenant_id, version, start, found.replay),
    )  # fmt: skip
    _audit(conn, tenant_id, actor, APPROVED, version, now, content_sha256=content_sha256,
           replay=found.replay)  # fmt: skip


def switch(conn: Connection, tenant_id: UUID, actor: Actor, enabled: bool, now: datetime) -> None:
    """إيقاف أو استئناف. دفعة بدأ إرسالها تكتمل؛ ولا دفعة بعدها.

    رقم المحاولة يتقدم: مهمة استُهلكت أثناء الإيقاف لا تحجز مفتاح ما بعد الاستئناف."""
    _require_wired()
    conn.execute(_LOCK, (tenant_id,))
    row = conn.execute(
        "UPDATE audit.siem_state SET enabled = %s, next_attempt_at = NULL,"
        " attempt_no = attempt_no + 1"
        " WHERE enabled <> %s RETURNING version", (enabled, enabled),
    ).fetchone()  # fmt: skip
    if row is None:
        raise SiemConflict("nothing_to_switch", "لا وجهة معتمدة، أو أن التصدير على هذه الحال")
    _audit(conn, tenant_id, actor, SWITCHED, row[0], now, enabled=enabled)

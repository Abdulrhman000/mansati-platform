"""مفاتيح البيانات والتشفير على مستوى الحقل (T-021، DS-11.R010، DS-11.R011).

**مفتاح بيانات لكل مستأجر** (``identity.tenant_data_keys``، migrations/0005): يُنشأ عند أول حاجة،
ولا يُخزن إلا مغلفاً بالمفتاح الرئيسي. اخترناه على مفتاح لكل سجل لأن:
- تدوير المفتاح الرئيسي يعيد تغليف مفتاح واحد لكل مستأجر، لا كل حقل؛
- حذف المستأجر (C12) يمكن أن يتلف مفتاحه وحده فيصير كل ما شُفِّر به غير مقروء؛
- عزل المستأجرين مشفر أيضاً، لا بـ RLS وحده.

**البيانات المرتبطة** لكل حقل: المستأجر والجدول والعمود ومعرّف الصف. فنسخ النص المشفر إلى صف آخر أو
مستأجر آخر أو عمود آخر يفشل التحقق (``CryptoError``) بدل أن يُفك.

التدوير (بدور المالك، يرى كل المستأجرين): ``python -m app.shared.keyring rotate`` يعيد تغليف كل
مفتاح بيانات ليس تحت النسخة الحالية للمفتاح الرئيسي. النسخ القديمة تبقى مقروءة حتى يُدوَّر ما تحتها.

**التدقيق (Q-30):** ``key.data_key_created`` و ``key.rotated`` (لكل مستأجر أُعيد تغليف مفتاحه) في
سلسلة المستأجر داخل ``tenant_scope`` له كما ``tenant.created``، وفي معاملة التغيير نفسها.

**حقول JSON (T-024، DS-10.R031):** حمولة المهمة والجدول كائن JSON بصيغة ثابتة (مفاتيح مرتبة، بلا
فراغات)، يُشفَّر كأي حقل بالبيانات المرتبطة نفسها.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sys
from collections.abc import Mapping
from typing import Any
from uuid import UUID

from app.audit.api import Actor, append
from app.shared.crypto import (
    KEY_BYTES,
    CryptoError,
    KeyProvider,
    WrappedKey,
    key_provider,
    seal,
    unseal,
)
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

FORMAT_V1 = b"\x01"
TOTP_COLUMN = "identity.users.mfa_secret"
JOB_PAYLOAD_COLUMN = "audit.jobs.payload"
SCHEDULE_PAYLOAD_COLUMN = "audit.job_schedules.payload"
_PLAINTEXT_PAYLOADS = {
    JOB_PAYLOAD_COLUMN: (
        "SELECT tenant_id, id, payload FROM audit.jobs WHERE payload_enc IS NULL",
        "UPDATE audit.jobs SET payload_enc = %s WHERE tenant_id = %s AND id = %s",
    ),
    SCHEDULE_PAYLOAD_COLUMN: (
        "SELECT tenant_id, id, payload FROM audit.job_schedules WHERE payload_enc IS NULL",
        "UPDATE audit.job_schedules SET payload_enc = %s WHERE tenant_id = %s AND id = %s",
    ),
}
KEYRING_ACTOR = Actor(type="system", id="shared.keyring")


def _dek_context(tenant_id: UUID) -> bytes:
    return f"mansati:dek:v1|{tenant_id}".encode()


def _field_aad(tenant_id: UUID, column: str, row_id: UUID) -> bytes:
    return f"mansati:field:v1|{tenant_id}|{column}|{row_id}".encode()


def data_key(conn: Connection, tenant_id: UUID, provider: KeyProvider) -> bytes:
    """مفتاح بيانات المستأجر مفكوكاً (يُنشأ ويُغلَّف عند أول حاجة)."""
    query = "SELECT master_key_id, wrapped_key FROM identity.tenant_data_keys WHERE tenant_id = %s"
    row = conn.execute(query, (tenant_id,)).fetchone()
    if row is None:
        wrapped = provider.wrap(secrets.token_bytes(KEY_BYTES), _dek_context(tenant_id))
        created = conn.execute(
            "INSERT INTO identity.tenant_data_keys (tenant_id, master_key_id, wrapped_key) "
            "VALUES (%s, %s, %s) ON CONFLICT (tenant_id) DO NOTHING",
            (tenant_id, wrapped.master_key_id, wrapped.ciphertext),
        ).rowcount
        if created:  # لا حدث إن سبقتنا معاملة متزامنة
            details = {"master_key_id": wrapped.master_key_id}
            _audit_key(conn, tenant_id, "key.data_key_created", details)
        row = conn.execute(query, (tenant_id,)).fetchone()
        assert row is not None  # noqa: S101 - أُدرج للتو أو أدرجته معاملة متزامنة
    return provider.unwrap(WrappedKey(row[0], bytes(row[1])), _dek_context(tenant_id))


def _audit_key(conn: Connection, tenant_id: UUID, action: str, details: Mapping[str, str]) -> None:
    with tenant_scope(conn, tenant_id):
        append(
            conn,
            tenant_id=tenant_id,
            actor=KEYRING_ACTOR,
            action=action,
            resource_type="data_key",
            resource_id=str(tenant_id),
            details=details,
        )


def encrypt_field(
    conn: Connection,
    tenant_id: UUID,
    column: str,
    row_id: UUID,
    plaintext: str,
    provider: KeyProvider | None = None,
) -> bytes:
    key = data_key(conn, tenant_id, provider or key_provider())
    return FORMAT_V1 + seal(key, plaintext.encode("utf-8"), _field_aad(tenant_id, column, row_id))


def decrypt_field(
    conn: Connection,
    tenant_id: UUID,
    column: str,
    row_id: UUID,
    blob: bytes,
    provider: KeyProvider | None = None,
) -> str:
    key = data_key(conn, tenant_id, provider or key_provider())
    return open_field(key, tenant_id, column, row_id, blob).decode("utf-8")


def open_field(key: bytes, tenant_id: UUID, column: str, row_id: UUID, blob: bytes) -> bytes:
    """يفك حقلاً بمفتاح مستأجره المفكوك."""
    blob = bytes(blob)
    if blob[:1] != FORMAT_V1:
        raise CryptoError("صيغة نص مشفر غير معروفة")
    return unseal(key, blob[1:], _field_aad(tenant_id, column, row_id))


def mac_key(conn: Connection, tenant_id: UUID, column: str,
            provider: KeyProvider | None = None) -> bytes:  # fmt: skip
    """مفتاح فرعي من مفتاح بيانات المستأجر لبصمة عمود (``mac``): يُطابق بها حقل مشفر بلا فكه، ولا
    تُخمَّن قيمته من القاعدة وحدها."""
    key = data_key(conn, tenant_id, provider or key_provider())
    return hmac.digest(key, f"mansati:mac:v1|{tenant_id}|{column}".encode(), "sha256")


def mac(key: bytes, value: bytes) -> str:
    return hmac.new(key, value, hashlib.sha256).hexdigest()


def stored_keys(conn: Connection, provider: KeyProvider) -> dict[UUID, bytes | None]:
    """مفاتيح المستأجرين القائمة مفكوكة (بدور المالك)، و ``None`` لما لا يُفتح. لا يُنشئ مفتاحاً."""
    found: dict[UUID, bytes | None] = {}
    query = "SELECT tenant_id, master_key_id, wrapped_key FROM identity.tenant_data_keys"
    for tenant_id, key_id, wrapped in conn.execute(query).fetchall():
        try:
            key = provider.unwrap(WrappedKey(key_id, bytes(wrapped)), _dek_context(tenant_id))
        except CryptoError:
            key = None
        found[tenant_id] = key
    return found


def encrypt_json(
    conn: Connection,
    tenant_id: UUID,
    column: str,
    row_id: UUID,
    value: Mapping[str, Any],
    provider: KeyProvider | None = None,
) -> bytes:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return encrypt_field(conn, tenant_id, column, row_id, text, provider)


def decrypt_json(
    conn: Connection,
    tenant_id: UUID,
    column: str,
    row_id: UUID,
    blob: bytes,
    provider: KeyProvider | None = None,
) -> dict[str, Any]:
    value = json.loads(decrypt_field(conn, tenant_id, column, row_id, blob, provider))
    if not isinstance(value, dict):
        raise CryptoError("حقل JSON المشفر ليس كائناً")
    return value


def rotate(conn: Connection, provider: KeyProvider) -> int:
    """يعيد تغليف مفاتيح البيانات تحت النسخة الحالية للمفتاح الرئيسي؛ يعيد عددها. معاملة واحدة."""
    current = provider.current_key_id()
    with conn.transaction():
        rows = conn.execute(
            "SELECT tenant_id, master_key_id, wrapped_key FROM identity.tenant_data_keys "
            "WHERE master_key_id <> %s FOR UPDATE",
            (current,),
        ).fetchall()
        for tenant_id, key_id, wrapped in rows:
            context = _dek_context(tenant_id)
            rewrapped = provider.wrap(
                provider.unwrap(WrappedKey(key_id, bytes(wrapped)), context), context
            )
            conn.execute(
                "UPDATE identity.tenant_data_keys SET master_key_id = %s, wrapped_key = %s, "
                "rotated_at = now() WHERE tenant_id = %s",
                (rewrapped.master_key_id, rewrapped.ciphertext, tenant_id),
            )
            details = {"from_master_key_id": key_id, "to_master_key_id": rewrapped.master_key_id}
            _audit_key(conn, tenant_id, "key.rotated", details)
    return len(rows)


def encrypt_plaintext_totp(conn: Connection) -> int:
    """خطوة بيانات الهجرة 0005 (بدور المالك): تشفر كل سر TOTP صريح قائم. المزود عند الحاجة فقط."""
    rows = conn.execute(
        "SELECT tenant_id, id, mfa_secret FROM identity.users "
        "WHERE mfa_secret IS NOT NULL AND mfa_secret_enc IS NULL"
    ).fetchall()
    for tenant_id, user_id, secret in rows:
        blob = encrypt_field(conn, tenant_id, TOTP_COLUMN, user_id, secret)
        conn.execute(
            "UPDATE identity.users SET mfa_secret_enc = %s WHERE tenant_id = %s AND id = %s",
            (blob, tenant_id, user_id),
        )
    return len(rows)


def encrypt_plaintext_job_payloads(conn: Connection) -> int:
    """خطوة بيانات الهجرة 0013 (بدور المالك، Q-32): تشفر كل حمولة مهمة أو جدول صريحة قائمة."""
    count = 0
    for column, (select, update) in _PLAINTEXT_PAYLOADS.items():
        for tenant_id, row_id, payload in conn.execute(select).fetchall():
            blob = encrypt_json(conn, tenant_id, column, row_id, payload)
            conn.execute(update, (blob, tenant_id, row_id))
            count += 1
    return count


def main(argv: list[str]) -> int:
    if argv != ["rotate"]:
        print("الاستخدام: python -m app.shared.keyring rotate")
        return 2
    with DbSettings.from_env("owner").connect() as conn:
        count = rotate(conn, key_provider())
    print(f"مفاتيح البيانات المعاد تغليفها: {count}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))

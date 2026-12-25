"""صفوف استخراج الإطار من وثيقة (C3، T-214-cont؛ A8): الحالة، ونص الوثيقة وقت انتظار النموذج وحده.
SQL والتشفير داخل ``tenant_scope`` المستدعي. كل تغيير حالة مشروط ببقاء الصف مفتوحاً."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from app.shared.keyring import decrypt_json, encrypt_json
from app.shared.tenancy import Connection

TEXT = "framework.extractions.text_enc"
OPEN = ("queued", "waiting")
MESSAGES = {
    "queued": "استخراج الإطار في الطابور.",
    "waiting": "الاستخراج ينتظر النموذج اللغوي لأنه متوقف الآن، ويُستأنف وحده حين يعود."
    " لا تُعد رفع الوثيقة. لإلغائه أضف بنود الإطار يدوياً أو ارفع وثيقة أخرى.",
    "extracted": "اكتمل الاستخراج، وبنوده تنتظر مراجعتك.",
    "failed": "لم يكتمل الاستخراج، ولم يُكتب شيء في الإطار.",
    "superseded": "حل محله طلب أحدث.",
}


@dataclass(frozen=True)
class Extraction:
    id: UUID
    framework_id: UUID
    file_id: UUID
    status: str
    code: str | None
    retry_at: datetime | None
    updated_at: datetime

    @property
    def open(self) -> bool:
        return self.status in OPEN

    def document(self) -> dict[str, Any]:
        return {"job_id": str(self.id), "file_id": str(self.file_id), "status": self.status,
                "code": self.code, "message_ar": MESSAGES[self.status],
                "retry_at": None if self.retry_at is None else self.retry_at.isoformat(),
                "updated_at": self.updated_at.isoformat()}  # fmt: skip


_SELECT = "SELECT id, framework_id, file_id, status, code, retry_at, updated_at FROM"
_SELECT += " framework.extractions"


def _one(conn: Connection, where: str, key: UUID) -> Extraction | None:
    row = conn.execute(f"{_SELECT} WHERE {where}", (key,)).fetchone()
    return None if row is None else Extraction(*row)


def get(conn: Connection, extraction_id: UUID) -> Extraction | None:
    return _one(conn, "id = %s", extraction_id)


def latest(conn: Connection, framework_id: UUID) -> Extraction | None:
    return _one(conn, "framework_id = %s ORDER BY seq DESC LIMIT 1", framework_id)


def insert(
    conn: Connection, tenant: UUID, extraction_id: UUID, framework_id: UUID, file_id: UUID,
    now: datetime,
) -> bool:  # fmt: skip
    """``False`` إن كان للإطار استخراج مفتوح آخر."""
    return bool(conn.execute(
        "INSERT INTO framework.extractions (tenant_id, id, framework_id, file_id, created_at,"
        " updated_at) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (tenant, extraction_id, framework_id, file_id, now, now),
    ).rowcount)  # fmt: skip


def close(
    conn: Connection, extraction_id: UUID, now: datetime,
    status: Literal["extracted", "failed", "superseded"], code: str | None = None,
) -> bool:  # fmt: skip
    """ينهي الصف المفتوح ويمحو نصه. ``False`` إن انتهى قبل ذلك."""
    return bool(conn.execute(
        "UPDATE framework.extractions SET status = %s, code = %s, text_enc = NULL,"
        " retry_at = NULL, updated_at = %s WHERE id = %s AND status = ANY(%s)",
        (status, code, now, extraction_id, list(OPEN)),
    ).rowcount)  # fmt: skip


def wait(
    conn: Connection, tenant: UUID, extraction_id: UUID, now: datetime, until: datetime, text: str
) -> bool:
    """ينتظر النموذج حتى ``until``؛ النص يُشفَّر في أول انتظار وحده."""
    blob = encrypt_json(conn, tenant, TEXT, extraction_id, {"text": text})
    return bool(conn.execute(
        "UPDATE framework.extractions SET status = 'waiting', retry_at = %s, updated_at = %s,"
        " text_enc = coalesce(text_enc, %s) WHERE id = %s AND status = ANY(%s)",
        (until, now, blob, extraction_id, list(OPEN)),
    ).rowcount)  # fmt: skip


def text(conn: Connection, tenant: UUID, extraction_id: UUID) -> str | None:
    row = conn.execute(
        "SELECT text_enc FROM framework.extractions WHERE id = %s", (extraction_id,)
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return str(decrypt_json(conn, tenant, TEXT, extraction_id, row[0])["text"])

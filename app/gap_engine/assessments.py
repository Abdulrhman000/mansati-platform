"""قرارات الإنسان على الاقتراح والمؤشر (C5، T-108-cont2؛ DS-03.R026؛ هجرة 0048). داخل
``tenant_scope`` المستدعي.

- ``practice_rejections``: بند مقترح رفضه إنسان فلا يُقترح ثانية؛ تأكيده لاحقاً يحذف الرفض.
- ``kpi_assessments``: إلحاقي. آخر حكم لكل (دليل المؤشر، البند، الجانب) هو الساري. بالرمز لا بمعرّف
  النسخة، وتغيّر نص البند يوقف دليل المؤشر نفسه حتى يُراجع (Q-298).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from app.shared.tenancy import Connection


def rejections(conn: Connection, framework_id: UUID) -> list[tuple[str, str]]:
    rows = conn.execute(
        "SELECT practice, node_code FROM gap_engine.practice_rejections WHERE framework_id = %s"
        " ORDER BY practice, node_code", (framework_id,),
    )  # fmt: skip
    return [(r[0], r[1]) for r in rows.fetchall()]


def reject(
    conn: Connection, tenant_id: UUID, framework_id: UUID, practice: str, node_code: str,
    by: UUID, now: datetime,
) -> bool:  # fmt: skip
    return bool(conn.execute(
        "INSERT INTO gap_engine.practice_rejections (tenant_id, framework_id, practice, node_code,"
        " rejected_by, rejected_at) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (tenant_id, framework_id, practice, node_code, by, now),
    ).rowcount)  # fmt: skip


def withdraw(conn: Connection, framework_id: UUID, practice: str, node_code: str) -> None:
    conn.execute(
        "DELETE FROM gap_engine.practice_rejections WHERE framework_id = %s AND practice = %s"
        " AND node_code = %s", (framework_id, practice, node_code),
    )  # fmt: skip


def assess(
    conn: Connection, tenant_id: UUID, framework_id: UUID, evidence_id: UUID, node_code: str,
    aspect: str, outcome: str, note_ar: str | None, support: Sequence[UUID], by: UUID,
    now: datetime,
) -> int:  # fmt: skip
    row = conn.execute(
        "INSERT INTO gap_engine.kpi_assessments (tenant_id, framework_id, evidence_id, node_code,"
        " aspect, outcome, note_ar, evidence_item_ids, assessed_by, assessed_at)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING seq",
        (tenant_id, framework_id, evidence_id, node_code, aspect, outcome, note_ar,
         list(support), by, now),
    ).fetchone()  # fmt: skip
    assert row is not None  # noqa: S101 - RETURNING
    return int(row[0])


def current(conn: Connection, framework_id: UUID) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """(دليل المؤشر، رمز البند) ← أحكامه السارية بترتيب الجانب."""
    rows = conn.execute(
        "SELECT DISTINCT ON (evidence_id, node_code, aspect) evidence_id::text, node_code, aspect,"
        " outcome, note_ar, evidence_item_ids, assessed_at FROM gap_engine.kpi_assessments"
        " WHERE framework_id = %s ORDER BY evidence_id, node_code, aspect, seq DESC",
        (framework_id,),
    ).fetchall()
    out: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for evidence_id, code, aspect, outcome, note, support, at in rows:
        out.setdefault((evidence_id, code), []).append({
            "aspect": aspect, "outcome": outcome, "note_ar": note,
            "evidence_item_ids": [str(i) for i in support],
            "assessed_at": at.isoformat()})  # fmt: skip
    return out

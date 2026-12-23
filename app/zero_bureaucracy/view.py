"""عرض نسخة إجراء (C25، T-201): الوثيقة بعقدها من المسودة الحية أو من الصورة المجمّدة، والمنفذ الذي
يقرأ منه الفرز (T-202). كل الدوال تعمل داخل ``tenant_scope`` للمستدعي."""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID

from app.organization.api import SopOutline, sop_outlines
from app.shared.contracts import validate
from app.shared.tenancy import Connection
from app.zero_bureaucracy import document, record
from app.zero_bureaucracy.content import Draft
from app.zero_bureaucracy.record import Procedure, Version

CONTRACT = "procedure"


def frozen_baseline(
    conn: Connection, tenant_id: UUID, procedure_id: UUID, version: int | None = None
) -> dict[str, Any] | None:
    """**منفذ T-202:** نسخة مجمّدة (الأخيرة افتراضياً) بأرقامها الموسومة، أو ``None``. المسودة لا
    تخرج من هنا أبداً. ``conn`` داخل ``tenant_scope``، والسياق المستدعي يصرّح للمستخدم."""
    row = record.procedure(conn, procedure_id)
    history = record.versions(conn, [procedure_id]).get(procedure_id, [])
    frozen = [v for v in history if v.frozen and version in (None, v.version)]
    if row is None or not frozen:
        return None
    return present(conn, tenant_id, row, frozen[-1])


def present(conn: Connection, tenant_id: UUID, row: Procedure, v: Version) -> dict[str, Any]:
    """وثيقة النسخة بعقدها. المجمّدة من صورتها وحدها، فلا يغيّرها تغير الدليل."""
    sop = None if v.frozen else sop_outlines(conn, [row.code]).get(row.code)
    draft = stored(conn, row, v)
    title, unit, titles = identity(row, v, sop)
    sop_id = text_or_none(row.sop_id) if v.sop_digest is not None else None
    seal = fingerprint(conn, row, v, sop)
    doc = {
        "id": str(row.id), "tenant_id": str(tenant_id), "version": v.version, "status": v.status,
        **document.body(row.code, title, str(unit), sop_id, draft.steps, draft.volume, titles),
        "sop_changed": not v.frozen and stale(v, sop), "content_sha256": seal,
        "updated_at": v.updated_at.isoformat(),
        "frozen_at": None if v.frozen_at is None else v.frozen_at.isoformat(),
    }  # fmt: skip
    validate(CONTRACT, doc)
    return doc


def fingerprint(conn: Connection, row: Procedure, v: Version, sop: SopOutline | None) -> str:
    """بصمة نسخة كما تُقرأ الآن: المجمّدة ببصمتها، والمسودة بأسماء دليلها الحالية."""
    if v.content_sha256 is not None:
        return v.content_sha256
    draft, (title, unit, titles) = stored(conn, row, v), identity(row, v, sop)
    sop_id = text_or_none(row.sop_id) if v.sop_digest is not None else None
    return document.digest(
        row.code, str(title), str(unit), sop_id, draft.steps, draft.volume, titles)  # fmt: skip


def identity(
    row: Procedure, v: Version, sop: SopOutline | None
) -> tuple[str | None, UUID, dict[int, str]]:
    """عنوان النسخة ووحدتها وأسماء خطواتها: من صورتها إن جُمّدت، وإلا فمن الدليل أو من الإجراء."""
    if v.unit_id is not None:
        return v.title_ar, v.unit_id, {}
    if row.sop_id is not None and sop is not None:
        return sop.title_ar, sop.unit_id, {s.step_no: s.title_ar for s in sop.steps}
    if row.unit_id is None:  # pragma: no cover - قيد القاعدة يمنعه: لا دليل يُحذف
        raise LookupError("لا وحدة لهذا الإجراء")
    return row.title_ar, row.unit_id, {}


def stored(conn: Connection, row: Procedure, v: Version) -> Draft:
    steps, volume = record.content(conn, v.id)
    return Draft(row.code, v.title_ar, None, volume, steps)


def stale(v: Version, sop: SopOutline | None) -> bool:
    """تغيّر الدليل بعد حفظ المسودة، أو سُجل دليل لإجراء كان بلا دليل."""
    return v.sop_digest != (None if sop is None else sop_digest(sop))


def sop_digest(sop: SopOutline) -> str:
    steps = [[s.step_no, s.title_ar, s.task_class, str(s.mandate_id)] for s in sop.steps]
    facts = [str(sop.unit_id), sop.title_ar, steps]
    return hashlib.sha256(json.dumps(facts, ensure_ascii=False).encode("utf-8")).hexdigest()


def version_list(versions: list[Version]) -> list[dict[str, Any]]:
    return [{"version": v.version, "status": v.status,
             "frozen_at": None if v.frozen_at is None else v.frozen_at.isoformat()}
            for v in versions]  # fmt: skip


def text_or_none(value: UUID | None) -> str | None:
    return None if value is None else str(value)

"""مصفوفة السجل الخاصة بالجهة (C26، T-206؛ DS-05.R006؛ Q-288 البند 4): يحررها شخص ويعتمدها غيره.

- ``tenant_matrix``: السارية الآن: آخر نسخة معتمدة برقم القاعدة، وإلا مصفوفة المنصة. ونوع مستند
  أضافته المنصة بعد اعتماد الجهة يُقرأ من المنصة، فلا تعطل الترقية تقريراً.
- النسخة كاملة: الجمهور الأربعة والمواقف الأربعة. وللجهة تغيير النصوص وإضافة أنواع مستندات، لا تغيير
  جمهور نوع من أنواع المنصة ولا موقفه.
- نصوصها توجيه يصل إلى النموذج، فكل نص منها سطر واحد يجتاز بوابة النص، عند الحفظ وعند الاعتماد.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from typing import Any, Literal
from uuid import UUID

from psycopg.types.json import Jsonb

from app.audit.api import Actor, append
from app.drafting.api import MarketNotSet, TenantMarkets, check_text
from app.engines.api import canonical_json
from app.organization.api import current_graph
from app.policy.api import Awaiting, Deciding, PermissionDenied, Resource, Subject, require
from app.register.choice import RegisterChoice, RegisterUnresolved, audience_of, choose
from app.register.matrix import (
    AUDIENCE_LEVELS,
    SITUATIONS,
    MatrixError,
    RegisterMatrix,
    document,
    load_matrix,
    parse_matrix,
)
from app.shared.changes import draft_waiting
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

READ, MANAGE = "register.matrix.read", "register.matrix.manage"
APPROVE = "register.matrix.approve"
SAVED, APPROVED = "register.matrix_saved", "register.matrix_approved"
REFUSED = "register.write_rejected"
EVENTS = (SAVED, APPROVED, REFUSED)
"""مقترح ``audit-event`` 1.44.0."""
RESOURCE = "register_matrix"
_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('register.matrix:' || %s, 0))"
_CODE = re.compile(r"[a-z][a-z0-9_]{1,59}")  # ``draft-section.document_type``


class MatrixConflict(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


REJECTIONS = (PermissionDenied, MatrixConflict, MatrixError)


@dataclass(frozen=True)
class Stored:
    version: int
    status: str
    content: dict[str, Any]
    content_sha256: str
    editors: tuple[UUID, ...]
    updated_at: datetime

    @property
    def approved(self) -> bool:
        return self.status == "approved"


def _history(conn: Connection) -> list[Stored]:
    rows = conn.execute(
        "SELECT version, status, content, content_sha256, editors, updated_at"
        " FROM register.matrices ORDER BY version"
    ).fetchall()
    return [Stored(r[0], r[1], r[2], r[3], tuple(r[4]), r[5]) for r in rows]


def tenant_matrix(conn: Connection) -> RegisterMatrix:
    """``conn`` داخل ``tenant_scope``، والسياق المستدعي يصرّح للمستخدم."""
    return _in_force(_history(conn))


def _in_force(history: list[Stored]) -> RegisterMatrix:
    approved = [s for s in history if s.approved]
    platform = load_matrix()
    if not approved:
        return platform
    own = parse_matrix({**approved[-1].content, "version": approved[-1].version})
    types = {**platform.document_types, **own.document_types}
    return replace(own, document_types=types, source="tenant")


def choose_for_reader(
    conn: Connection, subject: Subject, document_type: str, *, reader_code: str | None,
    audience_level: str | None, situation: str | None = None, default: str | None = None,
) -> RegisterChoice:  # fmt: skip
    """السجل لمتلقٍ يُسمى برمزه في الهيكل أو بمستواه، بالمصفوفة السارية. لا متلقي يُستنتج."""
    if reader_code is not None and audience_level is not None:
        raise RegisterUnresolved("audience_conflict", "حدد المتلقي برمزه أو بمستواه، لا بهما")
    level = audience_level or default
    if reader_code is not None:
        require(subject, "org.read", Resource("org_graph", subject.tenant_id))
        level = audience_of(current_graph(conn, subject.tenant_id), reader_code)
    return choose(document_type, audience_level=level, situation=situation,
                  matrix=tenant_matrix(conn))  # fmt: skip


class MatrixService:
    def __init__(
        self, markets: TenantMarkets, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._markets, self._clock = markets, clock

    def matrix(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require(subject, READ, Resource(RESOURCE, subject.tenant_id))
            _require_wired()
            return _view(_history(conn))

    def save(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """مسودة كاملة. بلا ``content``: نسخة المنصة. ``base_sha256`` بصمة ما قُرئ."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(_LOCK, (str(subject.tenant_id),))
                require(subject, MANAGE, Resource(RESOURCE, subject.tenant_id))
                _require_wired()
                _only(body, "content", "base_sha256")
                given = body.get("content")
                content = document(load_matrix()) if given is None else _parsed(given)
                self._gate(subject.tenant_id, content)
                history = _history(conn)
                latest = history[-1] if history else None
                if body.get("base_sha256") != (None if latest is None else latest.content_sha256):
                    raise MatrixConflict("draft_changed", "تغيّرت المصفوفة بعد قراءتك، أو لم تُرسل "
                                         "بصمة ما قرأته (base_sha256)")  # fmt: skip
                sha256 = hashlib.sha256(canonical_json(content)).hexdigest()
                version = self._store(conn, subject, latest, content, sha256)
                self._audit(conn, subject, ip, SAVED,
                            {"version": version, "content_sha256": sha256})  # fmt: skip
                return _view(_history(conn))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "matrix_save", exc)
            raise

    def approve(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """يعتمد المسودة التي قرأها: ``version`` و ``content_sha256``. ليس من محرريها."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(_LOCK, (str(subject.tenant_id),))
                history = _history(conn)
                latest = history[-1] if history else None
                mine = latest is not None and subject.user_id in latest.editors
                require(subject, APPROVE, Resource(RESOURCE, subject.tenant_id),
                        {"submitted_by": subject.user_id} if mine else {})  # fmt: skip
                _require_wired()
                _only(body, "version", "content_sha256")
                if latest is None or latest.approved or (
                    body.get("version"), body.get("content_sha256")
                ) != (latest.version, latest.content_sha256):  # fmt: skip
                    raise MatrixConflict("draft_changed", "هذه ليست مسودة المصفوفة الحالية؛ اقرأها "
                                         "ثم اعتمدها")  # fmt: skip
                self._gate(subject.tenant_id, _parsed(latest.content))
                conn.execute(
                    "UPDATE register.matrices SET status = 'approved', approved_by = %s,"
                    " approved_at = %s WHERE version = %s",
                    (subject.user_id, self._clock(), latest.version),
                )
                self._audit(conn, subject, ip, APPROVED, {
                    "version": latest.version, "content_sha256": latest.content_sha256,
                })  # fmt: skip
                return _view(_history(conn))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "matrix_approve", exc)
            raise

    def awaiting(self, conn: Connection, subject: Subject) -> Awaiting:
        """المسودة إن انتظرت الفاعل (صندوق الاعتماد، T-211-cont)، بفرقها عن المصفوفة السارية."""
        out = Awaiting()
        with tenant_scope(conn, subject.tenant_id):
            _require_wired()
            history = _history(conn)
            if history and not history[-1].approved:
                last = history[-1]
                held = next((s for s in reversed(history) if s.approved), None)
                out.add(
                    Deciding(subject, APPROVE).verdict(
                        RESOURCE, partial(Resource, RESOURCE, subject.tenant_id), last.editors),
                    partial(draft_waiting, "مصفوفة السجل", last.version, last.content_sha256,
                            last.updated_at,
                            _by_cell(document(load_matrix()) if held is None else held.content),
                            _by_cell(last.content),
                            "نسخة المنصة" if held is None else f"النسخة المعتمدة {held.version}"),
                )  # fmt: skip
        return out

    def _store(
        self, conn: Connection, subject: Subject, latest: Stored | None,
        content: Mapping[str, Any], sha256: str,
    ) -> int:  # fmt: skip
        """يستبدل المسودة، أو يفتح نسخة تالية للمعتمدة."""
        now, me = self._clock(), subject.user_id
        if latest is None or latest.approved:
            version = 1 if latest is None else latest.version + 1
            conn.execute(
                "INSERT INTO register.matrices (tenant_id, version, content, content_sha256,"
                " editors, updated_at) VALUES (%s,%s,%s,%s,%s,%s)",
                (subject.tenant_id, version, Jsonb(dict(content)), sha256, [me], now),
            )
            return version
        conn.execute(
            "UPDATE register.matrices SET content = %s, content_sha256 = %s, editors = %s,"
            " updated_at = %s WHERE version = %s",
            (Jsonb(dict(content)), sha256, list(dict.fromkeys((*latest.editors, me))), now,
             latest.version),
        )  # fmt: skip
        return latest.version

    def _gate(self, tenant_id: UUID, content: Mapping[str, Any]) -> None:
        entries = [(k, e) for part in ("audiences", "situations", "document_types")
                   for k, e in content[part].items()]  # fmt: skip
        entries += [(f"{c['audience']}×{c['situation']}", c) for c in content["cells"]]
        for owner, entry in entries:
            for key, value in entry.items():
                if not key.endswith("_ar") or value is None:
                    continue
                try:
                    report = check_text(tenant_id, value, self._markets)
                except MarketNotSet as exc:
                    raise MatrixConflict("market_not_set", str(exc)) from exc
                if blocked := [f.text for f in report.findings if f.severity == "block"]:
                    raise MatrixError(f"{owner}: الحقل {key} لا يجتاز بوابة النص: «{blocked[0]}»")

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str,
        details: Mapping[str, object], outcome: Literal["success", "failure"] = "success",
    ) -> None:  # fmt: skip
        append(conn, tenant_id=subject.tenant_id, action=action, details=details, outcome=outcome,
               actor=Actor(type="user", id=str(subject.user_id), ip=ip), resource_type=RESOURCE,
               resource_id=None, now=self._clock())  # fmt: skip

    def _refused(
        self, conn: Connection, subject: Subject, ip: str | None, operation: str, exc: Exception
    ) -> None:
        """الرفض يُدقَّق بعد التراجع: العملية والرمز، بلا شيء من الطلب (نمط Q-256)."""
        code = exc.code if isinstance(exc, MatrixConflict) else "invalid_request"
        if isinstance(exc, PermissionDenied):
            state = exc.decision.license_state
            code = "forbidden" if state is None else f"license_{state}"
        if _wired():
            with tenant_scope(conn, subject.tenant_id):
                self._audit(conn, subject, ip, REFUSED, {"operation": operation, "code": code},
                            "failure")  # fmt: skip


def _wired() -> bool:
    return set(EVENTS) <= set(load_schema("audit-event")["properties"]["action"]["enum"])


def _require_wired() -> None:
    if not _wired():
        raise MatrixConflict("contract_pending", "مصفوفة الجهة بانتظار ضم العقد المقترح")


def _only(body: Mapping[str, Any], *fields: str) -> None:
    if unknown := sorted(set(body) - set(fields)):
        raise MatrixError(f"{str(unknown[0])[:60]}: حقل غير معروف في الطلب")


def _parsed(given: Any) -> dict[str, Any]:
    """مصفوفة كاملة بحقولها المعروفة وحدها، وأنواع المنصة بجمهورها وموقفها كما هي."""
    if not isinstance(given, dict):
        raise MatrixError("content: يُتوقع كائن")
    own, platform = parse_matrix({**given, "version": 1}), load_matrix()
    if set(own.audiences) != set(AUDIENCE_LEVELS) or set(own.situations) != set(SITUATIONS):
        raise MatrixError("المصفوفة تلزمها السجلات الأربعة والمواقف الأربعة")
    for code, kind in own.document_types.items():
        if not _CODE.fullmatch(code):
            raise MatrixError(f"{code[:60]}: رمز نوع المستند حروف لاتينية صغيرة وأرقام وشرطة سفلية")
        fixed = platform.document_types.get(code)
        if fixed is not None and replace(fixed, label_ar=kind.label_ar) != kind:
            raise MatrixError(f"{code}: جمهور نوع المستند وموقفه ثابتان في المنصة")
    content = document(own)
    if unknown := _unknown(given, content):
        raise MatrixError(f"{unknown[:60]}: حقل غير معروف في المصفوفة")
    return content


def _unknown(given: Any, known: Any) -> str | None:
    """أول حقل لا تقرؤه المصفوفة: يُرفض ولا يسقط بصمت."""
    if isinstance(given, dict):
        pairs = [(v, known[k]) for k, v in given.items() if k in known]
        if extra := sorted(str(k) for k in given if k not in known):
            return extra[0]
    else:  # الخلايا كلها بشكل واحد
        pairs = [(v, known[0]) for v in given] if isinstance(given, list) else []
    return next((found for v, k in pairs if (found := _unknown(v, k))), None)


def _by_cell(content: Mapping[str, Any]) -> dict[str, Any]:
    """الخلايا باسمي متلقيها وموقفها بدل ترتيبها، فلا يظهر نقل خلية تغييراً في غيرها."""
    names = ("audience", "situation")
    cells = {".".join(c[n] for n in names): {k: v for k, v in c.items() if k not in names}
             for c in content["cells"]}  # fmt: skip
    return {**content, "cells": cells}


def _view(history: list[Stored]) -> dict[str, Any]:
    """آخر نسخة للجهة أو نسخة المنصة إن لم تحفظ شيئاً، ومعها ما يسري الآن."""
    current, last = _in_force(history), history[-1] if history else None
    return {
        "version": None if last is None else last.version,
        "status": None if last is None else last.status,
        "content_sha256": None if last is None else last.content_sha256,
        "content": document(load_matrix()) if last is None else last.content,
        "in_force": {"source": current.source, "version": current.version},
    }  # fmt: skip

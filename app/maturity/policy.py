"""سياسة درجة النضج (C24: الأوزان والعتبات بيانات قابلة للضبط؛ T-208).

المواصفات تسمي الأبعاد والعتبات ولا تذكر أرقامها، فنسخة المنصة
``config/maturity/policy-v1.json`` كلها ``[تقدير]`` بسببه.
لا درجة قبل أن تحفظ الجهة نسختها ويعتمدها غير من حررها."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.engines.api import MaturityPolicy, canonical_json
from app.maturity import record
from app.maturity.base import (
    LOCK,
    POLICY_APPROVE,
    POLICY_APPROVED,
    POLICY_MANAGE,
    POLICY_SAVED,
    READ,
    REJECTIONS,
    Audited,
    MaturityConflict,
    MaturityInvalid,
    MaturityNotFound,
    only,
    require_wired,
)
from app.maturity.record import StoredPolicy
from app.maturity.schedules import ensure_schedules
from app.policy.api import Resource, Subject, require
from app.shared.tenancy import Connection, tenant_scope

PLATFORM = Path(__file__).resolve().parents[2] / "config" / "maturity" / "policy-v1.json"
TARGET = ("maturity_policy", None)


def current(conn: Connection) -> StoredPolicy:
    approved = [p for p in record.policies(conn) if p.status == "approved"]
    if not approved:
        raise MaturityConflict("no_policy", "لا نسخة معتمدة من أوزان النضج وعتباته؛ احفظها "
                               "واعتمدها أولاً")  # fmt: skip
    return approved[-1]


class PolicyService(Audited):
    def policy(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require(subject, READ, Resource("agent", subject.tenant_id))
            require_wired()
            return _view(record.policies(conn))

    def save_policy(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """مسودة كاملة. بلا ``content``: نسخة المنصة. ``base_sha256`` بصمة ما قُرئ."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                require(subject, POLICY_MANAGE, Resource("maturity_policy", subject.tenant_id))
                require_wired()
                only(body, "content", "base_sha256")
                given = body.get("content")
                if given is None:
                    given = json.loads(PLATFORM.read_text(encoding="utf-8"))
                content = _parsed(given)
                history = record.policies(conn)
                latest = history[-1] if history else None
                if body.get("base_sha256") != (None if latest is None else latest.content_sha256):
                    raise MaturityConflict("draft_changed", "تغيّرت السياسة بعد قراءتك، أو لم تُرسل "
                                           "بصمة ما قرأته (base_sha256)")  # fmt: skip
                sha256 = hashlib.sha256(canonical_json(content)).hexdigest()
                number = record.save_policy(conn, subject.tenant_id, subject.user_id,
                                            self._clock(), latest, content, sha256)  # fmt: skip
                self._audit(conn, subject, ip, POLICY_SAVED, TARGET,
                            {"version": number, "content_sha256": sha256})  # fmt: skip
                return _view(record.policies(conn))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "policy_save", TARGET, exc)
            raise

    def approve_policy(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """يعتمد المسودة التي قرأها: ``version`` و ``content_sha256``. ليس من محرريها."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                history = record.policies(conn)
                latest = history[-1] if history else None
                mine = latest is not None and subject.user_id in latest.editors
                require(subject, POLICY_APPROVE, Resource("maturity_policy", subject.tenant_id),
                        {"submitted_by": subject.user_id} if mine else {})  # fmt: skip
                require_wired()
                if latest is None or latest.status == "approved" or (
                    body.get("version"), body.get("content_sha256")
                ) != (latest.version, latest.content_sha256):  # fmt: skip
                    raise MaturityConflict("draft_changed", "هذه ليست مسودة السياسة الحالية؛ "
                                           "اقرأها ثم اعتمدها")  # fmt: skip
                record.approve_policy(conn, latest.version, subject.user_id, self._clock())
                ensure_schedules(conn, subject.tenant_id, self._clock())
                self._audit(conn, subject, ip, POLICY_APPROVED, TARGET, {
                    "version": latest.version, "content_sha256": latest.content_sha256,
                })  # fmt: skip
                return _view(record.policies(conn))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "policy_approve", TARGET, exc)
            raise


def _parsed(given: Any) -> dict[str, Any]:
    try:
        return MaturityPolicy.model_validate(given).model_dump(mode="json")
    except ValidationError as exc:
        first = exc.errors()[0]
        at = ".".join(["content", *map(str, first["loc"])])[:120]
        cause = first.get("ctx", {}).get("error")
        message = str(cause) if isinstance(cause, ValueError) else "قيمة ناقصة أو غير مقبولة"
        raise MaturityInvalid(at, message) from None


def _view(history: list[StoredPolicy]) -> dict[str, Any]:
    if not history:
        raise MaturityNotFound("لا سياسة نضج محفوظة لهذه الجهة")
    last = history[-1]
    return {
        "version": last.version, "status": last.status, "content_sha256": last.content_sha256,
        "content": last.content,
        "approved_version": max((p.version for p in history if p.status == "approved"),
                                default=None),
    }  # fmt: skip

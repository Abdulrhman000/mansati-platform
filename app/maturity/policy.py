"""سياسة درجة النضج (C24: الأوزان والعتبات بيانات قابلة للضبط؛ T-208).

المواصفات تسمي الأبعاد والعتبات ولا تذكر أرقامها، فنسخة المنصة
``config/maturity/policy-v1.json`` كلها ``[تقدير]`` بسببه.
لا درجة قبل أن تحفظ الجهة نسختها ويعتمدها غير من حررها. وعتبات البحث والتطوير (T-209) سياسة ثانية
بالخطوات نفسها، ونسختها ``rnd-policy-v1.json`` كلها ``[تقدير]`` كذلك."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from app.engines.api import MaturityPolicy, RndPolicy, canonical_json
from app.maturity import record
from app.maturity.base import (
    LOCK,
    POLICY_APPROVE,
    POLICY_APPROVED,
    POLICY_MANAGE,
    POLICY_SAVED,
    READ,
    REJECTIONS,
    RND_POLICY_APPROVE,
    RND_POLICY_APPROVED,
    RND_POLICY_MANAGE,
    RND_POLICY_SAVED,
    Audited,
    MaturityConflict,
    MaturityInvalid,
    MaturityNotFound,
    only,
    require_wired,
)
from app.maturity.record import POLICIES, RND_POLICIES, PolicyTable, StoredPolicy
from app.maturity.schedules import ensure_rnd_schedule, ensure_schedules
from app.policy.api import Awaiting, Deciding, Resource, Subject, require
from app.shared.changes import draft_waiting
from app.shared.tenancy import Connection, tenant_scope

_CONFIG = Path(__file__).resolve().parents[2] / "config" / "maturity"
PLATFORM, RND_PLATFORM = _CONFIG / "policy-v1.json", _CONFIG / "rnd-policy-v1.json"


def approved_policy(conn: Connection, table: PolicyTable = POLICIES) -> StoredPolicy | None:
    return next((p for p in reversed(record.policies(conn, table)) if p.status == "approved"), None)


def current(conn: Connection) -> StoredPolicy:
    approved = approved_policy(conn)
    if approved is None:
        raise MaturityConflict("no_policy", "لا نسخة معتمدة من أوزان النضج وعتباته؛ احفظها "
                               "واعتمدها أولاً")  # fmt: skip
    return approved


class PolicyService(Audited):
    table: PolicyTable = POLICIES
    resource = "maturity_policy"
    model: type[BaseModel] = MaturityPolicy
    platform = PLATFORM
    manage, approve = POLICY_MANAGE, POLICY_APPROVE
    saved, approved = POLICY_SAVED, POLICY_APPROVED
    prefix = ""
    title = "أوزان درجة النضج وعتباتها"
    schedule = staticmethod(ensure_schedules)

    @property
    def target(self) -> tuple[str, None]:
        return self.resource, None

    def policy(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require(subject, READ, Resource("agent", subject.tenant_id))
            require_wired(self.saved, self.approved)
            return _view(record.policies(conn, self.table))

    def save_policy(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """مسودة كاملة. بلا ``content``: نسخة المنصة. ``base_sha256`` بصمة ما قُرئ."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                require(subject, self.manage, Resource(self.resource, subject.tenant_id))
                require_wired(self.saved, self.approved)
                only(body, "content", "base_sha256")
                given = body.get("content")
                if given is None:
                    given = json.loads(self.platform.read_text(encoding="utf-8"))
                content = _parsed(given, self.model)
                history = record.policies(conn, self.table)
                latest = history[-1] if history else None
                if body.get("base_sha256") != (None if latest is None else latest.content_sha256):
                    raise MaturityConflict("draft_changed", "تغيّرت السياسة بعد قراءتك، أو لم تُرسل "
                                           "بصمة ما قرأته (base_sha256)")  # fmt: skip
                sha256 = hashlib.sha256(canonical_json(content)).hexdigest()
                number = record.save_policy(conn, subject.tenant_id, subject.user_id,
                                            self._clock(), latest, content, sha256,
                                            self.table)  # fmt: skip
                self._audit(conn, subject, ip, self.saved, self.target,
                            {"version": number, "content_sha256": sha256})  # fmt: skip
                return _view(record.policies(conn, self.table))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, f"{self.prefix}policy_save", self.target, exc)
            raise

    def awaiting(self, conn: Connection, subject: Subject) -> Awaiting:
        """المسودة إن انتظرت الفاعل (صندوق الاعتماد)، بفرقها عن آخر نسخة معتمدة."""
        out = Awaiting()
        with tenant_scope(conn, subject.tenant_id):
            require_wired(self.saved, self.approved)
            history = record.policies(conn, self.table)
            if history and history[-1].status == "draft":
                last, held = history[-1], approved_policy(conn, self.table)
                out.add(
                    Deciding(subject, self.approve).verdict(
                        self.resource, partial(Resource, self.resource, subject.tenant_id),
                        last.editors),
                    partial(draft_waiting, self.title, last.version, last.content_sha256,
                            last.updated_at, None if held is None else held.content, last.content,
                            "لا نسخة معتمدة قبلها" if held is None
                            else f"النسخة المعتمدة {held.version}"),
                )  # fmt: skip
        return out

    def approve_policy(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """يعتمد المسودة التي قرأها: ``version`` و ``content_sha256``. ليس من محرريها."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                history = record.policies(conn, self.table)
                latest = history[-1] if history else None
                mine = latest is not None and subject.user_id in latest.editors
                require(subject, self.approve, Resource(self.resource, subject.tenant_id),
                        {"submitted_by": subject.user_id} if mine else {})  # fmt: skip
                require_wired(self.saved, self.approved)
                if latest is None or latest.status == "approved" or (
                    body.get("version"), body.get("content_sha256")
                ) != (latest.version, latest.content_sha256):  # fmt: skip
                    raise MaturityConflict("draft_changed", "هذه ليست مسودة السياسة الحالية؛ "
                                           "اقرأها ثم اعتمدها")  # fmt: skip
                record.approve_policy(conn, latest.version, subject.user_id, self._clock(),
                                      self.table)  # fmt: skip
                self.schedule(conn, subject.tenant_id, self._clock())
                self._audit(conn, subject, ip, self.approved, self.target, {
                    "version": latest.version, "content_sha256": latest.content_sha256,
                })  # fmt: skip
                return _view(record.policies(conn, self.table))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, f"{self.prefix}policy_approve", self.target, exc)
            raise


class RndPolicyService(PolicyService):
    """عتبات الإشارات والجدوى (T-209؛ DS-09.R010)، بخطوات سياسة النضج نفسها."""

    table = RND_POLICIES
    resource = "rnd_policy"
    model = RndPolicy
    platform = RND_PLATFORM
    prefix = "rnd_"
    title = "عتبات البحث والتطوير"
    manage, approve = RND_POLICY_MANAGE, RND_POLICY_APPROVE
    saved, approved = RND_POLICY_SAVED, RND_POLICY_APPROVED
    schedule = staticmethod(ensure_rnd_schedule)


def _parsed(given: Any, model: type[BaseModel] = MaturityPolicy) -> dict[str, Any]:
    try:
        return model.model_validate(given).model_dump(mode="json")
    except ValidationError as exc:
        first = exc.errors()[0]
        at = ".".join(["content", *map(str, first["loc"])])[:120]
        cause = first.get("ctx", {}).get("error")
        message = str(cause) if isinstance(cause, ValueError) else "قيمة ناقصة أو غير مقبولة"
        raise MaturityInvalid(at, message) from None


def _view(history: list[StoredPolicy]) -> dict[str, Any]:
    if not history:
        raise MaturityNotFound("لا سياسة محفوظة لهذه الجهة")
    last = history[-1]
    return {
        "version": last.version, "status": last.status, "content_sha256": last.content_sha256,
        "content": last.content,
        "approved_version": max((p.version for p in history if p.status == "approved"),
                                default=None),
    }  # fmt: skip

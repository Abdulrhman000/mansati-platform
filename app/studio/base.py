"""ما تشترك فيه خطوات المصنع (C22، T-114): الرفض والإعدادات والصلاحية والتدقيق والعرض."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.agents.api import AgentRegistry
from app.audit.api import Actor, append
from app.policy.api import Resource, Subject, require
from app.shared.config import Setting, load_defaults
from app.shared.tenancy import Connection
from app.studio import documents, dryrun, plan, record
from app.studio.blueprints import Blueprint
from app.studio.record import Build


class StudioRejected(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """``kind``: ``invalid`` (422) أو ``conflict`` (409) أو ``forbidden`` (403) أو
    ``unavailable`` (503)."""

    def __init__(self, code: str, message: str, kind: str = "conflict", **extra: Any) -> None:
        super().__init__(message)
        self.code, self.message, self.kind, self.extra = code, message, kind, extra


@dataclass(frozen=True)
class StudioSettings:
    max_members: int
    targets: dryrun.SafetyTargets
    pending_retry_seconds: int = 300

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> StudioSettings:
        s = load_defaults() if settings is None else settings
        return cls(int(s["studio.team.max_members"].value), dryrun.SafetyTargets.from_defaults(s),
                   int(s["drafting.pending_retry_seconds"].value))  # fmt: skip


def utcnow() -> datetime:
    return datetime.now(UTC)


class StudioBase:
    registry: AgentRegistry
    settings: StudioSettings
    blueprints: dict[str, Blueprint]
    _clock: Callable[[], datetime]

    @staticmethod
    def _template(b: Build, member: Mapping[str, Any], code: str) -> dict[str, Any]:
        framework = b.body["framework"]
        refs = [] if framework is None else [framework["version_id"]]
        return plan.template(member, code=code, framework_refs=refs)

    def _blueprint(self, domain: str) -> Blueprint:
        if domain not in self.blueprints:
            raise StudioRejected("unknown_domain", "مجال غير معرّف", "invalid")
        return self.blueprints[domain]

    @staticmethod
    def _resource(subject: Subject, build_id: UUID | None = None) -> Resource:
        return Resource("agent_build", subject.tenant_id,
                        None if build_id is None else str(build_id))  # fmt: skip

    def _design(self, subject: Subject) -> None:
        self._human(subject)
        require(subject, "studio.design", self._resource(subject))
        self._contracts()

    @staticmethod
    def _human(subject: Subject) -> None:
        if subject.system:
            raise StudioRejected("human_only", "قرار المصنع بشري؛ فاعل النظام لا يبني ولا ينشر",
                                 "forbidden")  # fmt: skip

    @staticmethod
    def _contracts() -> None:
        if not documents.wired():
            raise StudioRejected("contract_pending", "عقود المصنع لم تُضم بعد")

    def _save(
        self, conn: Connection, subject: Subject, b: Build, action: str,
        details: Mapping[str, object], ip: str | None, *, write: bool = True,
    ) -> dict[str, Any]:  # fmt: skip
        if write:
            record.save(conn, b)
        self._audit(conn, subject, ip, action, b.id, details)
        return self._view(conn, subject, b)

    def _view(self, conn: Connection, subject: Subject, b: Build) -> dict[str, Any]:
        return documents.view(subject.tenant_id, b, record.approvals(conn, b),
                              self._spec_view(conn, subject.tenant_id, b),
                              self._study_view(conn, subject.tenant_id, b))  # fmt: skip

    # تكملها ``SpecSteps`` و ``StudySteps`` و ``StudioService``.

    def _study_view(self, conn: Connection, tenant_id: UUID, b: Build) -> dict[str, Any] | None:
        raise NotImplementedError

    def _study_ready(self, conn: Connection, tenant_id: UUID, b: Build) -> None:
        raise NotImplementedError

    def _study_submittable(self, conn: Connection, tenant_id: UUID, b: Build) -> None:
        raise NotImplementedError

    def _spec_view(self, conn: Connection, tenant_id: UUID, b: Build) -> dict[str, Any] | None:
        raise NotImplementedError

    def _spec_ready(self, conn: Connection, tenant_id: UUID, b: Build) -> None:
        raise NotImplementedError

    def _create(
        self, conn: Connection, subject: Subject, source: str, blueprint: Blueprint,
        body: Mapping[str, Any], subtasks: Sequence[str] | None, supervisor_id: UUID | None,
        ip: str | None,
    ) -> dict[str, Any]:  # fmt: skip
        raise NotImplementedError

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str, build_id: UUID,
        details: Mapping[str, object], outcome: Any = "success",
    ) -> None:  # fmt: skip
        append(conn, tenant_id=subject.tenant_id, action=action, resource_type="agent_build",
               actor=Actor(type="user", id=str(subject.user_id), ip=ip), details=details,
               resource_id=str(build_id), outcome=outcome, now=self._clock())  # fmt: skip


def with_editor(editors: tuple[UUID, ...], user: UUID) -> tuple[UUID, ...]:
    return editors if user in editors else (*editors, user)

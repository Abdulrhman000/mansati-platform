"""ختم الفرقة واعتمادها ونشرها (C22 الخطوتان 5 و 6، C16؛ T-114؛ DS-09.R001، DS-03.R015).

الختم على مسودة اختُبرت بلا حالة مفتوحة، ثم موافقة كل مشرف، ثم اعتماد الإدارة، ثم النشر عبر السجل.
القرار مربوط بمراجعة بعينها وبصمتها، والقاعدة (0042) تعيد فحص القواعد نفسها."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from typing import Any
from uuid import UUID

from app.agents.api import AgentRejected
from app.organization.api import unit_path
from app.policy.api import (
    Awaiting,
    Deciding,
    PermissionDenied,
    Resource,
    Subject,
    Verdict,
    require,
)
from app.shared.tenancy import Connection, tenant_scope
from app.studio import documents, record
from app.studio.base import StudioBase, StudioRejected, with_editor
from app.studio.hooks import deployed
from app.studio.record import Build


def _waiting_item(b: Build, role: str) -> dict[str, Any]:
    report = b.body["dry_run"]
    return {"id": str(b.id), "title_ar": b.body["charter"]["goal_ar"], "role": role,
            "since": documents.stamp(b.submitted_at or b.updated_at),
            "within_targets": bool(report["within_targets"])}  # fmt: skip


class ApprovalSteps(StudioBase):
    def submit(
        self, conn: Connection, subject: Subject, build_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        self._design(subject)
        with tenant_scope(conn, subject.tenant_id):
            b, now = record.load(conn, build_id, for_update=True), self._clock()
            if b.status != "tested":
                raise StudioRejected("not_tested", "التقديم بعد تشغيل جاف على المسودة الحالية")
            if b.body["dry_run"]["unresolved"]:
                raise StudioRejected("cases_open", "حالات كشفها التشغيل الجاف تنتظر قرارك",
                                     cases=b.body["dry_run"]["unresolved"])  # fmt: skip
            if b.body["charter"]["blueprint_version"] != self._blueprint(b.domain).version:
                raise StudioRejected("blueprint_changed", "تغير قالب المجال؛ أعد التشغيل الجاف")
            self._spec_ready(conn, subject.tenant_id, b)
            self._study_submittable(conn, subject.tenant_id, b)
            revision = b.revision + 1
            sealed = replace(
                b, status="submitted", revision=revision, submitted_by=subject.user_id,
                submitted_at=now, updated_at=now, editors=with_editor(b.editors, subject.user_id),
                seal=documents.seal(b.id, revision, b.body, subject.user_id),
            )  # fmt: skip
            return self._save(conn, subject, sealed, "studio.submitted",
                              {"seal": sealed.seal, "revision": revision}, ip)  # fmt: skip

    def supervise(
        self, conn: Connection, subject: Subject, build_id: UUID, decision: str,
        reason: str | None = None, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """موافقة مشرف: هو نفسه مشرف عضو في الخطة، وبصلاحية على وحدة كل عضو يشرف عليه."""
        self._human(subject)
        with tenant_scope(conn, subject.tenant_id):
            b = self._sealed(conn, subject, build_id, "studio.supervise")
            return self._decide(conn, subject, b, "supervisor", decision, reason, ip)

    def approve(
        self, conn: Connection, subject: Subject, build_id: UUID, decision: str,
        reason: str | None = None, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """اعتماد الإدارة: بعد كل المشرفين، ومن غير محرر ولا مشرف، وبسبب إن خرج التقرير عن الهدف."""
        self._human(subject)
        require(subject, "studio.approve", self._resource(subject, build_id))
        with tenant_scope(conn, subject.tenant_id):
            b = self._sealed(conn, subject, build_id, "studio.approve")
            if subject.user_id in {*b.editors, *b.supervisors}:
                raise StudioRejected("separation_of_duties",
                                     "معتمد الإدارة غير من حرر المسودة وغير مشرفيها")  # fmt: skip
            if decision == "approved":
                if self._waiting(conn, b):
                    raise StudioRejected("supervisors_pending", "موافقة المشرفين لم تكتمل")
                if not b.body["dry_run"]["within_targets"] and not reason:
                    raise StudioRejected("reason_required",
                                         "نسب التقرير خارج الهدف؛ اكتب سبب الاعتماد",
                                         "invalid")  # fmt: skip
            return self._decide(conn, subject, b, "management", decision, reason, ip)

    def awaiting(self, conn: Connection, subject: Subject) -> Awaiting:
        """الفرق المقدمة التي ينقصها قرار الفاعل (صندوق الاعتماد، T-211): مشرفاً لم يوافق بعد، أو
        إدارةً بعد كل المشرفين. ``own``: حررها أو أشرف عليها أو قدّم دراستها، فيقررها غيره."""
        out = Awaiting()
        with tenant_scope(conn, subject.tenant_id):
            self._contracts()
            for b in record.submitted(conn):
                waiting = self._waiting(conn, b)
                if not waiting and self._managed(conn, b):
                    continue  # تنتظر النشر لا الاعتماد
                role = "supervisor" if subject.user_id in waiting else "management"
                if role == "management" and waiting:
                    continue
                verdict = self._verdict(conn, subject, b, role)
                out.add(verdict, partial(_waiting_item, b, role))
        return out

    def _verdict(self, conn: Connection, subject: Subject, b: Build, role: str) -> Verdict:
        people = record.study_people(conn, subject.tenant_id, b.id)
        if role == "management":
            place = partial(self._resource, subject, b.id)
            found = Deciding(subject, "studio.approve").verdict(b.id, place, people)
            return "own" if found == "yes" and subject.user_id in {*b.editors, *b.supervisors} \
                else found  # fmt: skip
        try:
            self._supervises(conn, subject, b)
        except PermissionDenied:
            return "no"
        try:
            self._supervises(conn, subject, b, people)
        except PermissionDenied:
            return "own"
        return "yes"

    def deploy(
        self, conn: Connection, subject: Subject, build_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        """نشر الفرقة المعتمدة كلها في معاملة واحدة عبر السجل. رفض السجل يتراجع عنها كلها ويُدقَّق."""
        self._human(subject)
        for action in ("agent.register", "agent.manage"):
            require(subject, action, Resource("agent", subject.tenant_id))
        self._contracts()
        try:
            with tenant_scope(conn, subject.tenant_id):
                b = record.load(conn, build_id, for_update=True)
                if b.status != "submitted" or not self._managed(conn, b) or self._waiting(conn, b):
                    raise StudioRejected(
                        "not_approved", "النشر بعد موافقة المشرفين واعتماد الإدارة"
                    )
                expected = documents.seal(b.id, b.revision, b.body, _known(b.submitted_by))
                if b.seal != expected:
                    raise StudioRejected("seal_mismatch", "الخطة لا تطابق ختمها")
                self._spec_ready(conn, subject.tenant_id, b)
                agents = self._deploy_team(conn, subject, b, ip)
                now = self._clock()
                done = replace(b, status="deployed", deployed_by=subject.user_id, deployed_at=now,
                               updated_at=now, agent_ids=agents)  # fmt: skip
                shown = self._save(conn, subject, done, "studio.deployed",
                                   {"agents": sorted(agents.values()), "seal": b.seal},
                                   ip)  # fmt: skip
                deployed(conn, subject, b.id)
                return shown
        except AgentRejected as exc:
            with tenant_scope(conn, subject.tenant_id):
                self._audit(conn, subject, ip, "studio.deploy_rejected", build_id,
                            {"code": exc.code, "rule": exc.rule}, "denied")  # fmt: skip
            raise

    def _deploy_team(
        self, conn: Connection, subject: Subject, b: Build, ip: str | None
    ) -> dict[str, str]:
        team = self._blueprint(b.domain).domain.team
        prefix = "" if team is None else team.code_prefix
        used = [int(a.code.split("-", 1)[1]) for a in self.registry.list_agents(conn, subject)
                if a.code.startswith(f"{prefix}-")]  # fmt: skip
        number, out = max(used, default=0), {}
        for member in b.body["members"]:
            number += 1
            agent = self.registry.register(
                conn, subject, self._template(b, member, f"{prefix}-{number:03d}"), ip)  # fmt: skip
            self.registry.transition(conn, subject, agent.id, "deploy", ip)
            out[member["key"]] = str(agent.id)
        return out

    def _decide(
        self, conn: Connection, subject: Subject, b: Build, kind: str, decision: str,
        reason: str | None, ip: str | None,
    ) -> dict[str, Any]:  # fmt: skip
        if decision == "rejected" and not reason:
            raise StudioRejected("reason_required", "الرفض يحتاج سبباً", "invalid")
        if any(a.kind == kind and a.decided_by == subject.user_id
               for a in record.approvals(conn, b)):  # fmt: skip
            raise StudioRejected("already_decided", "سُجل قرارك على هذه المراجعة")
        if decision == "approved":
            self._spec_ready(conn, subject.tenant_id, b)
        now = self._clock()
        record.approve(conn, subject.tenant_id, b, kind, decision, reason, subject.user_id, now)
        if decision == "rejected":
            b = replace(b, status="rejected", updated_at=now)
        return self._save(conn, subject, b, f"studio.{decision}",
                          {"kind": kind, "revision": b.revision, "seal": b.seal}, ip,
                          write=decision == "rejected")  # fmt: skip

    def _sealed(self, conn: Connection, subject: Subject, build_id: UUID, action: str) -> Build:
        try:
            b = record.load(conn, build_id, for_update=True)
        except record.BuildNotFound:
            require(subject, action, self._resource(subject, build_id))
            raise
        people = record.study_people(conn, subject.tenant_id, b.id)
        if action == "studio.supervise":
            self._supervises(conn, subject, b, people)
        else:  # من طلب بناء دراسة أو أدخل أرقام أثرها لا يعتمده (Q-346)
            for person in people:
                require(subject, action, self._resource(subject, b.id), {"submitted_by": person})
        self._contracts()
        if b.status != "submitted":
            raise StudioRejected("not_submitted", "القرار على فرقة مختومة ومقدمة وحدها")
        return b

    def _supervises(
        self, conn: Connection, subject: Subject, b: Build, people: Sequence[UUID] = ()
    ) -> None:
        """يرفع ``PermissionDenied`` لمن ليس مشرف عضو أو لا يملك الصلاحية على وحدة كل عضو له."""
        mine = [m for m in b.body["members"] if m["supervisor_user_id"] == str(subject.user_id)]
        if not mine:
            require(subject, "studio.supervise", self._resource(subject, b.id))
            raise StudioRejected("not_supervisor", "لست مشرفاً على عضو في هذه الفرقة", "forbidden")
        for unit in {None if m["unit"] is None else m["unit"]["id"] for m in mine}:
            path = None if unit is None else unit_path(conn, UUID(unit))
            place = Resource("agent_build", subject.tenant_id, str(b.id), unit_path=path)
            require(subject, "studio.supervise", place)
            for person in people:
                require(subject, "studio.supervise", place, {"submitted_by": person})

    def _waiting(self, conn: Connection, b: Build) -> set[UUID]:
        agreed = {a.decided_by for a in record.approvals(conn, b)
                  if a.kind == "supervisor" and a.decision == "approved"}  # fmt: skip
        return b.supervisors - agreed

    @staticmethod
    def _managed(conn: Connection, b: Build) -> bool:
        return any(a.kind == "management" and a.decision == "approved"
                   for a in record.approvals(conn, b))  # fmt: skip


def _known(user: UUID | None) -> UUID:
    if user is None:  # pragma: no cover - قيد القاعدة يلزمه للمختوم
        raise StudioRejected("seal_mismatch", "ختم بلا صاحب")
    return user

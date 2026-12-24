"""ما بعد الحكم على الدراسة: طلب البناء، والإغلاق، وأرقام البحث والتطوير لكل وكيل (C24، T-209-cont؛
DS-09.R004، DS-09.R007، DS-09.R010؛ Q-346 البنود 3 و 4 و 7).

- ``request_build``: إنسان يطلب مسودة من دراسة مجتازة. المسودة وموافقاتها ونشرها في المصنع وحده.
- ``close``: سبب مكتوب، ولا يُحسب إسقاطاً ولا نجاحاً. ومسودة لم تُنشر من دراسة مغلقة لا تُقدَّم.
- ``figures``: اكتُشف، واقتُرح، ونُفّذ، وثبت أثره. والثابت من قيد معتمد محتسب في الدفتر يسمي الوكيل
  الجديد (C31)، لا من تقدير الدراسة. وما لا يُعرف ``None`` بسببه.

ما لا يقرؤه القارئ مباشرة لا يصله من هنا: معرّف المسودة لمن له ``studio.read``، ومعرّف الوكيل الجديد
لمن يقرأ دراساته.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from app.agents.api import load_agent
from app.engines.api import DecisionRecord
from app.identity.api import local_day
from app.maturity import rnd_record
from app.maturity.base import (
    LOCK,
    REJECTIONS,
    RND_ASSESS,
    RND_BUILD_EVENTS,
    RND_BUILD_REQUESTED,
    RND_CLOSED,
    RND_EVENTS,
    RND_READ,
    MaturityConflict,
    MaturityInvalid,
    agent_resource,
    only,
    permitted,
    require_wired,
    text_field,
    uuid_field,
)
from app.maturity.rnd import RndService
from app.maturity.rnd_record import Study
from app.measurement.api import agent_savings
from app.policy.api import Resource, Subject, authorize, require
from app.shared.tenancy import Connection, tenant_scope
from app.studio.api import (
    StudioRejected,
    StudioService,
    StudyBuild,
    StudyRequest,
    study_builds,
)

UNKNOWN = {
    "not_scanned": "لم يُجرَ رصد بعد",
    "too_few_records": "سجلات الوكيل لم تكفِ لقياس إشارة في أي رصد",
    "nothing_implemented": "لا مقترح نُفّذ بعد",
    "no_counted_entry": "لا قيد معتمداً محتسباً في الدفتر يسمي الوكيل الجديد بعد نشره",
    "not_readable": "قيد أو وكيل خارج ما تقرؤه",
}


class RndFactory(RndService):
    studio: StudioService | None = None
    """خدمة المصنع نفسها التي تخدم ``/studio``."""

    def request_build(
        self, conn: Connection, subject: Subject, study_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``change_ar`` ما يراه الطالب علاجاً للإشارة، و ``supervisor_user_id``. ولدراسة بلا خطة
        منشورة ``goal_ar`` و ``domain``. يعيد المسودة كما يعرضها المصنع."""
        try:
            if self.studio is None:
                raise MaturityConflict("studio_unavailable", "خدمة المصنع غير مهيأة")
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                s = self._permitted(conn, subject, RND_READ, study_id, lock=True)
                require(subject, "studio.design", Resource("agent_build", subject.tenant_id))
                require_wired(*RND_EVENTS, *RND_BUILD_EVENTS)
                only(body, "change_ar", "supervisor_user_id", "goal_ar", "domain")
                if s.status != "passed":
                    raise MaturityConflict("study_not_passed", "البناء لدراسة اجتاز أثرها الصافي")
                if study_builds(conn, [s.id]):
                    raise MaturityConflict("build_exists", "لهذه الدراسة مسودة في المصنع؛ أكملها")
                signal = self._record(conn, subject, s.decision_record_id)
                verdict = rnd_record.assessments(conn, s.id)[-1]
                built = self.studio.create_from_study(conn, subject, StudyRequest(
                    s.id, s.signal, text_field(body, "change_ar"), s.agent_id, s.unit_id,
                    past_records(signal), [
                        i for i in (s.decision_record_id, verdict.decision_record_id,
                                    verdict.reach_record_id) if i is not None],
                    None if body.get("goal_ar") is None else text_field(body, "goal_ar"),
                    None if body.get("domain") is None else text_field(body, "domain", 60),
                    None if body.get("supervisor_user_id") is None
                    else uuid_field(body, "supervisor_user_id"),
                ), ip)  # fmt: skip
                self._audit(conn, subject, ip, RND_BUILD_REQUESTED, ("rnd_study", s.id),
                            {"build_id": built["id"], "signal": s.signal})  # fmt: skip
                return built
        except StudioRejected as exc:
            refused: Exception = (
                MaturityInvalid(exc.code, exc.message) if exc.kind == "invalid"
                else MaturityConflict(exc.code, exc.message))  # fmt: skip
            self._refused(conn, subject, ip, "rnd_build", ("rnd_study", study_id), refused)
            raise refused from exc
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "rnd_build", ("rnd_study", study_id), exc)
            raise

    def close(
        self, conn: Connection, subject: Subject, study_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                s = self._permitted(conn, subject, RND_ASSESS, study_id, lock=True)
                require_wired(*RND_EVENTS, *RND_BUILD_EVENTS)
                only(body, "reason_ar")
                if s.status not in ("open", "passed"):
                    raise MaturityConflict("study_closed", "الدراسة منتهية: سقطت أو أُغلقت")
                rnd_record.close(conn, s.id, subject.user_id, self._clock(),
                                 text_field(body, "reason_ar"))  # fmt: skip
                self._audit(conn, subject, ip, RND_CLOSED, ("rnd_study", s.id),
                            {"signal": s.signal, "from_status": s.status})  # fmt: skip
                return self._view(conn, subject, self._found(conn, s.id))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "rnd_close", ("rnd_study", study_id), exc)
            raise

    # --- أرقام كل وكيل ---

    def figures(self, conn: Connection, subject: Subject, agent_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            permitted(conn, subject, RND_READ, agent_id)
            require_wired(*RND_EVENTS, *RND_BUILD_EVENTS)
            found = rnd_record.studies_of(conn, agent_id)
            builds = study_builds(conn, [s.id for s in found])
            raised = [b for b in builds.values() if b.raised]
            done = [b for b in raised if b.status == "deployed"]
            shown = _reads_builds(subject)
            known = None if found else rnd_record.scan_state(conn, agent_id)
            return {
                "agent_id": str(agent_id),
                "found": _figure(None if known else len(found), known,
                                 studies=[str(s.id) for s in found]),
                "by_status": _statuses(found),
                "proposed": self._built(raised, known, shown),
                "implemented": self._built(done, known, shown),
                "proven": self._proven(conn, subject, done),
                "builds_hidden": bool(raised) and not shown,
                "llm_assisted": False,
            }  # fmt: skip

    @staticmethod
    def _built(items: list[StudyBuild], known: str | None, shown: bool) -> dict[str, Any]:
        return _figure(None if known else len(items), known,
                       studies=[str(b.study_id) for b in items],
                       builds=[str(b.build_id) for b in items] if shown else [])  # fmt: skip

    def _proven(
        self, conn: Connection, subject: Subject, done: list[StudyBuild]
    ) -> dict[str, Any]:  # fmt: skip
        """حصة موجبة للوكيل الجديد من قيد معتمد محتسب تبدأ مدته من يوم نشره أو بعده. وقيد بلا وفر
        موجب يحسم
        أن الأثر لم يثبت، وغياب القيد لا يحسم شيئاً."""
        proven, undetermined, settled = [], [], 0
        entries: set[str] = set()
        today = local_day(conn, subject.tenant_id, self._clock())
        for b in done:
            reason, gained, seen = "no_counted_entry", False, False
            for agent_id in b.agent_ids:
                if b.deployed_at is None or not self._reads(conn, subject, agent_id):
                    reason = "not_readable"
                    continue
                first = local_day(conn, subject.tenant_id, b.deployed_at)
                savings = agent_savings(conn, subject, self.hub, agent_id, first, today)
                if savings is None:
                    reason = "not_readable"
                    continue
                seen = seen or bool(savings)
                good = {str(x.entry_id) for x in savings if x.hours > 0}
                gained, entries = gained or bool(good), entries | good
            if gained:
                proven.append(str(b.study_id))
            elif not seen or reason == "not_readable":
                undetermined.append({"study_id": str(b.study_id), "reason": reason,
                                     "reason_ar": UNKNOWN[reason]})  # fmt: skip
                continue
            settled += 1
        why = None if settled else undetermined[0]["reason"] if done else "nothing_implemented"
        return _figure(None if why else len(proven), why, studies=proven,
                       entries=sorted(entries), undetermined=undetermined)  # fmt: skip

    @staticmethod
    def _reads(conn: Connection, subject: Subject, agent_id: UUID) -> bool:
        resource = agent_resource(conn, subject, load_agent(conn, agent_id))
        return authorize(subject, RND_READ, resource).allowed

    def _view(self, conn: Connection, subject: Subject, s: Study) -> dict[str, Any]:
        built = study_builds(conn, [s.id]).get(s.id)
        shown = _reads_builds(subject)
        return super()._view(conn, subject, s) | {
            "closed": None if s.closed_at is None else {
                "reason_ar": s.closed_reason_ar, "closed_at": s.closed_at.isoformat(),
                "mine": s.closed_by == subject.user_id},
            "build": None if built is None else {
                "status": built.status, "id": str(built.build_id) if shown else None},
        }  # fmt: skip


def past_records(signal: DecisionRecord) -> dict[str, int]:
    """سجلات الوكيل نفسه أو وحدته من سجل الإشارة، بنوعها. سجلات القرين لا تدخل."""
    i = signal.inputs
    if signal.engine_id == "graph.bottleneck":
        return {"missing": len(i["missing"])}
    if signal.engine_id == "framework.change":
        return {"changed": len(signal.output["codes"])}
    if signal.engine_id == "peer.compare":
        seen, good, bad = i["agent"]["reviews"], "accepted", "rejected"
    else:
        seen = [*i["before"], *i["after"]]
        good, bad = (("accepted", "rejected") if i["metric"] == "rejection"
                     else ("completed", "stopped"))  # fmt: skip
    adverse = sum(o["adverse"] for o in seen)
    counts = {good: len(seen) - adverse, bad: adverse}
    return {k: n for k, n in counts.items() if n}


def _reads_builds(subject: Subject) -> bool:
    return authorize(subject, "studio.read", Resource("agent_build", subject.tenant_id)).allowed


def _statuses(found: list[Study]) -> dict[str, int]:
    return {k: sum(s.status == k for s in found) for k in ("open", "passed", "dropped", "closed")}


def _figure(value: int | None, reason: str | None, **records: Any) -> dict[str, Any]:
    return {"value": value, "reason": reason,
            "reason_ar": None if reason is None else UNKNOWN[reason], **records}  # fmt: skip

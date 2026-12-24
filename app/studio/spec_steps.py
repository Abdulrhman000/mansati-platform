"""مسودة المصنع من مسار تحويل معتمد (C25 الخطوة 4 ← C22 المسار 3؛ T-204؛ DS-04.R003، DS-04.R006،
DS-09.R001).

تدخل المسودة خط المصنع القائم كما تدخله غيرها: أسئلة السياسة، ثم فحوص المحمّل، ثم التشغيل الجاف، ثم
الختم وموافقة المشرف واعتماد الإدارة والنشر. لا طريق آخر من هنا إلى وكيل، ولا مقترح نموذج عليها.

- **النقص** (``missing``) يوقف التشغيل الجاف والتقديم (422 ``spec_incomplete``).
- **القِدم** (``stale``) يُحسب عند كل قراءة: استُبدل المسار، أو جُمّد خط أساس أحدث، أو تغيّر شاغل
  المشرف أو التصعيد. يوقف الاختبار والتقديم والموافقة والنشر (409 ``spec_stale``)، ويبقى الرفض."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from psycopg.errors import UniqueViolation

from app.engines.api import EngineHub
from app.identity.api import local_day
from app.policy.api import Subject
from app.shared.tenancy import Connection, tenant_scope
from app.studio import documents, plan, spec
from app.studio.base import StudioBase, StudioRejected
from app.studio.blueprints import Blueprint
from app.studio.record import Build, BuildNotFound
from app.studio.study_steps import SOURCE as STUDY
from app.zero_bureaucracy.api import ProcedureNotFound, ZbConflict, handoff, read_handoff


class SpecSteps(StudioBase):
    hub: EngineHub

    def create_from_spec(
        self, conn: Connection, subject: Subject, decision_id: UUID, domain: str,
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """قرار فرز سارٍ ← مسودة. المجال يختاره الإنسان: لا مصدر مسجل له."""
        self._design(subject)
        self._spec_contracts()
        blueprint = self._blueprint(domain)
        try:
            with tenant_scope(conn, subject.tenant_id):
                body = self._filled(conn, subject, decision_id, blueprint, {})
                body |= {"framework": None, "facts": [], "deferred": []}
                return self._create(conn, subject, spec.SOURCE, blueprint, body, None, None, ip)
        except UniqueViolation as exc:  # قيد 0060: مسودة واحدة لكل قرار، ولو من طلبين معاً
            raise StudioRejected("spec_exists", "لهذا القرار مسودة في المصنع؛ أكملها هي") from exc

    def _filled(
        self, conn: Connection, subject: Subject, decision_id: UUID, blueprint: Blueprint,
        entered: Mapping[str, Any],
    ) -> dict[str, Any]:  # fmt: skip
        """الهدف والمواصفة والعضو من المصادر كما هي الآن. العضو بعد اكتمال مشرفه ومهاراته."""
        try:
            place, facts = read_handoff(conn, subject, decision_id, self.hub)
        except ProcedureNotFound as exc:
            raise BuildNotFound(str(exc)) from exc
        except ZbConflict as exc:
            raise StudioRejected(exc.code, exc.message) from exc
        day = local_day(conn, subject.tenant_id, self._clock())
        filled = spec.fields(conn, place, facts, entered, day)
        head = {"decision_id": str(decision_id),
                "decision_record_id": str(place.decision_record_id),
                "procedure_id": str(place.procedure_id),
                "baseline_version": place.procedure["version"],
                "step_no": place.step["step_no"]}  # fmt: skip
        supervisor, unit = spec.supervisor_of(conn, filled, day), spec.unit_of(conn, place)
        skills, team = entered.get("skills", {}).get("items", []), blueprint.domain.team
        goal, members = place.step["title_ar"], []
        if supervisor is not None and unit is not None and skills and team is not None:
            members = [{**plan.handoff_member(team, goal, skills, unit),
                        "supervisor_user_id": str(supervisor)}]  # fmt: skip
        return {"goal_ar": goal, "members": members,
                "spec": {**head, "fields": filled, "entered": dict(entered)}}  # fmt: skip

    def _respec(
        self, conn: Connection, subject: Subject, b: Build,
        given: Mapping[str, Any] | None, members: Sequence[Mapping[str, Any]],
    ) -> tuple[Blueprint, dict[str, Any]]:  # fmt: skip
        """يعيد ملء المسودة من مصادرها عند كل تعديل، ومعه ما كتبه المحرر الآن."""
        given = dict(given or {})
        if b.source != spec.SOURCE:
            if given:
                raise StudioRejected("not_a_spec", "حقول المواصفة لمسودة من مسار تحويل", "invalid")
            return self._blueprint(b.domain), dict(b.body)
        self._spec_contracts()
        if members:
            raise StudioRejected("spec_member", "عضو هذه المسودة من مواصفتها؛ عدّل حقول المواصفة",
                                 "invalid")  # fmt: skip
        domain = given.pop("domain", b.domain)
        blueprint, entered = self._blueprint(domain), dict(b.body["spec"]["entered"])
        now = documents.stamp(self._clock())
        for key, items in given.items():
            entered.pop(key, None)
            if items:
                entered[key] = {"items": list(items), "by": str(subject.user_id), "at": now}
        body = {**b.body, **self._filled(conn, subject, UUID(b.body["spec"]["decision_id"]),
                                         blueprint, entered)}  # fmt: skip
        held = [k for k in given if body["spec"]["fields"][k]["state"] == "recorded"]
        if held:
            raise StudioRejected("spec_field_recorded", "لهذا الحقل مصدر مسجل؛ صحّحه في مصدره",
                                 "invalid", fields=held)  # fmt: skip
        if domain != b.domain:  # أسئلة مجال آخر: لا تُحمل إجابة إلى سؤال غير سؤالها
            body |= {"answers": {}, "decisions": {}, "open_cases": [], "subtasks": None}
        return blueprint, body

    def _spec_view(self, conn: Connection, tenant_id: UUID, b: Build) -> dict[str, Any] | None:
        """المواصفة كما حُفظت، وحالتها الآن."""
        if b.source != spec.SOURCE:
            return None
        saved, reasons = b.body["spec"], []
        try:
            place = handoff(conn, tenant_id, UUID(saved["decision_id"]))
            if b.status != "deployed":  # بعد النشر يحكم سجل الوكلاء مشرف الوكيل
                now = spec.positions(conn, place, local_day(conn, tenant_id, self._clock()))
                was = saved["fields"]
                if any(now[k]["position"] != was[k]["position"] for k in spec.POSITIONS):
                    reasons.append(spec.CHANGED)
        except ZbConflict as exc:
            reasons.append({"code": exc.code, "message_ar": exc.message})
        return {**{k: v for k, v in saved.items() if k != "entered"},
                "status": "stale" if reasons else "current", "stale_reasons": reasons,
                "missing": spec.missing(saved["fields"])}  # fmt: skip

    def _spec_ready(self, conn: Connection, tenant_id: UUID, b: Build) -> None:
        """شرط المصدر، لمسودة المسار ولمسودة الدراسة."""
        if b.source == STUDY:
            self._study_ready(conn, tenant_id, b)
        now = self._spec_view(conn, tenant_id, b)
        if now is None:
            return
        if now["stale_reasons"]:
            text = "؛ ".join(r["message_ar"] for r in now["stale_reasons"])
            raise StudioRejected("spec_stale", text, reasons=now["stale_reasons"])
        if now["missing"]:
            names = "، ".join(spec.TITLES[k] for k in now["missing"])
            raise StudioRejected("spec_incomplete", f"حقول المواصفة الناقصة: {names}", "invalid",
                                 missing=now["missing"])  # fmt: skip

    @staticmethod
    def _spec_contracts() -> None:
        if not documents.spec_wired():
            raise StudioRejected("contract_pending", "عقد مواصفة الوكيل لم يُضم بعد")

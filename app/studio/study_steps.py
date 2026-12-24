"""مسودة المصنع من دراسة بحث وتطوير مجتازة (C24 ← C22، T-209-cont؛ DS-09.R004، DS-09.R010).

تدخل المسودة خط المصنع نفسه: أسئلة، ففحوص، فتشغيل جاف، فختم، فموافقة المشرف، فاعتماد الإدارة، فنشر.
لا طريق آخر، ولا تعديل لوكيل قائم: الناتج وكيل جديد، والقائم يبقى حتى يقرر فيه إنسان.

- **التغيير يكتبه إنسان.** المسودة نسخة من خطة الوكيل المنشورة. تغيّر الإطار وحده له ترجمة حتمية:
  النسخة الجديدة ومعاييرها. وما سواه (انحراف، أو قرين أفضل، أو نقص بيان) لا يقول أي تغيير يعالجه،
  فالتقديم يتوقف حتى يغيّر المحرر قاعدة أو مهارة (409 ``no_change``).
- **السجلات السابقة** حالات ``historical`` في التشغيل الجاف: ما قُبل يُعرض على المراجع، وما رُفض أو
  توقف أو نقص أو تغيّر ينتظر قرار إنسان. تصنيف لسجلات محفوظة، لا إعادة تشغيل للوكيل عليها.
- **فصل المهام** (Q-346 البند 3): من طلب البناء ومن أدخل أرقام الأثر لا يوافقان ولا يعتمدان.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from psycopg.errors import UniqueViolation

from app.agents.api import load_agent
from app.organization.api import unit_place
from app.policy.api import Subject
from app.shared.tenancy import Connection, tenant_scope
from app.studio import documents, plan, record
from app.studio.base import StudioBase, StudioRejected
from app.studio.record import Build

SOURCE = "rnd_study"
PAST = {
    "accepted": ("مقترحات سابقة للوكيل قُبلت", True),
    "rejected": ("مقترحات سابقة للوكيل رُفضت", False),
    "completed": ("تشغيلات سابقة للوكيل اكتملت", True),
    "stopped": ("تشغيلات سابقة للوكيل توقفت", False),
    "missing": ("بيانات ناقصة في الوحدة", False),
    "changed": ("بنود تغيّرت في معايير الوكيل", False),
}
"""نوع السجل السابق: عنوان حالته، وهل حُسمت بما جرى فيها فلا تنتظر قراراً."""


@dataclass(frozen=True)
class StudyRequest:
    """ما يسلّمه سياق النضج عن دراسة قرأها بصلاحية الطالب. ``past``: عدد السجلات لكل نوع."""

    study_id: UUID
    signal: str
    change_ar: str
    agent_id: UUID | None
    unit_id: UUID | None
    past: Mapping[str, int]
    decision_record_ids: Sequence[UUID]
    goal_ar: str | None = None
    domain: str | None = None
    supervisor_id: UUID | None = None


def past_cases(b: Build) -> dict[str, tuple[str, bool]]:
    """حالات السجلات السابقة: معرّف الحالة ← عنوانها بعدد سجلاتها، وهل حُسمت."""
    past = b.body["study"]["past"] if b.source == SOURCE else {}
    return {f"history_{k}": (f"{PAST[k][0]} ({n})", PAST[k][1]) for k, n in sorted(past.items())}


def rules(body: Mapping[str, Any], member: Mapping[str, Any]) -> dict[str, Any]:
    """قواعد الوكيل التي يُقاس بها التغيير. الاسم والمشرف والإطار ليست تغييراً يعالج الإشارة."""
    return {
        "skills": sorted(member["skills"]), "goal_ar": member["goal_ar"],
        "references": member["references"], "answers": body["answers"],
        "overlay": body["overlay"], "subtasks": body["subtasks"],
        "stops": sorted(k for k, v in body["decisions"].items() if v == "stop"),
    }  # fmt: skip


class StudySteps(StudioBase):
    def create_from_study(
        self, conn: Connection, subject: Subject, r: StudyRequest, ip: str | None = None
    ) -> dict[str, Any]:
        """المستدعي قرأ الدراسة بصلاحيتها. وما له خطة منشورة يُنسخ، وغيره يكتب إنسان هدفه ومجاله."""
        self._design(subject)
        if not documents.study_wired():
            raise StudioRejected("contract_pending", "عقد مسودة الدراسة لم يُضم بعد")
        with tenant_scope(conn, subject.tenant_id):
            held = None if r.agent_id is None else record.plan_of(conn, r.agent_id)
        if held is None:
            domain, body, supervisor = self._written(conn, subject, r)
        else:
            domain, body, supervisor = self._copied(conn, subject, r, *held)
        body["study"] |= {
            "study_id": str(r.study_id), "signal": r.signal, "change_ar": r.change_ar,
            "from_agent_id": None if r.agent_id is None else str(r.agent_id),
            "decision_record_ids": [str(i) for i in r.decision_record_ids], "past": dict(r.past),
        }  # fmt: skip
        try:
            return self._create(conn, subject, SOURCE, self._blueprint(domain), body,
                                body.pop("subtasks", None), supervisor, ip)  # fmt: skip
        except UniqueViolation as exc:  # قيد 0070، ولو من طلبين معاً
            raise StudioRejected("build_exists", "لهذه الدراسة مسودة في المصنع؛ أكملها") from exc

    def _written(
        self, conn: Connection, subject: Subject, r: StudyRequest
    ) -> tuple[str, dict[str, Any], UUID]:
        """دراسة وحدة، أو وكيل لم ينشره المصنع: لا قالب يُنسخ."""
        if r.goal_ar is None or r.domain is None or r.supervisor_id is None:
            raise StudioRejected("goal_needed", "لا خطة منشورة تُنسخ: اكتب الهدف والمجال والمشرف",
                                 "invalid")  # fmt: skip
        members = plan.goal_team(self._blueprint(r.domain), r.goal_ar)
        with tenant_scope(conn, subject.tenant_id):
            place = None if r.unit_id is None else unit_place(conn, r.unit_id)
        unit = None if place is None else {
            "id": str(place.id), "code": place.code, "name_ar": place.name_ar}  # fmt: skip
        body = {"goal_ar": r.goal_ar, "framework": None, "facts": [], "deferred": [],
                "members": [_invoked({**m, "unit": unit}) for m in members],
                "study": {"baseline": None}}  # fmt: skip
        return r.domain, body, r.supervisor_id

    def _copied(
        self, conn: Connection, subject: Subject, r: StudyRequest, domain: str,
        old: Mapping[str, Any], member: Mapping[str, Any],
    ) -> tuple[str, dict[str, Any], UUID]:  # fmt: skip
        if r.goal_ar is not None or r.domain is not None:
            raise StudioRejected("goal_recorded", "هدف الوكيل ومجاله من خطته المنشورة؛ عدّلهما في "
                                 "المسودة", "invalid")  # fmt: skip
        blueprint = self._blueprint(domain)
        copy, framework = _invoked(member), old["framework"]
        facts: list[dict[str, Any]] = []
        if framework is not None:
            framework, facts, copy = self._current(conn, subject, framework, copy)
        answers = {
            k: v
            for k, v in old["answers"].items()
            if (q := blueprint.question(k)) is not None and q.option(v) is not None
        }
        body = {
            "goal_ar": old["goal_ar"], "framework": framework, "facts": facts, "deferred": [],
            "members": [copy], "answers": answers, "overlay": old["overlay"],
            "subtasks": old["subtasks"], "study": {},
        }  # fmt: skip
        body["study"] = {"baseline": rules({**body, "decisions": old["decisions"]}, copy),
                         **_path(old)}  # fmt: skip
        with tenant_scope(conn, subject.tenant_id):
            now = load_agent(conn, _agent(r)).supervisor_user_id
        return domain, body, r.supervisor_id or now

    def _current(
        self, conn: Connection, subject: Subject, framework: Mapping[str, Any],
        member: dict[str, Any],
    ) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:  # fmt: skip
        """الترجمة الحتمية لتغيّر الإطار: نسخته السارية، ومعايير العضو الباقية فيها، وحقائقها من آخر
        تشغيل فجوات عليها."""
        framework_id = UUID(framework["framework_id"])
        view, now = self._gap_view(conn, subject, framework_id)
        known = {c["code"] for c in view["coverage"]["criteria"]}
        kept = [c for c in member["criterion_codes"] if c in known]
        if member["criterion_codes"] and not kept:
            raise StudioRejected("criteria_removed", "معايير هذا الوكيل حُذفت من النسخة الجديدة؛ لا "
                                 "بديل له يُبنى، فأغلق الدراسة بسببها")  # fmt: skip
        copy = {**member, "criterion_codes": kept}
        facts = [f for f in self._facts(view, [copy]) if not kept or f["code"] in kept]
        return now, facts, copy

    def _gap_view(
        self, conn: Connection, subject: Subject, framework_id: UUID
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        raise NotImplementedError

    @staticmethod
    def _facts(
        view: Mapping[str, Any], members: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        raise NotImplementedError

    # --- الشروط ---

    def _study_ready(self, conn: Connection, tenant_id: UUID, b: Build) -> None:
        saved = b.body["study"]
        if not record.study_passed(conn, tenant_id, UUID(saved["study_id"])):
            raise StudioRejected("study_closed", "أُغلقت الدراسة التي طُلبت منها هذه المسودة")
        decision = saved.get("decision_id")
        if decision is not None and not record.handoff_effective(conn, tenant_id, UUID(decision)):
            raise StudioRejected("spec_stale", "استُبدل المسار الذي بُني عليه الوكيل، أو قدُم")

    def _study_submittable(self, conn: Connection, tenant_id: UUID, b: Build) -> None:
        """قبل الختم: تغيير فعلي، وسجل سابق في التشغيل الجاف، ومشرف يستطيع أن يوافق."""
        if b.source != SOURCE:
            return
        saved = b.body["study"]
        if saved["signal"] != "framework_change" and saved["baseline"] == rules(
            b.body, b.body["members"][0]
        ):
            raise StudioRejected("no_change", "المسودة مطابقة لقواعد الوكيل القائم؛ عدّل ما يعالج "
                                 "الإشارة قبل التقديم")  # fmt: skip
        if not any(c["source"] == "historical" for c in b.body["dry_run"]["cases"]):
            raise StudioRejected("no_history", "لا سجل سابقاً في التشغيل الجاف؛ أعد تشغيله")
        if b.supervisors & set(record.study_people(conn, tenant_id, b.id)):
            raise StudioRejected("separation_of_duties", "المشرف طلب هذا البناء أو أدخل أرقام "
                                 "أثره؛ اختر مشرفاً غيره")  # fmt: skip

    def _study_view(self, conn: Connection, tenant_id: UUID, b: Build) -> dict[str, Any] | None:
        """رابط الدراسة بمعرّفاتها. بلا رقم من أثرها ولا قرين: يقرؤها من له قراءة الدراسة."""
        if b.source != SOURCE:
            return None
        saved = b.body["study"]
        keys = ("study_id", "signal", "change_ar", "from_agent_id", "decision_record_ids")
        passed = record.study_passed(conn, tenant_id, UUID(saved["study_id"]))
        return {**{k: saved[k] for k in keys}, "past": dict(saved["past"]),
                "status": "current" if passed else "closed"}  # fmt: skip


def _agent(r: StudyRequest) -> UUID:
    if r.agent_id is None:  # pragma: no cover - النسخ لدراسة وكيل
        raise StudioRejected("goal_needed", "لا وكيل في هذه الدراسة", "invalid")
    return r.agent_id


def _path(old: Mapping[str, Any]) -> dict[str, Any]:
    """الإجراء وقرار تحويله الذي بُني الوكيل عليه: بهما تُنسب إليه وفوره ويُنبَّه مشرفه إن زال."""
    source = old.get("spec") or old.get("study") or {}
    return {k: source[k] for k in ("procedure_id", "decision_id") if source.get(k) is not None}


def _invoked(member: Mapping[str, Any]) -> dict[str, Any]:
    kept = {k: v for k, v in member.items() if k != "supervisor_user_id"}
    return kept | {"invocation_reason": {"code": SOURCE, "text_ar": plan.REASONS[SOURCE],
                                         "gap_ids": []}}  # fmt: skip

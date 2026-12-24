"""خدمة الفرز (C25 الخطوتان 2 و 3، T-202؛ DS-04.R003 إلى DS-04.R006، T-200 ZB-2 و ZB-3).

- **القواعد** (``save_rules`` و ``approve_rules``): بلا محتوى تُحمَّل نسخة المنصة مسودة. لا فرز بنسخة
  لم يعتمدها إنسان غير من حررها.
- **الفرز** (``triage``): آخر خط أساس مجمّد، وما سجله المحلل عن كل خطوة، عبر ``triage.ladder``.
  النتيجة سجل قرار، ومسار مقترح لكل خطوة حُسم مسارها. ما نقصه مدخل يظهر بنقصه ولا يصير قراراً.
- **القرار** (``decide``): لا يسري مسار قبل أن يعتمده غير من فرز. الحذف والدمج يلزمهما صاحب A الحالي
  لخطوة الدليل بنفسه: ربط معتمد بين حسابه والوظيفة يغطي يوم القرار (T-202-cont)، ومعه مرجع
  موافقته المكتوبة. وظيفة شاغرة أو حساب آخر ← رفض. لا تفويض في المنصة، فلا ينوب عنه أحد.
- **إعادة الفرز** تحل محل ما قبلها: اعتمادات الفرز السابق لا تسري بعدها [افتراض].
- **الترتيب** (``rank``): الإجراءات كلها عبر ``triage.mcda``، بمنحة المستأجر. إجراء لم يُفرز، أو فُرز
  بقواعد أو بخط أساس أقدم من الحالي، يظهر غير مرتب.

``effective_paths`` منفذ T-204 و T-205: المعتمد في آخر فرز وحده.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import datetime
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.engines.api import (
    DecisionRecord,
    EngineBudgetExceeded,
    EngineHub,
    Facts,
    RuleSet,
    v1_hub,
)
from app.identity.api import local_day
from app.organization.api import SopOutline, holder_on, step_accountable
from app.policy.api import Awaiting, Deciding, Resource, Subject, require
from app.shared.tenancy import Connection, tenant_scope
from app.zero_bureaucracy import record
from app.zero_bureaucracy import triage_record as store
from app.zero_bureaucracy.base import (
    READ,
    REJECTIONS,
    RESOURCE,
    Audited,
    ProcedureNotFound,
    ZbConflict,
    ZbInvalid,
    find,
    require_wired,
    resource_of,
    utcnow,
)
from app.zero_bureaucracy.content import UNSPECIFIED, VOLUME
from app.zero_bureaucracy.document import json_digest
from app.zero_bureaucracy.hooks import path_changed
from app.zero_bureaucracy.triage_record import Decision, Run, StoredRules
from app.zero_bureaucracy.view import frozen_baseline, text_or_none

PLATFORM_RULES = (
    Path(__file__).resolve().parents[2] / "config" / "zero_bureaucracy" / "ruleset-v2.json"
)
"""نسخة المنصة الحالية، من ملف المالك (T-203). ``ruleset-v1.json`` باقية كما هي: من حفظها قبل v2
يحمل محتواها في نسخته، وسجلات فرزه تُعاد منه."""
RUN, DECIDE = "zb.triage.run", "zb.decision.approve"
RULES_MANAGE, RULES_APPROVE = "zb.ruleset.manage", "zb.ruleset.approve"
RULES_SAVED, RULES_APPROVED = "zb.ruleset_saved", "zb.ruleset_approved"
TRIAGED, RANKED = "zb.triaged", "zb.portfolio_ranked"
APPROVED, REFUSED = "zb.decision_approved", "zb.decision_rejected"
EVENTS = (RULES_SAVED, RULES_APPROVED, TRIAGED, RANKED, APPROVED, REFUSED)
LADDER, MCDA = "triage.ladder", "triage.mcda"
NEEDS_ACCOUNTABLE = frozenset({"eliminate", "merge"})


def effective_paths(conn: Connection, procedure_id: UUID) -> list[dict[str, Any]]:
    """**منفذ T-204 و T-205:** المسارات المعتمدة في آخر فرز للإجراء. المقترح والمرفوض لا يخرجان.
    ``conn`` داخل ``tenant_scope``، والسياق المستدعي يصرّح للمستخدم."""
    run = store.latest_runs(conn, procedure_id).get(procedure_id)
    if run is None:
        return []
    return [
        {"decision_id": str(d.id), "step_no": d.step_no, "path": d.path,
         "baseline_version": run.version, "decision_record_id": str(run.decision_record_id),
         "decided_at": None if d.decided_at is None else d.decided_at.isoformat()}
        for d in store.decisions(conn, run.id) if d.status == "approved"
    ]  # fmt: skip


class TriageService(Audited):
    def __init__(
        self, max_reported_errors: int, hub: EngineHub | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:  # fmt: skip
        self._limit, self._clock = max_reported_errors, clock
        self.hub = hub or v1_hub(clock=clock)

    # --- القواعد ---

    def rules(
        self, conn: Connection, subject: Subject, version: int | None = None
    ) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require(subject, READ, Resource(RESOURCE, subject.tenant_id))
            require_wired(*EVENTS)
            return rules_view(store.rulesets(conn), version)

    def save_rules(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """مسودة القواعد كاملة. بلا ``content``: نسخة المنصة. ``base_sha256`` بصمة ما قُرئ."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                require(subject, RULES_MANAGE, Resource(RESOURCE, subject.tenant_id))
                require_wired(*EVENTS)
                given = body.get("content")
                if given is None:
                    given = platform_rules()
                content = self._parsed(RuleSet, given, "content").model_dump(mode="json")
                latest = base_rules(conn, body.get("base_sha256"))
                sha256 = json_digest(content)
                based_on = None if latest is None else latest.platform_version
                if body.get("content") is None:
                    based_on = platform_version()
                number = store.save_rules(conn, subject.tenant_id, subject.user_id, self._clock(),
                                          latest, content, sha256, based_on)  # fmt: skip
                self._audit(conn, subject, ip, RULES_SAVED, None,
                            {"version": number, "content_sha256": sha256})  # fmt: skip
                return rules_view(store.rulesets(conn), number)
        except REJECTIONS as exc:
            self._rejected(conn, subject, ip, "ruleset_save", None, exc)
            raise

    def approve_rules(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """يعتمد المسودة التي قرأها: ``version`` و ``content_sha256``. ليس من محرريها.

        ``import_no``، إن أُرسل، رقم استيراد الملف الذي قرأ حسابه: ملف آخر بالقيم نفسها حسابه غيره.
        """
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                history = store.rulesets(conn)
                latest = history[-1] if history else None
                mine = latest is not None and subject.user_id in latest.editors
                require(subject, RULES_APPROVE, Resource(RESOURCE, subject.tenant_id),
                        {"submitted_by": subject.user_id} if mine else {})  # fmt: skip
                require_wired(*EVENTS)
                if latest is None or latest.approved or (
                    body.get("version"), body.get("content_sha256")
                ) != (latest.version, latest.content_sha256) or (
                    "import_no" in body and body["import_no"] != _import_no(conn, latest.version)
                ):  # fmt: skip
                    raise ZbConflict("draft_changed", "هذه ليست مسودة القواعد الحالية؛ اقرأها ثم "
                                     "اعتمدها")  # fmt: skip
                store.approve_rules(conn, latest.id, subject.user_id, self._clock())
                self._audit(conn, subject, ip, RULES_APPROVED, None,
                            {"version": latest.version,
                             "content_sha256": latest.content_sha256})  # fmt: skip
                return rules_view(store.rulesets(conn), latest.version)
        except REJECTIONS as exc:
            self._rejected(conn, subject, ip, "ruleset_approve", None, exc)
            raise

    # --- الفرز ---

    def triage(
        self, conn: Connection, subject: Subject, procedure_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """يفرز آخر نسخة مجمّدة: ``version`` كما قُرئت، و ``steps`` بما سجله المحلل لكل خطوة."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                row, sop = find(conn, procedure_id)
                require(subject, RUN, resource_of(conn, subject, row, sop))
                require_wired(*EVENTS)
                baseline = frozen_baseline(conn, subject.tenant_id, procedure_id)
                if row is None:
                    raise ProcedureNotFound("لا إجراء بهذا المعرّف")
                if baseline is None or body.get("version") != baseline["version"]:
                    raise ZbConflict("not_the_baseline", "الفرز على آخر خط أساس مجمّد وحده؛ جمّد "
                                     "المسودة، أو أرسل رقم آخر نسخة مجمّدة")  # fmt: skip
                facts = self._facts(body, {s["step_no"] for s in baseline["steps"]})
                rules = _current_rules(conn)
                old = store.latest_runs(conn, procedure_id).get(procedure_id)
                made = self._run(conn, subject, LADDER, {
                    "ruleset": rules.content, "annual_volume": _figure(baseline[VOLUME]),
                    "steps": [_step(s, facts.get(s["step_no"])) for s in baseline["steps"]],
                }, None if old is None else old.decision_record_id)  # fmt: skip
                paths = {s["step_no"]: s["path"] for s in made.output["steps"] if s["path"]}
                history = record.versions(conn, [procedure_id])[procedure_id]
                version = next(v for v in history if v.version == baseline["version"])
                store.insert_run(
                    conn, subject.tenant_id, subject.user_id, self._clock(), version.id,
                    procedure_id, rules.id, made.id, made.output["measures"],
                    1 if old is None else old.run_no + 1, paths,
                )  # fmt: skip
                outcomes = [s["outcome"] for s in made.output["steps"]]
                self._audit(conn, subject, ip, TRIAGED, procedure_id, {
                    "version": version.version, "ruleset_version": rules.version,
                    "decision_record_id": str(made.id), "steps": len(outcomes),
                    "proposed": len(paths), "missing": outcomes.count("missing"),
                })  # fmt: skip
                path_changed(conn, subject, procedure_id)
                return self._view(conn, subject, procedure_id)
        except REJECTIONS as exc:
            self._rejected(conn, subject, ip, "triage", procedure_id, exc)
            raise

    def latest(self, conn: Connection, subject: Subject, procedure_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            row, sop = find(conn, procedure_id)
            require(subject, READ, resource_of(conn, subject, row, sop))
            require_wired(*EVENTS)
            return self._view(conn, subject, procedure_id)

    # --- قرار الإنسان ---

    def approve(
        self, conn: Connection, subject: Subject, decision_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        return self._decide(conn, subject, decision_id, body, ip, approve=True)

    def reject(
        self, conn: Connection, subject: Subject, decision_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        return self._decide(conn, subject, decision_id, body, ip, approve=False)

    def _decide(
        self, conn: Connection, subject: Subject, decision_id: UUID, body: Mapping[str, Any],
        ip: str | None, *, approve: bool,
    ) -> dict[str, Any]:  # fmt: skip
        procedure_id: UUID | None = None
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                found = store.decision(conn, decision_id)
                procedure_id = None if found is None else found[1].procedure_id
                row, sop = (None, None) if procedure_id is None else find(conn, procedure_id)
                require(subject, DECIDE, resource_of(conn, subject, row, sop),
                        {} if found is None else {"submitted_by": found[1].run_by})  # fmt: skip
                require_wired(*EVENTS)
                if found is None:
                    raise ProcedureNotFound("لا قرار بهذا المعرّف")
                decision, run = found
                self._decidable(conn, subject, decision, run, body)
                note = self._note(body)
                position, link, now = None, None, self._clock()
                if approve and decision.path in NEEDS_ACCOUNTABLE:
                    position = _accountable(conn, subject, decision, run, sop, body)
                    link = _held_by(conn, subject, position, now)
                    _cited(conn, run, note)
                elif not approve and note is None:
                    raise self._invalid("note_ar", "required", "سبب الرفض إلزامي")
                store.decide(conn, decision.id, "approved" if approve else "rejected",
                             subject.user_id, now, position, link, note)  # fmt: skip
                self._audit(
                    conn, subject, ip, APPROVED if approve else REFUSED, run.procedure_id,
                    {"decision_id": str(decision.id), "step_no": decision.step_no,
                     "path": decision.path, "decision_record_id": str(run.decision_record_id),
                     "accountable_position_id": text_or_none(position),
                     "accountable_link_id": text_or_none(link)},
                )  # fmt: skip
                return self._view(conn, subject, run.procedure_id)
        except REJECTIONS as exc:
            name = "decision_approve" if approve else "decision_reject"
            self._rejected(conn, subject, ip, name, procedure_id, exc)
            raise

    def awaiting(self, conn: Connection, subject: Subject) -> dict[str, Awaiting]:
        """مسارات آخر فرز على آخر خط أساس، ومسودة القواعد (صندوق الاعتماد، T-211-cont)."""
        steps, rules, deciding = Awaiting(), Awaiting(), Deciding(subject, DECIDE)
        with tenant_scope(conn, subject.tenant_id):
            require_wired(*EVENTS)
            latest = next(iter(reversed(store.rulesets(conn))), None)
            if latest is not None and not latest.approved:
                place = partial(Resource, RESOURCE, subject.tenant_id)
                rules.add(Deciding(subject, RULES_APPROVE).verdict(RESOURCE, place, latest.editors),
                          partial(_rules_waiting, latest))  # fmt: skip
            for procedure_id, run in store.latest_runs(conn).items():
                pending = [d for d in store.decisions(conn, run.id) if d.status == "pending"]
                baseline = frozen_baseline(conn, subject.tenant_id, procedure_id)
                if not pending or baseline is None or baseline["version"] != run.version:
                    continue
                row, sop = find(conn, procedure_id)
                verdict = deciding.verdict(
                    procedure_id, partial(resource_of, conn, subject, row, sop), [run.run_by]
                )
                for d in pending:
                    steps.add(verdict, partial(self._step_waiting, conn, subject, d, run, sop,
                                               baseline))  # fmt: skip
        return {"decisions": steps, "rulesets": rules}

    def _step_waiting(
        self, conn: Connection, subject: Subject, d: Decision, run: Run, sop: SopOutline | None,
        baseline: Mapping[str, Any],
    ) -> dict[str, Any]:  # fmt: skip
        """``approval_blocked_ar``: ما يمنع الفاعل من اعتماد الحذف أو الدمج الآن، وله الرفض."""
        step = next(s["title_ar"] for s in baseline["steps"] if s["step_no"] == d.step_no)
        position, blocked, least = None, None, None
        if d.path in NEEDS_ACCOUNTABLE:
            try:
                position = _accountable_of(conn, subject, d, run, sop)
                _held_by(conn, subject, position, self._clock())
            except ZbConflict as exc:
                blocked = exc.message
            least = _reference_chars(conn, run)
            if least is None and blocked is None:
                blocked = "طول مرجع الموافقة غير محدد في قواعد الفرز"
        return {"id": str(d.id), "since": run.run_at.isoformat(), "path": d.path,
                "title_ar": f"{baseline['title_ar']}، الخطوة {d.step_no}: {step}",
                "accountable_position_id": text_or_none(position),
                "reference_chars": None if least is None else int(Decimal(least)),
                "approval_blocked_ar": blocked}  # fmt: skip

    @staticmethod
    def _decidable(
        conn: Connection, subject: Subject, decision: Decision, run: Run, body: Mapping[str, Any]
    ) -> None:
        newest = store.latest_runs(conn, run.procedure_id)[run.procedure_id]
        baseline = frozen_baseline(conn, subject.tenant_id, run.procedure_id)
        if newest.id != run.id or baseline is None or baseline["version"] != run.version:
            raise ZbConflict("superseded", "أُعيد الفرز أو جُمّد خط أساس أحدث؛ احكم على الأحدث")
        if decision.status != "pending":
            raise ZbConflict("already_decided", "حُسم هذا القرار من قبل")
        if body.get("path") != decision.path:
            raise ZbConflict("not_the_proposal", "المسار المرسل ليس المسار المقترح لهذه الخطوة")

    # --- الترتيب ---

    def rank(self, conn: Connection, subject: Subject, ip: str | None = None) -> dict[str, Any]:
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                require(subject, RUN, Resource(RESOURCE, subject.tenant_id))
                require_wired(*EVENTS)
                rules, old = _current_rules(conn), store.latest_ranking(conn)
                made = self._run(conn, subject, MCDA, {
                    "criteria": rules.content["ranking"],
                    "minimum": _whole(rules.content["ranking_minimum"]["value"]),
                    "alternatives": _alternatives(conn, rules),
                }, None if old is None else old[2])  # fmt: skip
                store.insert_ranking(conn, subject.tenant_id, 1 if old is None else old[0] + 1,
                                     rules.id, made.id, subject.user_id, self._clock())  # fmt: skip
                self._audit(conn, subject, ip, RANKED, None, {
                    "ruleset_version": rules.version, "decision_record_id": str(made.id),
                    "ranked": len(made.output["ranking"]),
                    "unranked": len(made.output["unranked"]),
                })  # fmt: skip
                return self._portfolio(conn, subject)
        except REJECTIONS as exc:
            self._rejected(conn, subject, ip, "portfolio_rank", None, exc)
            raise

    def portfolio(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require(subject, READ, Resource(RESOURCE, subject.tenant_id))
            require_wired(*EVENTS)
            return self._portfolio(conn, subject)

    def _portfolio(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        latest = store.latest_ranking(conn)
        if latest is None:
            raise ProcedureNotFound("لم تُرتَّب الإجراءات بعد")
        made = self._record(conn, subject, latest[2])
        return {"ranking_no": latest[0], "ranked_at": latest[3].isoformat(), **_trace(made),
                **made.output}  # fmt: skip

    # --- المشترك ---

    def _run(
        self, conn: Connection, subject: Subject, engine: str, inputs: Mapping[str, Any],
        supersedes: UUID | None,
    ) -> DecisionRecord:  # fmt: skip
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        try:
            return self.hub.run(conn, system, engine, inputs, triggered_by="user",
                                supersedes=supersedes)  # fmt: skip
        except EngineBudgetExceeded as exc:
            raise ZbConflict("too_large", "المدخلات أكبر من حد المحرك") from exc

    def _record(self, conn: Connection, subject: Subject, record_id: UUID) -> DecisionRecord:
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        return self.hub.get(conn, system, record_id)

    def _view(self, conn: Connection, subject: Subject, procedure_id: UUID) -> dict[str, Any]:
        run = store.latest_runs(conn, procedure_id).get(procedure_id)
        if run is None:
            raise ProcedureNotFound("لا فرز لهذا الإجراء")
        made = self._record(conn, subject, run.decision_record_id)
        decisions = {d.step_no: _decision_view(d) for d in store.decisions(conn, run.id)}
        steps = [{**s, "decision": decisions.get(s["step_no"])} for s in made.output["steps"]]
        return {
            "procedure_id": str(procedure_id), "run_no": run.run_no,
            "baseline_version": run.version, "ruleset_version": run.ruleset_version,
            "triaged_at": run.run_at.isoformat(), **_trace(made), **made.output, "steps": steps,
        }  # fmt: skip

    def _facts(self, body: Mapping[str, Any], known: set[int]) -> dict[int, Facts]:
        steps, found = body.get("steps", []), {}
        if not isinstance(steps, list):
            raise self._invalid("steps", "invalid_list", "قائمة خطوات")
        for i, item in enumerate(steps):
            number = item.get("step_no") if isinstance(item, dict) else None
            if type(number) is not int or number not in known or number in found:
                raise self._invalid(f"steps[{i}].step_no", "unknown_step",
                                    "رقم خطوة من خط الأساس، مرة واحدة")  # fmt: skip
            rest = {k: v for k, v in item.items() if k != "step_no"}
            found[number] = self._parsed(Facts, rest, f"steps[{i}]")
        return found

    def _parsed[M: (Facts, RuleSet)](self, model: type[M], value: Any, at: str) -> M:
        try:
            return model.model_validate(value)
        except ValidationError as exc:
            raise ZbInvalid(places(exc, at), self._limit) from None

    def _note(self, body: Mapping[str, Any]) -> str | None:
        note = body.get("note_ar")
        if note is None:
            return None
        if not isinstance(note, str) or not 1 <= len(note.strip()) <= 300:
            raise self._invalid("note_ar", "invalid_text", "نص من 1 إلى 300 حرف")
        return note.strip()

    def _invalid(self, field: str, code: str, message: str) -> ZbInvalid:
        return ZbInvalid([{"field": field, "code": code, "message": message}], self._limit)


def _import_no(conn: Connection, version: int) -> int | None:
    made = store.latest_import(conn, version)
    return None if made is None else made["import_no"]


def platform_rules(version: int | None = None) -> dict[str, Any]:
    """نسخة المنصة الحالية، أو نسخة سابقة بعينها. النسخ لا تتغير بعد نشرها."""
    path = PLATFORM_RULES
    if version is not None:
        path = path.with_name(f"ruleset-v{version}.json")
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def platform_version() -> int:
    """رقم نسخة المنصة الحالية، من اسم ملفها."""
    return int(PLATFORM_RULES.stem.removeprefix("ruleset-v"))


def base_rules(conn: Connection, base_sha256: Any) -> StoredRules | None:
    """آخر نسخة قواعد، بشرط أن تكون التي قرأها الكاتب. ``conn`` داخل ``tenant_scope`` وبقفله."""
    history = store.rulesets(conn)
    latest = history[-1] if history else None
    if base_sha256 != (None if latest is None else latest.content_sha256):
        raise ZbConflict("draft_changed", "تغيّرت القواعد بعد قراءتك، أو لم تُرسل بصمة ما قرأته "
                         "(base_sha256)")  # fmt: skip
    return latest


def places(exc: ValidationError, at: str) -> list[dict[str, Any]]:
    return [{"field": ".".join((at, *map(str, e["loc"]))), "code": e["type"],
             "message": "قيمة غير صالحة لهذا الحقل"} for e in exc.errors()]  # fmt: skip


def _current_rules(conn: Connection) -> StoredRules:
    approved = [r for r in store.rulesets(conn) if r.approved]
    if not approved:
        raise ZbConflict("no_ruleset", "لا نسخة قواعد معتمدة؛ احفظ القواعد واعتمدها أولاً")
    return approved[-1]


def _rules_waiting(r: StoredRules) -> dict[str, Any]:
    return {"id": str(r.id), "title_ar": f"قواعد الفرز، النسخة {r.version}",
            "since": r.updated_at.isoformat()}  # fmt: skip


def _accountable(
    conn: Connection, subject: Subject, decision: Decision, run: Run, sop: SopOutline | None,
    body: Mapping[str, Any],
) -> UUID:  # fmt: skip
    """صاحب A للخطوة كما سماه المعتمِد."""
    held = _accountable_of(conn, subject, decision, run, sop)
    if body.get("accountable_position_id") != str(held):
        raise ZbConflict("not_the_accountable", "الوظيفة المرسلة ليست صاحب A لهذه الخطوة")
    return held


def _accountable_of(
    conn: Connection, subject: Subject, decision: Decision, run: Run, sop: SopOutline | None
) -> UUID:
    """صاحب A الحالي لخطوة الدليل. خطوة تغيّر اسمها بعد التجميد ليست خطوته."""
    baseline = frozen_baseline(conn, subject.tenant_id, run.procedure_id, run.version)
    steps = [] if baseline is None else baseline["steps"]
    title = next((s["title_ar"] for s in steps if s["step_no"] == decision.step_no), None)
    held = None if sop is None else step_accountable(conn, sop.id, decision.step_no, title)
    if held is None:
        raise ZbConflict("accountable_missing", "الحذف والدمج يلزمهما صاحب A في RACI لهذه الخطوة؛ "
                         "سجّله في دليل الإجراء أو راجعه")  # fmt: skip
    return held


def _held_by(conn: Connection, subject: Subject, position_id: UUID, now: datetime) -> UUID:
    """الربط المعتمد الذي يثبت أن المعتمِد هو صاحب A يوم القرار."""
    held = holder_on(conn, position_id, local_day(conn, subject.tenant_id, now))
    if held is None:
        raise ZbConflict("accountable_vacant", "وظيفة صاحب A لهذه الخطوة شاغرة يوم القرار: لا "
                         "مستخدم مربوط بها ربطاً معتمداً؛ سجّل الربط واعتمده أولاً")  # fmt: skip
    if held.user_id != subject.user_id:
        raise ZbConflict("not_the_holder", "اعتماد الحذف أو الدمج لصاحب A نفسه، وحسابك غير مربوط "
                         "بوظيفته يوم القرار؛ لا تُسجل موافقة باسم غير صاحبها")  # fmt: skip
    return held.id


def _cited(conn: Connection, run: Run, note: str | None) -> None:
    """مرجع موافقة صاحب A، بطول المرجع الأدنى في نسخة القواعد نفسها."""
    least = _reference_chars(conn, run)
    if note is None or least is None or len(note) < Decimal(least):
        raise ZbConflict("reference_missing", "مرجع موافقة صاحب A المكتوبة إلزامي (note_ar)")


def _reference_chars(conn: Connection, run: Run) -> Any:
    rules = next(r for r in store.rulesets(conn) if r.id == run.ruleset_id)
    return rules.content["thresholds"]["reference_chars"]["value"]


def _alternatives(conn: Connection, rules: StoredRules) -> list[dict[str, Any]]:
    """كل إجراء بمقاييس آخر فرز له، إن كان بالقواعد الحالية وعلى آخر خط أساس مجمّد."""
    runs, rows = store.latest_runs(conn), record.procedures(conn)
    history = record.versions(conn, [r.id for r in rows.values()])
    found = []
    for code, row in sorted(rows.items()):
        run = runs.get(row.id)
        frozen = [v.id for v in history.get(row.id, []) if v.frozen]
        current = run is not None and run.ruleset_id == rules.id and run.version_id == frozen[-1]
        values = {k: m["value"] for k, m in run.measures.items()} if run and current else {}
        found.append({"id": code, "values": values})
    return found


def _figure(value: Mapping[str, Any]) -> dict[str, Any] | None:
    if value["basis"] == "missing":
        return None
    return {"value": str(value["value"]), "basis": value["basis"]}


def _items(items: list[dict[str, Any]] | None, flags: list[bool | None]) -> dict[str, int] | None:
    if items is None:
        return None
    return {"total": len(flags), "flagged": flags.count(True), "unknown": flags.count(None)}


def _step(step: Mapping[str, Any], facts: Facts | None) -> dict[str, Any]:
    """خطوة خط الأساس مدخلاً للمحرك: مستند له جهة حائزة، وموافقة لا تتخذ قراراً."""
    documents, approvals = step["documents"], step["approvals"]
    return {
        "step_no": step["step_no"], "title_ar": step["title_ar"],
        "performer": step.get("performer", UNSPECIFIED),
        "documents": _items(documents, [d["holder_ar"] is not None or None
                                        for d in documents or []]),
        "approvals": _items(approvals, [None if a["decides"] is None else not a["decides"]
                                        for a in approvals or []]),
        **{m: _figure(step[m]) for m in ("processing_minutes", "waiting_minutes", "repetitions")},
        "facts": (facts or Facts()).model_dump(mode="json"),
    }  # fmt: skip


def _whole(value: str | None) -> int | None:
    return None if value is None else int(Decimal(value))


def _trace(made: DecisionRecord) -> dict[str, Any]:
    return {"decision_record_id": str(made.id), "engine_version": made.engine_version,
            "input_hash": made.input_hash, "output_hash": made.output_hash}  # fmt: skip


def _decision_view(d: Decision) -> dict[str, Any]:
    return {
        "id": str(d.id), "path": d.path, "status": d.status,
        "decided_at": None if d.decided_at is None else d.decided_at.isoformat(),
        "accountable_position_id": text_or_none(d.accountable_position_id),
        "accountable_link_id": text_or_none(d.accountable_link_id), "note_ar": d.note_ar,
    }  # fmt: skip


def rules_view(history: list[StoredRules], version: int | None) -> dict[str, Any]:
    chosen = [r for r in history if version in (None, r.version)]
    if not chosen:
        raise ProcedureNotFound("لا نسخة قواعد بهذا الرقم")
    last = chosen[-1]
    return {
        "version": last.version, "status": last.status, "content_sha256": last.content_sha256,
        "content": last.content,
        "versions": [{"version": r.version, "status": r.status,
                      "approved_at": None if r.approved_at is None else r.approved_at.isoformat()}
                     for r in history],
    }  # fmt: skip

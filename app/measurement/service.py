"""دفتر القياس والعائد (C31، T-205؛ DS-07.R003، DS-07.R006 إلى DS-07.R008، T-200 ZB-6).

- **المراجع** (``propose`` و ``decide_reference``): تكلفة ساعة الجهة، والوسيط الإقليمي بسماحيته. كل
  واحد بمصدر ودليل معتمد، ولا يسري قبل اعتماد غير من سجله.
- **أدلة خط الأساس** (``link``): دليل معتمد لكل رقم مقيس في آخر خط أساس مجمّد.
- **القيود** (``record``): كل حساب سجل قرار من محرك. القيد معلق ولا يدخل مجموعاً قبل ``approve`` بيد
  غير من سجله.
- **المساهمون:** وفر اشترك فيه أكثر من واحد يوزعه ``attribution.shapley``، ومجموع الحصص هو الوفر.
- **وكيل مساهم** (T-208-cont): ``agent_id`` على مساهم يحمل حصته إلى بطاقة أدائه (``agents.py``).
- **الأثر المتتابع** قيد مستقل بثقته واعتماده هو، ولا يُجمع مع المقيس (DS-07.R007).
- **الاعتماد** يعيد بناء المدخلات من مصادرها ويقارنها بالمحفوظ، ويعيد الحساب ويقارن البصمة، ثم يسأل
  قاعدة OPA عن الازدواج من جديد. أي فرق يرفض: يُسجل قيد جديد.
- **الصافي** (``record_net``، T-205-cost): الوفر المعتمد ناقص تكلفة النماذج المربوطة، بسجل قرار،
  حين تكتمل مدخلاته الثلاثة وحدها (``net.py``).
- **بعد الاعتماد:** دليل لم يعد يُحتسب يوقف قيده من المجموع فوراً ويظهر سببه. و ``withdraw`` يسحبه.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from functools import partial
from typing import Any
from uuid import UUID, uuid4

from app.engines.api import (
    RANK,
    DecisionRecord,
    EngineBudgetExceeded,
    EngineHub,
    EngineVersionMismatch,
    InvalidEngineInput,
    money,
    v1_hub,
)
from app.evidence.api import counted_items
from app.identity.api import local_day
from app.measurement import base, net, sources, view
from app.measurement import record as store
from app.measurement.agents import require_worked
from app.measurement.base import (
    APPROVE,
    ENTRY,
    LOCK,
    MANAGE,
    READ,
    REF_APPROVE,
    REF_MANAGE,
    REFERENCE,
    REJECTIONS,
    RoiConflict,
    RoiInvalid,
    RoiNotFound,
    cited,
    require_units,
    require_wired,
)
from app.measurement.record import Reference, RoiEntry
from app.measurement.series import SeriesLinks
from app.measurement.sources import CASCADE, DIRECT, HOUR_COST, LINKABLE, MEDIAN, Built
from app.measurement.statements import NoModelStatements
from app.organization.api import reach
from app.policy.api import (
    Awaiting,
    Deciding,
    Operation,
    PermissionDenied,
    Resource,
    Split,
    Subject,
    Verdict,
    attribution_check,
    authorize,
    require,
)
from app.shared.config import Setting, load_defaults
from app.shared.tenancy import Connection, tenant_scope

_KEY, _CURRENCY = re.compile(r"[a-z][a-z0-9_]{1,59}\Z"), re.compile(r"[A-Z]{3}\Z")
_MODEL = re.compile(r"[a-z][a-z0-9_-]{0,49}/[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}\Z")
"""مفتاح سعر النموذج: «المحول/النموذج»."""
RATES = (net.LOCAL_COST, net.EXCHANGE, net.PRICE)
"""مراجع أدق من المال: ست خانات."""
SHAPLEY = "attribution.shapley"
REFUSALS = {
    "double_count": "وفر هذه العملية في هذه الفترة محتسب في قيد معتمد؛ لا يُحتسب مرتين",
    "shares_exceed_saving": "حصص المساهمين أكثر من الوفر",
    "shares_incomplete": "حصص المساهمين أقل من الوفر",
}


@dataclass(frozen=True)
class RoiSettings:
    default_tolerance: Decimal
    max_limit: int

    def __post_init__(self) -> None:
        if not 0 <= self.default_tolerance < 1 or self.max_limit < 1:
            raise ValueError("measurement.*: السماحية من 0 إلى أقل من 1، وحد الصفحة موجب")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> RoiSettings:
        s = load_defaults() if settings is None else settings
        return cls(Decimal(str(s["measurement.avoidance.default_tolerance"].value)),
                   int(s["measurement.ledger.max_limit"].value))  # fmt: skip


class LedgerService(SeriesLinks, NoModelStatements):
    def __init__(
        self, settings: RoiSettings, hub: EngineHub | None = None,
        clock: Callable[[], datetime] = base.utcnow,
    ) -> None:  # fmt: skip
        self.settings, self._clock = settings, clock
        self.hub = hub or v1_hub(clock=clock)

    # --- المراجع ---

    def references(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        """لا تُعرض قيمة افتراضية: ``hour_cost_set`` خطأ حتى تعتمد الجهة تكلفة سارية."""
        with tenant_scope(conn, subject.tenant_id):
            require(subject, READ, Resource(REFERENCE, subject.tenant_id))
            require_wired()
            current = store.effective(conn, HOUR_COST, HOUR_COST, self._today(conn, subject))
            return {"hour_cost_set": current is not None,
                    "default_tolerance": str(self.settings.default_tolerance),
                    "items": [view.reference_view(r) for r in store.references(conn)]}  # fmt: skip

    def propose(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                require(subject, REF_MANAGE, Resource(REFERENCE, subject.tenant_id))
                require_wired()
                r = self._reference(subject, body)
                cited(conn, subject, [r.evidence_item_id])
                store.insert_reference(conn, subject.tenant_id, r)
                self._audit(conn, subject, ip, base.REF_SAVED, REFERENCE, r.id,
                            {"kind": r.kind, "key": r.key})  # fmt: skip
                return view.reference_view(r)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "reference_save", REFERENCE, None, exc)
            raise

    def _reference(self, subject: Subject, body: Mapping[str, Any]) -> Reference:
        base.only(body, "kind", "key", "name_ar", "value", "currency", "tolerance", "source_ar",
                  "evidence_item_id", "effective_from", "base_currency", "adapter", "model",
                  "output_value")  # fmt: skip
        kind = body.get("kind")
        if kind not in (HOUR_COST, MEDIAN, *RATES):
            raise RoiInvalid("kind", "hour_cost أو regional_median أو local_model_cost أو "
                             "exchange_rate أو model_price")  # fmt: skip
        key, tolerance, currency = kind, None, body.get("currency")
        if kind == MEDIAN:
            key = base.text_field(body, "key", 60)
            if not _KEY.match(key) or key == HOUR_COST:
                raise RoiInvalid("key", "رمز بحروف لاتينية صغيرة وأرقام و _")
            tolerance = self.settings.default_tolerance
            if body.get("tolerance") is not None:
                tolerance = base.decimal_field(body, "tolerance", 4)
                if tolerance >= 1:
                    raise RoiInvalid("tolerance", "نسبة أقل من 1، مثل 0.10")
        elif {"key", "tolerance"} & set(body):
            raise RoiInvalid("key", "المفتاح والسماحية للوسيط الإقليمي وحده")
        value = base.decimal_field(body, "value", 6 if kind in RATES else 2)
        value = Decimal(f"{value:f}") if kind in RATES else value.quantize(Decimal("0.01"))
        if value == 0:
            raise RoiInvalid("value", "قيمة أكبر من صفر")
        if not isinstance(currency, str) or not _CURRENCY.match(currency):
            raise RoiInvalid("currency", "رمز عملة من ثلاثة حروف")
        other = body.get("base_currency")
        if kind == net.EXCHANGE:
            if not isinstance(other, str) or not _CURRENCY.match(other) or other == currency:
                raise RoiInvalid("base_currency", "عملة أخرى من ثلاثة حروف: وحدة منها بقيمة value "
                                 "من currency")  # fmt: skip
            key = net.pair(other, currency)
        elif other is not None:
            raise RoiInvalid("base_currency", "لسعر الصرف وحده")
        output = None
        if kind == net.PRICE:
            names = body.get("adapter"), body.get("model")
            key = "/".join(n if isinstance(n, str) else "" for n in names)
            if not _MODEL.match(key) or "/" in str(names[0]):
                raise RoiInvalid("model", "اسم المحول واسم النموذج كما في سجل الاستدعاءات")
            output = Decimal(f"{base.decimal_field(body, 'output_value', 6):f}")
            if output == 0:
                raise RoiInvalid("output_value", "قيمة أكبر من صفر")
        elif given := sorted({"adapter", "model", "output_value"} & set(body)):
            raise RoiInvalid(given[0], "لسعر النموذج وحده")
        return Reference(
            uuid4(), kind, key, base.text_field(body, "name_ar", 200), value, currency, tolerance,
            base.text_field(body, "source_ar", 300), base.uuid_field(body, "evidence_item_id"),
            base.date_field(body, "effective_from"), "pending", subject.user_id, self._clock(),
            None, None, output,
        )  # fmt: skip

    def decide_reference(
        self, conn: Connection, subject: Subject, reference_id: UUID, body: Mapping[str, Any],
        approve: bool, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                r = store.reference(conn, reference_id)
                require(subject, REF_APPROVE,
                        Resource(REFERENCE, subject.tenant_id, str(reference_id)),
                        {} if r is None else {"submitted_by": r.created_by})  # fmt: skip
                require_wired()
                if r is None:
                    raise RoiNotFound("لا مرجع بهذا المعرّف")
                if r.status != "pending":
                    raise RoiConflict("already_decided", "حُسم هذا المرجع من قبل")
                base.only(body, "note_ar")
                note = base.note_field(body, needed=not approve)
                if approve:
                    cited(conn, subject, [r.evidence_item_id])
                status = "approved" if approve else "rejected"
                store.decide_reference(conn, r.id, status, subject.user_id, self._clock(), note)
                self._audit(conn, subject, ip, base.REF_APPROVED if approve else base.REF_REJECTED,
                            REFERENCE, r.id, {"kind": r.kind, "key": r.key})  # fmt: skip
                decided = store.reference(conn, r.id)
                assert decided is not None  # noqa: S101 - قُرئ تحت القفل نفسه
                return view.reference_view(decided)
        except REJECTIONS as exc:
            name = "reference_approve" if approve else "reference_reject"
            self._refused(conn, subject, ip, name, REFERENCE, reference_id, exc)
            raise

    # --- أدلة أرقام خط الأساس ---

    def links(self, conn: Connection, subject: Subject, procedure_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            units = sources.procedure_units(conn, subject, procedure_id)
            require_units(conn, subject, READ, units)
            require_wired()
            return self._links(conn, subject, procedure_id)

    def link(
        self, conn: Connection, subject: Subject, procedure_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                units = sources.procedure_units(conn, subject, procedure_id)
                require_units(conn, subject, MANAGE, units)
                require_wired()
                base.only(body, "version", "links")
                baseline = sources.latest_baseline(conn, subject, procedure_id)
                version = baseline["version"]
                if body.get("version") != version:
                    raise RoiConflict("stale_baseline", "الربط على آخر خط أساس مجمّد وحده")
                links = _parsed_links(body, baseline)
                cited(conn, subject, [link[2] for link in links])
                store.link_figures(conn, subject.tenant_id, subject.user_id, self._clock(),
                                   procedure_id, version, links)  # fmt: skip
                self._audit(conn, subject, ip, base.LINKED, "zb_procedure", procedure_id,
                            {"version": version, "links": len(links)})  # fmt: skip
                return self._links(conn, subject, procedure_id)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "evidence_link", "zb_procedure", procedure_id, exc)
            raise

    @staticmethod
    def _links(conn: Connection, subject: Subject, procedure_id: UUID) -> dict[str, Any]:
        baseline = sources.latest_baseline(conn, subject, procedure_id)
        linked = store.figure_links(conn, procedure_id, baseline["version"])
        counted = counted_items(conn, linked.values())
        figures = []
        for s in baseline["steps"]:
            for metric in LINKABLE:
                found = linked.get((s["step_no"], metric))
                figures.append({
                    "step_no": s["step_no"], "metric": metric, "value": s[metric]["value"],
                    "basis": s[metric]["basis"], "label_ar": s[metric]["label_ar"],
                    "evidence_item_id": None if found is None else str(found),
                    "evidence_counts": found in counted,
                })  # fmt: skip
        return {"procedure_id": str(procedure_id), "version": baseline["version"],
                "figures": figures}  # fmt: skip

    # --- القيود ---

    def record(
        self, conn: Connection, subject: Subject, kind: str, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                units = sources.units_of(conn, subject, kind, body)
                require_units(conn, subject, MANAGE, units)
                require_wired()
                built = sources.build(conn, subject, kind, body, self._today(conn, subject))
                made = self._run(conn, subject, built.engine_id, built.inputs)
                shared = self._share(conn, subject, body, made)
                entry = self._entry(subject, kind, body, units, built, made, shared)
                require_worked(conn, entry)
                claims = sources.claims(built, made.output)
                self._unique(conn, subject, entry.id, claims, made, shared)
                store.insert_entry(conn, subject.tenant_id, entry, claims)
                self._audit(conn, subject, ip, base.RECORDED, ENTRY, entry.id, _facts(entry))
                return self._detail(conn, subject, entry)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, f"{kind}_record", ENTRY, None, exc)
            raise

    def _entry(
        self, subject: Subject, kind: str, body: Mapping[str, Any], units: tuple[UUID, ...],
        built: Built, made: DecisionRecord, shared: DecisionRecord | None,
    ) -> RoiEntry:  # fmt: skip
        out = made.output
        amount, confidence = _decimal(out.get("amount")), None
        if kind == CASCADE:
            amount = Decimal(money(Decimal(out["total_downstream_impact"])))
            confidence = min((n["confidence"] for n in out["nodes"]), key=RANK.__getitem__)
        evidence = {*out["evidence_item_ids"], *(shared.output["evidence_item_ids"] if shared
                                                 else ())}  # fmt: skip
        return RoiEntry(
            uuid4(), kind, dict(body), units, built.procedure_id, built.baseline_version,
            built.reference_id, built.first, built.last, amount,
            _decimal(out.get("low")), _decimal(out.get("high")), _decimal(out.get("hours_saved")),
            built.currency or out.get("currency"), tuple(map(UUID, sorted(evidence))), made.id,
            "pending", subject.user_id, self._clock(), None, None, None, None, confidence,
            built.source_entry_id, None if shared is None else shared.id,
        )  # fmt: skip

    def approve(
        self, conn: Connection, subject: Subject, entry_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        return self._decide(conn, subject, entry_id, body, ip, "approved", base.APPROVED)

    def reject(
        self, conn: Connection, subject: Subject, entry_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        return self._decide(conn, subject, entry_id, body, ip, "rejected", base.REJECTED)

    def withdraw(
        self, conn: Connection, subject: Subject, entry_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """يسحب قيداً معتمداً بسبب مكتوب: يخرج من المجموع ويبقى في الدفتر، وتتحرر عمليته."""
        return self._decide(conn, subject, entry_id, body, ip, "withdrawn", base.WITHDRAWN)

    def _decide(
        self, conn: Connection, subject: Subject, entry_id: UUID, body: Mapping[str, Any],
        ip: str | None, status: str, event: str,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                e = store.entry(conn, entry_id)
                require_units(conn, subject, APPROVE, () if e is None else e.unit_ids, entry_id,
                              None if e is None else e.created_by)  # fmt: skip
                require_wired()
                if e is None:
                    raise RoiNotFound("لا قيد بهذا المعرّف")
                if e.status != ("approved" if status == "withdrawn" else "pending"):
                    raise RoiConflict("not_decidable", "حالة القيد لا تسمح بهذا القرار")
                base.only(body, "note_ar")
                note = base.note_field(body, needed=status != "approved")
                if status == "approved":
                    self._unchanged(conn, subject, e)
                if status == "withdrawn":
                    store.withdraw_entry(conn, e.id, subject.user_id, self._clock(), str(note))
                else:
                    store.decide_entry(conn, e.id, status, subject.user_id, self._clock(), note)
                self._audit(conn, subject, ip, event, ENTRY, e.id, _facts(e))
                decided = store.entry(conn, e.id)
                assert decided is not None  # noqa: S101 - قُرئ تحت القفل نفسه
                return self._detail(conn, subject, decided)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, f"entry_{status}", ENTRY, entry_id, exc)
            raise

    def record_net(
        self, conn: Connection, subject: Subject, entry_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        """يحسب صافي قيد معتمد بسجل قرار. بالمدخلات نفسها لا يُكتب شيء، وبغيرها صف أحدث."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                e = store.entry(conn, entry_id)
                require_units(conn, subject, MANAGE, () if e is None else e.unit_ids, entry_id)
                require_wired((*base.EVENTS, net.RECORDED))
                if e is None:
                    raise RoiNotFound("لا قيد بهذا المعرّف")
                if e.kind != DIRECT:
                    raise RoiConflict("not_measured", "الصافي للوفر المباشر المقيس وحده")
                g = net.gather(conn, e, not self._lost(conn, e) and e.status == "approved")
                if g.missing:
                    raise RoiConflict("net_incomplete", "لا صافي حتى تكتمل مدخلاته: "
                                      + "؛ ".join(m["message_ar"] for m in g.missing),
                                      [m["code"] for m in g.missing])  # fmt: skip
                cited(conn, subject, g.evidence)
                if self._net_saved(conn, subject, e, g) is None:
                    made = self._run(conn, subject, g.engine, g.inputs)
                    out = made.output
                    done = net.Net(Decimal(out["model_cost"]), Decimal(out["amount"]),
                                   out["currency"], made.id, g.statement_id)  # fmt: skip
                    net.add(conn, subject.tenant_id, e.id, done, subject.user_id, self._clock())
                    self._audit(conn, subject, ip, net.RECORDED, ENTRY, e.id,
                                {"decision_record_id": str(made.id), "calls": out["calls"],
                                 "evidence": len(out["evidence_item_ids"])})  # fmt: skip
                return self._detail(conn, subject, e)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "net_saving_record", ENTRY, entry_id, exc)
            raise

    def _net_saved(
        self, conn: Connection, subject: Subject, e: RoiEntry, g: net.Gathered
    ) -> tuple[net.Net, DecisionRecord] | None:
        """آخر صافٍ محفوظ إن كانت مدخلاته هي مدخلات اليوم نفسها."""
        found = net.latest(conn, e.id)
        if found is None:
            return None
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        made = self.hub.get(conn, system, found.decision_record_id)
        same = made.engine_id == g.engine and self._as_saved(made, g.inputs)
        return (found, made) if same else None

    def _net(self, conn: Connection, subject: Subject, e: RoiEntry, counts: bool) -> dict[str, Any]:
        g = net.gather(conn, e, counts)
        found = None if g.missing else self._net_saved(conn, subject, e, g)
        if found is None and not g.missing:
            g.lacks("not_computed")
        if found is None:
            return {**net.net_view(None, g.missing), "proof": None}
        return {**net.net_view(found[0], []), "proof": view.proof(found[1])}

    def _unchanged(self, conn: Connection, subject: Subject, e: RoiEntry) -> None:
        """المدخلات من مصادرها الآن هي المحفوظة، والحساب يعيد البصمة، والعملية لم تُحتسب."""
        built = sources.build(conn, subject, e.kind, e.request, self._today(conn, subject))
        made, shared = self._records(conn, subject, e)
        same = (made.engine_id == built.engine_id and self._as_saved(made, built.inputs)
                and (built.first, built.last) == (e.from_date, e.to_date))  # fmt: skip
        if shared is not None:
            split = sources.contributors(e.request, made.output)
            same = same and split is not None and self._as_saved(shared, split)
            cited(conn, subject, map(UUID, shared.output["evidence_item_ids"]))
        require_worked(conn, e)
        if not same or not self._reproduced(conn, subject, e)["reproduced"]:
            raise RoiConflict("inputs_changed", "تغيّرت مصادر القيد بعد تسجيله؛ ارفضه وسجّل قيداً "
                              "جديداً")  # fmt: skip
        self._unique(conn, subject, e.id, sources.claims(built, made.output), made, shared)

    def _as_saved(self, made: DecisionRecord, inputs: Mapping[str, Any]) -> bool:
        model = self.hub.engine(made.engine_id).inputs_model
        return model.model_validate(dict(inputs)).model_dump(mode="json") == dict(made.inputs)

    def _unique(
        self, conn: Connection, subject: Subject, entry_id: UUID, claims: tuple[Operation, ...],
        made: DecisionRecord, shared: DecisionRecord | None,
    ) -> None:  # fmt: skip
        """قاعدة OPA (DS-07.R008): لا عملية محتسبة مرتين، ومجموع الحصص هو الوفر نفسه."""
        taken = store.counted_claims(conn, [c.key for c in claims])
        verdict = attribution_check(subject, str(entry_id), claims, taken, _splits(made, shared))
        if not verdict.allowed:
            message = REFUSALS.get(verdict.reason, "تعذّر قرار منع الازدواج فرُفض القيد")
            raise RoiConflict(verdict.reason, message, verdict.operations)

    # --- القراءة ---

    def entries(
        self, conn: Connection, subject: Subject, status: str | None = None,
        kind: str | None = None, limit: int | None = None, offset: int = 0,
    ) -> dict[str, Any]:  # fmt: skip
        size, cap = self.settings.max_limit if limit is None else limit, self.settings.max_limit
        with tenant_scope(conn, subject.tenant_id):
            found = self._visible(conn, subject)
            if not 1 <= size <= cap or offset < 0:
                raise RoiInvalid("limit", f"حد الصفحة من 1 إلى {cap}، والإزاحة من صفر")
            chosen = [(e, lost) for e, lost in found
                      if status in (None, e.status) and kind in (None, e.kind)]  # fmt: skip
            return {"total": len(chosen), "limit": size, "offset": offset,
                    "items": [view.card(e, lost)
                              for e, lost in chosen[offset : offset + size]]}  # fmt: skip

    def awaiting(self, conn: Connection, subject: Subject) -> dict[str, Awaiting]:
        """القيود والمراجع المعلقة التي يعتمدها الفاعل أو يرفضها (صندوق الاعتماد، T-211)."""
        entries, references = Awaiting(), Awaiting()
        with tenant_scope(conn, subject.tenant_id):
            require_wired()
            seen: dict[tuple[frozenset[UUID], bool], Verdict] = {}  # قرار واحد لكل وحدات وكاتب
            for e in store.entries(conn):
                if e.status == "pending":
                    key = (frozenset(e.unit_ids), e.created_by == subject.user_id)
                    if key not in seen:
                        seen[key] = self._verdict(conn, subject, e)
                    entries.add(seen[key], partial(view.entry_waiting, e))
            deciding = Deciding(subject, REF_APPROVE)
            place = partial(Resource, REFERENCE, subject.tenant_id)
            for r in store.references(conn):
                if r.status == "pending":
                    references.add(deciding.verdict(REFERENCE, place, [r.created_by]),
                                   partial(view.reference_waiting, r))  # fmt: skip
        return {"entries": entries, "references": references}

    @staticmethod
    def _verdict(conn: Connection, subject: Subject, e: RoiEntry) -> Verdict:
        try:
            require_units(conn, subject, READ, e.unit_ids)
            require_units(conn, subject, APPROVE, e.unit_ids)
        except PermissionDenied:
            return "no"
        try:
            require_units(conn, subject, APPROVE, e.unit_ids, author=e.created_by)
        except PermissionDenied:
            return "own"
        return "yes"

    def summary(
        self, conn: Connection, subject: Subject, first: date, last: date
    ) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            found = self._visible(conn, subject)
            if last < first:
                raise RoiInvalid("to", "نهاية المدة قبل بدايتها")
            inside = [e for e, lost in found
                      if e.kind == DIRECT and e.status == "approved" and not lost and e.currency
                      and first <= e.from_date and e.to_date <= last]  # fmt: skip
            nets = {e.id: self._net(conn, subject, e, True) for e in inside}
            return {**view.totals(found, first, last, nets),
                    "model_calls": net.calls_view(conn, first, last)}  # fmt: skip

    def entry(self, conn: Connection, subject: Subject, entry_id: UUID) -> dict[str, Any]:
        """بطاقة القيد ودرج إثباته: المدخلات بأدلتها، والمخرج، والبصمتان."""
        with tenant_scope(conn, subject.tenant_id):
            return self._detail(conn, subject, self._readable(conn, subject, entry_id))

    def verification(self, conn: Connection, subject: Subject, entry_id: UUID) -> dict[str, Any]:
        """يعيد حساب القيد من مدخلاته المحفوظة ويقارن البصمتين، بلا كتابة (A2)."""
        with tenant_scope(conn, subject.tenant_id):
            e = self._readable(conn, subject, entry_id)
            return self._reproduced(conn, subject, e)

    def _readable(self, conn: Connection, subject: Subject, entry_id: UUID) -> RoiEntry:
        e = store.entry(conn, entry_id)
        require_units(conn, subject, READ, () if e is None else e.unit_ids, entry_id)
        require_wired()
        if e is None:
            raise RoiNotFound("لا قيد بهذا المعرّف")
        return e

    def _visible(self, conn: Connection, subject: Subject) -> list[tuple[RoiEntry, list[str]]]:
        """قيود الجهة، أو ما تغطي منح الإدارة كل وحداته."""
        whole = authorize(subject, READ, Resource(ENTRY, subject.tenant_id))
        mine = None if whole.allowed else reach(conn, subject, READ, ENTRY)
        if mine is not None and not mine:
            raise PermissionDenied(whole)
        require_wired()
        found = store.entries(conn)
        counted = counted_items(conn, {i for e in found for i in e.evidence_item_ids})
        links = store.linked(conn, view.series_of(found))
        by_id = {e.id: e for e in found}
        return [(e, view.lapsed(e, counted, links, _source(e, by_id))) for e in found
                if mine is None or (e.unit_ids and set(map(str, e.unit_ids)) <= mine)]  # fmt: skip

    def _detail(self, conn: Connection, subject: Subject, e: RoiEntry) -> dict[str, Any]:
        lost = self._lost(conn, e)
        made, shared = self._records(conn, subject, e)
        return {
            **view.card(e, lost), "proof": view.proof(made),
            "net": None if e.kind != DIRECT
            else self._net(conn, subject, e, e.status == "approved" and not lost),
            "model_calls": None if e.kind != DIRECT
            else net.calls_view(conn, e.from_date, e.to_date),
            "contributors": [] if shared is None else view.shares(e, shared),
            "attribution_proof": None if shared is None else view.proof(shared),
            "cascade_links": e.request.get("edges", []),
        }  # fmt: skip

    @staticmethod
    def _lost(conn: Connection, e: RoiEntry) -> list[str]:
        source = None if e.source_entry_id is None else store.entry(conn, e.source_entry_id)
        links = store.linked(conn, view.series_of([e, *([source] if source else [])]))
        return view.lapsed(e, counted_items(conn, e.evidence_item_ids), links, source)

    # --- المحركات ---

    def _run(
        self, conn: Connection, subject: Subject, engine: str, inputs: Mapping[str, Any]
    ) -> DecisionRecord:
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        try:
            return self.hub.run(conn, system, engine, inputs, triggered_by="user")
        except InvalidEngineInput as exc:
            raise RoiInvalid("inputs", str(exc), "invalid_inputs") from None
        except EngineBudgetExceeded as exc:
            raise RoiConflict("too_large", "المدخلات أكبر من حد المحرك") from exc

    def _share(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], made: DecisionRecord
    ) -> DecisionRecord | None:
        split = sources.contributors(body, made.output)
        if split is None:
            return None
        shared = self._run(conn, subject, SHAPLEY, split)
        cited(conn, subject, map(UUID, shared.output["evidence_item_ids"]))
        return shared

    def _records(
        self, conn: Connection, subject: Subject, e: RoiEntry
    ) -> tuple[DecisionRecord, DecisionRecord | None]:
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        shared = e.attribution_record_id
        return (self.hub.get(conn, system, e.decision_record_id),
                None if shared is None else self.hub.get(conn, system, shared))  # fmt: skip

    def _reproduced(self, conn: Connection, subject: Subject, e: RoiEntry) -> dict[str, Any]:
        """القيد وتوزيع حصصه وآخر صافٍ له: ``attribution`` و ``net`` بإعادة حسابهما، أو ``None``."""
        main = self._replayed(conn, subject, e.decision_record_id)
        shared = (None if e.attribution_record_id is None
                  else self._replayed(conn, subject, e.attribution_record_id))  # fmt: skip
        last = net.latest(conn, e.id)
        after = None if last is None else self._replayed(conn, subject, last.decision_record_id)
        whole = all(r is None or r["reproduced"] for r in (main, shared, after))
        return {"entry_id": str(e.id), **main, "reproduced": whole, "attribution": shared,
                "net": after}  # fmt: skip

    def _replayed(self, conn: Connection, subject: Subject, record_id: UUID) -> dict[str, Any]:
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        try:
            r = self.hub.replay(conn, system, record_id)
        except EngineVersionMismatch as exc:
            raise RoiConflict("engine_changed", "حُسب بإصدار محرك سابق؛ لا يُعاد بغيره") from exc
        return {
            "decision_record_id": str(r.record.id), "engine_id": r.record.engine_id,
            "engine_version": r.record.engine_version, "input_hash": r.input_hash,
            "output_hash": r.output_hash, "saved_output_hash": r.record.output_hash,
            "reproduced": r.reproduced,
        }  # fmt: skip

    def _today(self, conn: Connection, subject: Subject) -> date:
        return local_day(conn, subject.tenant_id, self._clock())


def _parsed_links(
    body: Mapping[str, Any], baseline: Mapping[str, Any]
) -> list[tuple[int, str, UUID]]:
    given = body.get("links")
    if not isinstance(given, list) or not given:
        raise RoiInvalid("links", "قائمة روابط غير فارغة")
    steps, found = {s["step_no"]: s for s in baseline["steps"]}, {}
    for i, item in enumerate(given):
        at = f"links[{i}]"
        if not isinstance(item, dict):
            raise RoiInvalid(at, "كائن فيه step_no و metric و evidence_item_id")
        base.only(item, "step_no", "metric", "evidence_item_id")
        no, metric = item.get("step_no"), item.get("metric")
        if (
            type(no) is not int
            or no not in steps
            or metric not in LINKABLE
            or (no, metric) in found
        ):
            raise RoiInvalid(at, "خطوة من خط الأساس ومقياس زمن المعالجة أو الانتظار أو التكرار،"
                             " مرة واحدة")  # fmt: skip
        if steps[no][metric]["basis"] != "measured":
            raise RoiConflict("not_measured", "الدليل للرقم المقيس وحده؛ التقدير لا يصير قياساً",
                              [f"step:{no}.{metric}"])  # fmt: skip
        found[(no, metric)] = base.uuid_field(item, "evidence_item_id")
    return [(no, metric, item) for (no, metric), item in sorted(found.items())]


def _source(e: RoiEntry, by_id: Mapping[UUID, RoiEntry]) -> RoiEntry | None:
    return None if e.source_entry_id is None else by_id[e.source_entry_id]


def _splits(made: DecisionRecord, shared: DecisionRecord | None) -> list[Split]:
    """الساعات بأجزاء من عشرة آلاف، والمبلغ بالسنت إن وُجد. الأصل من سجل الوفر لا من التوزيع."""
    if shared is None:
        return []
    units = {"hours_saved": ("hours", 10_000), "amount": ("amount", 100)}
    return [
        Split(int(Decimal(made.output[whole]) * unit),
              tuple(int(Decimal(s[part]) * unit) for s in shared.output["shares"]))
        for whole, (part, unit) in units.items() if made.output.get(whole) is not None
    ]  # fmt: skip


def _decimal(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _facts(e: RoiEntry) -> dict[str, object]:
    """للتدقيق: النوع والسجل، بلا مبلغ ولا نص."""
    return {"kind": e.kind, "decision_record_id": str(e.decision_record_id),
            "baseline_version": e.baseline_version,
            "evidence": len(e.evidence_item_ids)}  # fmt: skip

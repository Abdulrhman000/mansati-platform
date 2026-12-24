"""تعارض أرقام المؤشرات: التنبيه والقرار البشري (C4، C35؛ T-116-cont؛ DS-02.R003؛ Q-292، Q-298).

- ``list_conflicts`` و ``get_conflict`` (``evidence.read``): تنبيه الإدارات المعنية. القارئ يرى
  مصادر نطاقه بأرقامها، وما خرج عنه عدد بلا رقم (``hidden_sources``)، ولا يرى نص القرار إلا من
  يرى المصادر كلها. تعارض لا مصدر له في نطاق القارئ لا يظهر.
- ``decide_conflict`` (``evidence.conflict.resolve``): على نطاق **كل** المصادر، لا ممن قدّم أياً من
  الأرقام، ولا لفاعل النظام. القرار واحد وإلحاقي ومُدقَّق (``evidence.conflict_resolved`` شرط له):

  - ``merge`` المؤشر نفسه: سلسلة معتمدة واحدة يختارها إنسان، وقيمتها لكل فترة مختلف عليها، وتعريف
    القياس، ومالك واحد (وحدة أو وظيفة، لا شخص). السلاسل الأخرى تبقى معتمدة في التاريخ ولا تُحتسب.
  - ``rename`` مؤشران مختلفان: أسماء جديدة لا تلتبس بغيرها، ثم تعود السلاسل كلها إلى الاحتساب.

- ``differences_ar`` فروق حتمية في الوحدة والاتجاه والطريقة والمصدر والفترات، بلا ترجيح ولا اقتراح.

بعد القرار يُعاد الفحص في المعاملة نفسها: سلسلة معتمدة أخرى تخالف ما اعتُمد تفتح تعارضاً جديداً، والقرار
السابق يبقى.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import partial
from typing import Any
from uuid import UUID

from app.audit.api import Actor
from app.evidence import conflict_record as store
from app.evidence import record
from app.evidence.base import PERSONAL_READ, Base, audit_wired, guarded
from app.evidence.conflict_record import Conflict, Decision, Origin
from app.evidence.model import (
    FREQUENCIES,
    MAX_REASON,
    MAX_TITLE,
    EvidenceConflict,
    EvidenceInvalid,
    decimal_text,
    text,
    uuid_of,
)
from app.evidence.record import Series
from app.organization.api import approved_synonyms, number, position_exists, term_key, unit_path
from app.policy.api import (
    Awaiting,
    Deciding,
    PermissionDenied,
    Resource,
    Subject,
    Verdict,
    authorize,
    require,
    roles_with,
)
from app.shared.tenancy import Connection, tenant_scope

RESOLVE = "evidence.conflict.resolve"
LABELS = {
    "formula_ar": "معادلة القياس", "source_ar": "مصدر البيانات", "frequency": "دورية القياس",
    "owner": "المالك (وحدة أو وظيفة)", "baseline": "خط الأساس", "target": "المستهدف",
    "unit": "الوحدة", "direction": "اتجاه التحسن", "scope_ar": "نطاق القياس",
    "sample_ar": "العينة", "periods": "الفترات",
}  # fmt: skip
REQUIRED = ("formula_ar", "source_ar", "frequency", "owner")
MASK = "***"
WHO_AR = "يحسمه مراجع يغطي نطاق المصادر كلها ولم يقدّم أياً من الأرقام"


def disputed_message(name: str) -> str:
    return f"رقم «{name}» محل تعارض بين مصدرين معتمدين، ولا يُستخدم قبل الحسم؛ {WHO_AR}"


def _s(value: object) -> str | None:
    return None if value is None else str(value)


def _only(body: Mapping[str, Any], allowed: Sequence[str], field: str) -> None:
    unknown = sorted(set(body) - set(allowed))
    if unknown:
        raise EvidenceInvalid("unknown_field", f"حقول غير معروفة في {field}: {', '.join(unknown)}")


def _definition(s: Series, periods: Sequence[str]) -> dict[str, Any]:
    m = s.methodology
    baseline = None if s.baseline_value is None else {
        "period": s.baseline_period, "value": s.baseline_value}  # fmt: skip
    out: dict[str, Any] = {
        "series_id": str(s.id), "name_ar": s.name_ar, "unit": s.unit, "direction": s.direction,
        "formula_ar": m and m.formula_ar, "source_ar": m and m.source_ar,
        "scope_ar": m and m.scope_ar, "sample_ar": m and m.sample_ar,
        "owner_unit_id": _s(m.owner_unit_id) if m else None, "frequency": m and m.frequency,
        "baseline": baseline, "target": s.target, "periods": list(periods),
    }  # fmt: skip
    empty = [f for f in ("formula_ar", "source_ar", "frequency", "baseline", "target")
             if out[f] is None]  # fmt: skip
    out["missing_ar"] = [LABELS[f] for f in (*empty, *([] if out["owner_unit_id"] else ["owner"]))]
    return out


def _differences(kpis: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    fields = ("unit", "direction", "formula_ar", "source_ar", "scope_ar", "sample_ar", "frequency",
              "baseline", "target", "periods")  # fmt: skip
    return [
        {"field": f, "label_ar": LABELS[f],
         "values": [{"series_id": k["series_id"], "value": k[f]} for k in kpis]}
        for f in fields if any(k[f] != kpis[0][f] for k in kpis[1:])
    ]  # fmt: skip


def _waiting_conflict(c: Conflict, seen: Sequence[Origin]) -> dict[str, Any]:
    names = [o.entry.name_ar for o in seen]
    return {"id": str(c.id), "title_ar": c.fact_ar if c.fact_ar in names else names[0],
            "since": c.opened_at.isoformat()}  # fmt: skip


class Conflicts(Base):
    def ensure_conflicts(self, conn: Connection, tenant_id: UUID) -> None:
        store.ensure(conn, tenant_id, self._clock())

    def refresh_conflicts(self, conn: Connection, tenant_id: UUID) -> None:
        """بعد ما يغيّر معنى الأسماء (القاموس المعتمد)، في معاملة المستدعي."""
        store.refresh(conn, tenant_id, self._clock())

    # --- التنبيه والقراءة ---

    def list_conflicts(
        self, conn: Connection, subject: Subject, state: str = "open", limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:  # fmt: skip
        if state not in ("open", "resolved", "all"):
            raise EvidenceInvalid("invalid_state", "الحالة open أو resolved أو all")
        size = self.settings.default_limit if limit is None else limit
        if not 1 <= size <= self.settings.max_limit or offset < 0:
            raise EvidenceInvalid("invalid_page", f"حد الصفحة من 1 إلى {self.settings.max_limit}")
        with tenant_scope(conn, subject.tenant_id):
            mine = [(c, seen) for c in store.conflicts(conn, state=state)
                    if (seen := self._visible(conn, subject, c))]  # fmt: skip
            items = [self._view(conn, subject, c, seen) for c, seen in mine[offset : offset + size]]
        return {"total": len(mine), "limit": size, "offset": offset, "items": items}

    def awaiting_conflicts(self, conn: Connection, subject: Subject) -> Awaiting:
        """التعارضات المفتوحة التي يحسمها الفاعل: له منحة على كل مصادرها ولم يقدّم رقماً فيها."""
        out, deciding = Awaiting(), Deciding(subject, RESOLVE)
        with tenant_scope(conn, subject.tenant_id):
            for c in store.conflicts(conn, state="open"):
                seen = self._visible(conn, subject, c)
                found = {
                    deciding.verdict((o.criterion_key, o.unit_id),
                                     partial(self._resource, conn, subject, o.criterion_key,
                                             o.unit_id), o.entry.submitters)
                    for o in c.sources}  # fmt: skip
                verdict: Verdict = "no" if "no" in found else "own" if "own" in found else "yes"
                if len(seen) == len(c.sources):
                    out.add(verdict, partial(_waiting_conflict, c, seen))
        return out

    def get_conflict(self, conn: Connection, subject: Subject, conflict_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            c = store.conflict(conn, conflict_id)
            seen = self._visible(conn, subject, c)
            if not seen:
                require(subject, "evidence.read", self._origin(conn, subject, c.sources[0]))
            return self._view(conn, subject, c, seen)

    def held_numbers(self, conn: Connection, subject: Subject, node_id: UUID) -> dict[str, str]:
        """ما يمنع مؤشرات البند من الصياغة في نطاق القارئ: ``disputed`` أو ``not_adopted`` ←
        رسالته."""
        out: dict[str, str] = {}
        rows = record.items(conn, "subcriterion_id = %s AND kind = 'kpi_series'", (node_id,))
        for it in rows:
            resource = self._item_resource(conn, subject, it)
            if it.kpi_series_id is None or not (it.disputed or it.not_adopted):
                continue
            if not authorize(subject, "evidence.read", resource).allowed:
                continue
            name = record.series(conn, it.kpi_series_id).name_ar
            if it.disputed:
                out.setdefault("disputed", disputed_message(name))
            else:
                out.setdefault("not_adopted", f"حُسم التعارض في «{name}» لمصدر آخر، فلا يُستخدم رقم"
                               " هذا البند؛ اربط به دليلاً معتمداً محتسباً")  # fmt: skip
        return out

    def _origin(self, conn: Connection, subject: Subject, o: Origin) -> Resource:
        return self._resource(conn, subject, o.criterion_key, o.unit_id, o.entry.evidence_id)

    def _visible(self, conn: Connection, subject: Subject, c: Conflict) -> list[Origin]:
        rights: dict[tuple[str, UUID | None], bool] = {}
        for o in c.sources:
            group = (o.criterion_key, o.unit_id)
            if group not in rights:
                rights[group] = authorize(
                    subject, "evidence.read", self._origin(conn, subject, o)
                ).allowed
        return [o for o in c.sources if rights[(o.criterion_key, o.unit_id)]]

    def _require_decider(self, conn: Connection, subject: Subject, c: Conflict) -> None:
        """على كل مصدر، وبفصل المهام عن كل من قدّم رقماً."""
        checks = {(o.criterion_key, o.unit_id, by): o for o in c.sources
                  for by in o.entry.submitters}  # fmt: skip
        for (_, _, by), o in checks.items():
            require(subject, RESOLVE, self._origin(conn, subject, o), {"submitted_by": by})

    def may_decide(self, conn: Connection, subject: Subject, c: Conflict) -> bool:
        try:
            self._require_decider(conn, subject, c)
        except PermissionDenied:
            return False
        return True

    def _view(
        self, conn: Connection, subject: Subject, c: Conflict, seen: Sequence[Origin]
    ) -> dict[str, Any]:
        hidden = len(c.sources) - len(seen)
        periods: dict[str, dict[str, list[dict[str, Any]]]] = {}
        for o in seen:
            e = o.entry
            periods.setdefault(e.period, {}).setdefault(o.canonical, []).append(
                {"evidence_item_id": str(e.evidence_id), "kpi_series_id": str(e.series_id),
                 "name_ar": e.name_ar, "origin": e.origin, "raw": e.value, "unit": e.unit,
                 "cited_evidence_id": str(e.cited_evidence_id), "criterion_key": o.criterion_key,
                 "unit_id": _s(o.unit_id), "standing": o.standing})  # fmt: skip
        names = list(dict.fromkeys(o.entry.name_ar for o in seen))
        order: dict[UUID, list[str]] = {o.entry.series_id: [] for o in seen}
        for sid, period, _, _ in record.values(conn, list(order)):  # كل فتراتها لا المختلف عليها
            order[sid].append(period)
        known = {s.id: s for s in record.series_many(conn, list(order))}
        kpis = [_definition(known[i], p) for i, p in order.items()]
        name = c.fact_ar if c.fact_ar in names else names[0]
        return {
            "id": str(c.id), "state": "open" if c.open else "resolved", "fact_ar": name,
            "names_ar": names, "reason": c.reason, "opened_at": c.opened_at.isoformat(),
            "reopens": _s(c.previous_id), "revision": len(c.sources),
            "message_ar": disputed_message(name) if c.open else f"حُسم التعارض في «{name}»",
            "periods": [
                {"period": p,
                 "values": [{"value": v.partition(":")[2], "unit": v.partition(":")[0],
                             "sources": rows} for v, rows in sorted(values.items())]}
                for p, values in sorted(periods.items())],
            "hidden_sources": hidden, "kpis": kpis, "differences_ar": _differences(kpis),
            "decider": {"action": RESOLVE, "roles": roles_with(RESOLVE), "not_submitter": True,
                        "can_decide": c.open and self.may_decide(conn, subject, c)},
            "decision": self._decision(conn, subject, c, hidden),
        }  # fmt: skip

    def _decision(
        self, conn: Connection, subject: Subject, c: Conflict, hidden: int
    ) -> dict[str, Any] | None:
        d = c.decision
        if d is None:
            return None
        out: dict[str, Any] = {"outcome": d.outcome, "decided_at": d.decided_at.isoformat(),
                               "complete": hidden == 0}  # fmt: skip
        if hidden:  # نص القرار قد يذكر رقم إدارة خارج نطاق القارئ
            return out
        unmask = d.decided_by == subject.user_id or all(
            authorize(subject, PERSONAL_READ, self._origin(conn, subject, o)).allowed
            for o in c.sources
        )
        return out | {
            "reason_ar": d.reason_ar, "decided_by": str(d.decided_by) if unmask else MASK,
            "adopted_evidence_id": _s(d.adopted_evidence_id), "definition": d.definition,
            "values": d.approved_values,
            "owner": None if d.outcome != "merge" else
            {"unit_id": _s(d.owner_unit_id), "position_id": _s(d.owner_position_id)},
            "renames": [{"series_id": str(s), "old_name_ar": old, "new_name_ar": new}
                        for s, old, new in c.renames],
        }  # fmt: skip

    # --- القرار ---

    def decide_conflict(
        self, conn: Connection, subject: Subject, conflict_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        tenant, now = subject.tenant_id, self._clock()
        with guarded(conn, tenant):
            store.hold(conn, tenant)
            c = store.conflict(conn, conflict_id)
            self._require_decider(conn, subject, c)
            if not audit_wired(store.RESOLVED):
                raise EvidenceConflict(
                    "contract_pending",
                    "حسم التعارض يتطلب حدث تدقيق evidence.conflict_resolved في العقد",
                )
            if not c.open:
                raise EvidenceConflict("already_decided", "حُسم هذا التعارض بقرار سابق")
            _only(body, ("outcome", "reason_ar", "revision", "adopted_series_id", "values",
                         "definition", "names"), "القرار")  # fmt: skip
            reason = text(body.get("reason_ar"), "reason_ar", MAX_REASON) or ""
            if len(reason) < 3:
                raise EvidenceInvalid("invalid_reason_ar", "اكتب سبب القرار (3 أحرف فأكثر)")
            if body.get("revision") != len(c.sources):
                raise EvidenceConflict(
                    "conflict_changed", "دخل التعارض مصدر جديد بعد أن قرأته؛ أعد قراءته ثم قرر"
                )
            outcome = body.get("outcome")
            renames: list[tuple[UUID, str, str]] = []
            if outcome == "merge":
                _only(body, ("outcome", "reason_ar", "revision", "adopted_series_id", "values",
                             "definition"), "قرار الدمج")  # fmt: skip
                decision = self._merge(conn, subject, c, body, reason)
            elif outcome == "rename":
                _only(body, ("outcome", "reason_ar", "revision", "names"), "قرار التسمية")
                renames = self._rename(conn, tenant, c, body.get("names"))
                decision = Decision(
                    "rename", reason, None, None, None, None, None, subject.user_id, now
                )
            else:
                raise EvidenceInvalid(
                    "invalid_outcome", "القرار merge (المؤشر نفسه) أو rename (مؤشران مختلفان)"
                )
            store.insert_decision(conn, tenant, c.id, decision, renames)
            after = store.conflict(conn, c.id)
            actor = Actor(type="user", id=str(subject.user_id), ip=ip)
            store.announce(conn, tenant, store.RESOLVED, after, actor, now)
            opened = store.refresh(conn, tenant, now)
            view = self._view(conn, subject, after, self._visible(conn, subject, after))
        return {"conflict": view, "opened": [str(i) for i in opened]}

    def _merge(
        self, conn: Connection, subject: Subject, c: Conflict, body: Mapping[str, Any], reason: str
    ) -> Decision:
        series_id = uuid_of(body.get("adopted_series_id"), "adopted_series_id", required=True)
        mine = {(o.entry.period, o.entry.origin): o for o in c.sources
                if o.entry.series_id == series_id and o.standing}  # fmt: skip
        if series_id is None or not mine:
            raise EvidenceInvalid(
                "invalid_adopted_series", "السلسلة المعتمدة من سلاسل التعارض القائمة نفسها"
            )
        series = record.series(conn, series_id)
        approved = self._approved_values(c, series, mine, body.get("values"))
        definition, unit, position = self._agreed(conn, series, body.get("definition"))
        adopted = next(iter(mine.values())).entry.evidence_id
        return Decision(
            "merge", reason, adopted, definition, approved, unit, position, subject.user_id,
            self._clock(),
        )  # fmt: skip

    @staticmethod
    def _approved_values(
        c: Conflict, series: Series, mine: Mapping[tuple[str, str], Origin], raw: object
    ) -> list[dict[str, Any]]:
        """القيمة المعتمدة لكل فترة مختلف عليها، كما وردت في السلسلة المعتمدة: لا قيمة ثالثة
        تُكتب هنا."""
        if not isinstance(raw, list) or not all(isinstance(v, Mapping) for v in raw):
            raise EvidenceInvalid("invalid_values", "values قائمة: الفترة والقيمة المعتمدة لها")
        given: dict[str, str] = {}
        for v in raw:
            _only(v, ("period", "value"), "values")
            if str(v.get("period")) in given:
                raise EvidenceInvalid("duplicate_period", "فترة مكررة في القيم المعتمدة")
            given[str(v.get("period"))] = decimal_text(v.get("value"), "value")
        expected = sorted({p for p, _ in mine})
        if set(given) != set(expected):
            raise EvidenceInvalid(
                "values_incomplete", f"اذكر القيمة المعتمدة لكل فترة: {'، '.join(expected)}"
            )
        out = []
        for period in expected:
            o = mine.get((period, "kpi_value")) or mine[(period, "kpi_baseline")]
            value = number(given[period], series.unit)
            if f"{value.family}:{value.text}" != o.canonical:
                raise EvidenceInvalid(
                    "value_not_in_series",
                    f"القيمة المعتمدة للفترة {period} ليست قيمة السلسلة المعتمدة؛ إن كان الرقم"
                    " الصحيح في سلسلة أخرى أو في كليهما خطأ فقدّم سلسلة بديلة بدليلها واعتمدها أولاً",
                )
            out.append({"period": period, "value": o.entry.value, "unit": series.unit,
                        "evidence_item_id": str(o.entry.evidence_id),
                        "cited_evidence_id": str(o.entry.cited_evidence_id)})  # fmt: skip
        return out

    @staticmethod
    def _agreed(
        conn: Connection, s: Series, raw: object
    ) -> tuple[dict[str, Any], UUID | None, UUID | None]:
        """تعريف المؤشر المتفق عليه: من الطلب، وإلا من منهجية السلسلة المعتمدة. ما غاب يُسمى ولا
        يُملأ."""
        if raw is not None and not isinstance(raw, Mapping):
            raise EvidenceInvalid("invalid_definition", "definition كائن فيه تعريف القياس ومالكه")
        given: Mapping[str, Any] = raw or {}
        _only(given, (*REQUIRED[:3], "owner_unit_id", "owner_position_id"), "definition")
        m = s.methodology
        formula = text(given.get("formula_ar"), "formula_ar", 1000, False) or (m and m.formula_ar)
        source = text(given.get("source_ar"), "source_ar", 300, False) or (m and m.source_ar)
        frequency = given.get("frequency") or (m and m.frequency)
        if frequency is not None and frequency not in FREQUENCIES:
            raise EvidenceInvalid(
                "invalid_frequency", f"دورية القياس من: {'، '.join(FREQUENCIES)}"
            )  # fmt: skip
        unit = uuid_of(given.get("owner_unit_id"), "owner_unit_id")
        position = uuid_of(given.get("owner_position_id"), "owner_position_id")
        if unit is None and position is None and m is not None:
            unit = m.owner_unit_id
        if unit is not None and position is not None:
            raise EvidenceInvalid("one_owner", "مالك واحد: وحدة أو وظيفة، لا كلاهما")
        found = {"formula_ar": formula, "source_ar": source, "frequency": frequency,
                 "owner": unit or position}  # fmt: skip
        missing = [LABELS[f] for f in REQUIRED if not found[f]]
        if missing:
            raise EvidenceInvalid(
                "definition_incomplete", f"ينقص تعريف المؤشر: {'، '.join(missing)}"
            )
        if unit is not None and unit_path(conn, unit) is None:
            raise EvidenceInvalid("invalid_owner", "الوحدة المالكة غير موجودة في الهيكل")
        if position is not None and not position_exists(conn, position):
            raise EvidenceInvalid("invalid_owner", "الوظيفة المالكة غير موجودة في الهيكل")
        full = _definition(s, ())
        still = [LABELS[f] for f in ("baseline", "target") if full[f] is None]
        return {
            "name_ar": s.name_ar, "formula_ar": formula, "unit": s.unit, "direction": s.direction,
            "source_ar": source, "frequency": frequency, "baseline": full["baseline"],
            "target": s.target, "missing_ar": still,
        }, unit, position  # fmt: skip

    @staticmethod
    def _rename(
        conn: Connection, tenant: UUID, c: Conflict, raw: object
    ) -> list[tuple[UUID, str, str]]:
        if not isinstance(raw, list) or not raw or not all(isinstance(n, Mapping) for n in raw):
            raise EvidenceInvalid("invalid_names", "names قائمة: السلسلة واسمها الجديد")
        members = {o.entry.series_id for o in c.sources if o.standing}
        synonyms = approved_synonyms(conn, tenant)
        new: dict[UUID, str] = {}
        for n in raw:
            _only(n, ("series_id", "name_ar"), "names")
            series_id = uuid_of(n.get("series_id"), "series_id", required=True)
            if series_id is None or series_id not in members or series_id in new:
                raise EvidenceInvalid("invalid_names", "كل اسم لسلسلة واحدة من سلاسل التعارض")
            new[series_id] = text(n.get("name_ar"), "name_ar", MAX_TITLE) or ""
        taken = {term_key(e.name_ar, synonyms) for e in store.standing(conn)}
        for name in new.values():
            key = term_key(name, synonyms)
            if key in taken:
                raise EvidenceInvalid(
                    "name_taken",
                    f"الاسم «{name}» مستعمل لمؤشر آخر أو مرادف له في القاموس، فيبقى الالتباس",
                )
            taken.add(key)
        old = {s.id: s.name_ar for s in record.series_many(conn, list(new))}
        return [(i, old[i], name) for i, name in new.items()]

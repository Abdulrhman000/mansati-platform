"""محرك الفجوات ``gap.detect`` (C5 خلف S4، T-108؛ DS-03.R026، DS-06.R007، DS-07.R007، DS-01.R005؛
CR-004 البندان 1 و 2).

حتمي بلا نموذج لغوي: يقارن القائم بمتطلب الإطار، وكل فجوة بنوعها وشدتها والسجلات التي جاءت منها.

| النوع | القاعدة |
|---|---|
| ``missing_evidence`` و ``unapproved_evidence`` و ``incomplete_results_period`` | نقص التغطية كما حسبه ``coverage.weighted``؛ الفترة الناقصة لا تخفض الرقم (Q-284) |
| ``kpi_without_baseline`` | نقص المتطلب الذي يشترط خط أساس، وكل مؤشر قائم بلا خط أساس |
| ``kpi_without_methodology`` | مؤشر قائم لم تُوثق معادلته ومصدره: فجوة لا رقم |
| ``undocumented_practice`` | إجراء أو اختصاص قائم غير مربوط ببند، أو دليل معتمد لبند ليس في النسخة المنشورة (``removed`` أو ``moved`` حين وسمه نقل الأدلة). شدتها أدناه |
| ``partial_practice`` | بند استوفى بعض متطلباته لا كلها (``requirements``)، أو ادعاء أدلته المعتمدة لا تغطي كل وحدات نطاقه (``scope``) |
| ``unsupported_claim`` | ادعاء لا دليل معتمداً له (``no_approved_evidence``)، أو متطلب كل ما قُدِّم له مرفوض (``rejected_evidence``) |
| ``existence_without_effectiveness`` | بند له دليل ممارسة معتمد (ملف): إما مؤشراته المعتمدة لا فعال بينها: لم يتحسن أي منها في آخر ``trend_periods`` فترات ولم يبلغ مستهدفه (``not_improving``)، أو يطلب الإطار نتائج ولا مؤشر معتمداً بقيم (``no_results``) |

- **غير المقاس** (بند بلا متطلبات أدلة): تغطيته ``null`` لا صفر، ولا فجوة تغطية له (Q-284 البند 3).
- **الدليل الموقوف** (``suspended``، Q-298 البند 2): معتمد تغيّر نص بنده، فلا يسند شيئاً هنا حتى
  يُراجع، ولا يُعامل مرفوضاً ولا غائباً عن السجل. الفجوة التي سببها الإيقاف تبقى بنوعها وشدتها
  ومعرّفها، وتحمل ``suspended_evidence_ids`` فتتميز عن دليل مفقود فعلاً.
- **الإلزام:** الغائب إلزامي. الإرشادي أخف بدرجة، و ``violation = false`` فلا يُعرض مخالفة. الممارسة
  غير الموثقة ليست مخالفة.
- **شدة الممارسة غير الموثقة** (Q-297 البند 2): بلا توثيق لا يثبت أنها ليست ادعاء، فهي ``high``؛ و
  ``medium`` إن كان للبند المرشح مؤشر معتمد له قيمة مقيسة، لأن الأرقام لا تثبت الممارسة كلها. ممارسة
  بلا بند مرشح لا أرقام لها. الأساس ظاهر: المؤشرات في ``sources`` و ``evidence_item_ids``، وغيابها
  يعني لا أرقام. الدليل المعتمد الذي حُذف بنده أو انتقل موثق، فيبقى ``low``.
- **المؤشر الفعال** (Q-297 البند 3): تحسن، أو بلغت آخر قيمة له مستهدفه ولو ثبت أو ساء اتجاهه؛ فقد
  يكون بلغ أقصى تحسين ممكن. إنذار الاتجاه السيئ لمؤشر عند مستهدفه من T-115 لا من هنا.
- **البند المقترح** (``suggestion``، T-108-cont2): ممارسة غير مربوطة اقتُرح لها بند ولم يؤكده إنسان.
  الفجوة تبقى ``undocumented_practice`` وتحمل سبب الاقتراح، فلا يُقرأ البند مكاناً مؤكداً للممارسة.
- **الترتيب** أولوية: المخالفات أولاً، ثم الشدة، ثم الوزن المنشور الأعلى (جداء أوزان المسار، Q-297
  البند 1) إن نُشرت أوزان الإطار كلها، ثم رمز البند طبيعياً، ثم النوع. ``order_basis`` يذكر أيهما طُبق؛
  لا وزن يُخترع، ولا تُحسب درجة.
- **المعرّف** ``uuid5`` من نسخة الإطار والنوع والموضع؛ لا يتغير بإعادة التشغيل ولا بتغير الشدة أو
  السبب أو الأدلة، فتُتابَع الفجوة عبر التشغيلات. نسخة إطار جديدة = معرّفات جديدة.
- **الإسناد:** ``evidence_item_ids`` للمعتمد وحده؛ المعلّق والمرفوض في ``sources`` مرجعاً لا سنداً.
"""  # noqa: E501 - جدول القواعد

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal, localcontext
from functools import partial
from typing import Annotated, Literal, cast
from uuid import UUID, uuid5

from pydantic import Field

from app.engines.api import Engine, EngineResult, EvidenceIds, Frozen, natural_key, union
from app.gap_engine.facts import (
    Code,
    CriterionFacts,
    EvidenceFacts,
    GapInputs,
    KpiFacts,
    KpiValue,
    Obligation,
    Suggestion,
)

GapType = Literal[
    "missing_evidence", "unapproved_evidence", "incomplete_results_period", "kpi_without_baseline",
    "kpi_without_methodology", "undocumented_practice", "partial_practice", "unsupported_claim",
    "existence_without_effectiveness",
]  # fmt: skip
"""ما يُنتجه هذا الإصدار. ``maturity_below_target`` و ``capability_missing`` و
``risk_above_threshold`` (02 C5) في العقد، ومصادرها في مهامها."""
Severity = Literal["high", "medium", "low"]
Reason = Literal[
    "requirements", "scope", "no_approved_evidence", "rejected_evidence", "not_improving",
    "no_results", "moved", "removed",
]  # fmt: skip
OrderBasis = Literal["published_weights", "code"]
SourceKind = Literal["framework_node", "evidence_requirement", "results_period", "evidence_item",
                     "kpi_series", "sop", "mandate", "claim", "organization_unit"]  # fmt: skip
NAMESPACE = UUID("6f0b7a52-5c1e-5d0f-9a57-0c5d3e1b7a10")
LEVELS: tuple[Severity, ...] = ("high", "medium", "low")
SEVERITY: dict[GapType, Severity] = {
    "missing_evidence": "high", "unsupported_claim": "high",
    "unapproved_evidence": "medium", "incomplete_results_period": "medium",
    "kpi_without_baseline": "medium", "kpi_without_methodology": "medium",
    "partial_practice": "medium", "existence_without_effectiveness": "medium",
    "undocumented_practice": "high",
}  # fmt: skip
"""شدة الفجوة على بند إلزامي [افتراض: سؤال في وصف الـ PR]. الممارسة غير الموثقة (Q-297) ``high``
بلا أرقام معتمدة، وتخففها قاعدتها إلى ``MEASURED`` أو ``DOCUMENTED``."""
MEASURED: Severity = "medium"
DOCUMENTED: Severity = "low"


class Source(Frozen):
    kind: SourceKind
    ref: Annotated[str, Field(min_length=1, max_length=100)]


class Gap(Frozen):
    id: UUID
    type: GapType
    severity: Severity
    violation: bool
    obligation: Obligation | None
    """الإلزام الفعلي للبند؛ ``None`` لفجوة على الإطار كله بلا بند."""
    node_id: UUID | None
    node_code: Code | None
    criterion_key: str | None
    requirement_id: UUID | None = None
    period: str | None = None
    subject: str | None = None
    """ما خصّ الفجوة غير المتطلب والفترة: مفتاح ممارسة أو ادعاء أو دليل."""
    reason: Reason | None = None
    intent_ar: str | None = None
    sources: Annotated[list[Source], Field(min_length=1)]
    evidence_item_ids: EvidenceIds
    suspended_evidence_ids: EvidenceIds = Field(default_factory=list)
    """المعتمدة الموقوفة التي سبّب إيقافها الفجوة؛ فارغة: الفجوة قائمة ولو احتُسبت."""
    suggestion: Suggestion | None = None
    """سبب اقتراح البند حين لم يؤكده إنسان؛ ``None`` لبند الفجوة فيه من سجل أو من ربط."""


class GapOutput(Frozen):
    framework_version_id: UUID
    gaps: list[Gap]
    by_type: dict[GapType, int]
    order_basis: OrderBasis = "code"


def period_key(period: str) -> tuple[int, int]:
    """(نهاية الفترة بالشهور، طولها): ترتيب زمني، والطول يميز السنة من النصف والربع والشهر."""
    year, _, part = period.partition("-")
    if not part:
        end, length = 12, 12
    elif part[0] in "HQ":
        length = 6 if part[0] == "H" else 3
        end = int(part[1]) * length
    else:
        end, length = int(part), 1
    return int(year) * 12 + end, length


def _for(requirement: UUID, e: EvidenceFacts) -> bool:
    return e.requirement_id == requirement


def improved(direction: str, values: Sequence[KpiValue], window: int) -> bool | None:
    """هل تحسن المؤشر بين أول وآخر فترة من آخر ``window`` فترات بطول آخر فترة نفسه؛ ``None`` إن لم
    تكفِ القيم للحكم. قيم بأطوال مختلفة (سنة وربع) لا تُقارن."""
    ordered = sorted(values, key=lambda v: period_key(v.period))
    if ordered:
        length = period_key(ordered[-1].period)[1]
        ordered = [v for v in ordered if period_key(v.period)[1] == length][-window:]
    if len(ordered) < window:
        return None
    first, last = ordered[0].value, ordered[-1].value
    return last > first if direction == "higher_is_better" else last < first


def reached(direction: str, target: Decimal | None, values: Sequence[KpiValue]) -> bool:
    """هل بلغت آخر قيمة مقيسة المستهدف؟ بلا مستهدف أو بلا قيمة: لا."""
    if target is None or not values:
        return False
    last = max(values, key=lambda v: period_key(v.period)).value
    return last >= target if direction == "higher_is_better" else last <= target


Ref = tuple[SourceKind, object]


class _Detector:
    """تشغيل واحد: فهارس اللقطة، ثم قاعدة لكل مصدر تضيف إلى ``found``."""

    def __init__(self, inputs: GapInputs) -> None:
        self.inputs = inputs
        self.version = inputs.coverage.framework_version_id
        self.nodes = {c.code: c for c in inputs.criteria}
        self.kpis = {k.evidence_item_id: k for k in inputs.kpis}
        self.items = {e.evidence_item_id: e for e in inputs.evidence}
        self.at: dict[UUID, list[EvidenceFacts]] = {}
        for e in (i for i in inputs.evidence if not i.sub_evidence):
            self.at.setdefault(e.node_id, []).append(e)
        self.found: list[Gap] = []

    def add(
        self, type_: GapType, node: CriterionFacts | None, sources: Iterable[Ref], *,
        requirement: UUID | None = None, period: str | None = None, subject: str | None = None,
        reason: Reason | None = None, cited: Iterable[UUID] = (),
        severity: Severity | None = None, suggestion: Suggestion | None = None,
    ) -> None:  # fmt: skip
        """``severity``: شدتها على بند إلزامي إن خالفت ``SEVERITY``."""
        obligation: Obligation | None = None
        severity = severity or SEVERITY[type_]
        if node is not None:
            obligation = node.obligation or "mandatory"
            if obligation == "advisory":
                severity = LEVELS[min(LEVELS.index(severity) + 1, len(LEVELS) - 1)]
        place = (self.version, type_, None if node is None else node.code, requirement, period,
                 subject)  # fmt: skip
        refs = [] if node is None else [Source(kind="framework_node", ref=str(node.node_id))]
        refs += [Source(kind=k, ref=str(r)) for k, r in sources]
        self.found.append(Gap(
            id=uuid5(NAMESPACE, "|".join("-" if p is None else str(p) for p in place)),
            type=type_, severity=severity, obligation=obligation,
            violation=obligation == "mandatory" and type_ != "undocumented_practice",
            node_id=None if node is None else node.node_id,
            node_code=None if node is None else node.code,
            criterion_key=None if node is None else node.criterion_key,
            intent_ar=None if node is None else node.intent_ar, requirement_id=requirement,
            period=period, subject=subject, reason=reason, sources=refs,
            evidence_item_ids=union([cited]), suggestion=suggestion,
        ))  # fmt: skip

    def ids(
        self, node: CriterionFacts, status: str, keep: Callable[[EvidenceFacts], bool]
    ) -> list[UUID]:
        return [e.evidence_item_id for e in self.at.get(node.node_id, [])
                if e.status == status and keep(e)]  # fmt: skip

    def coverage(self) -> None:
        """نواقص التغطية، والممارسة الجزئية بمتطلبات البند نفسه (الأصل لا يكرر فجوات أبنائه)."""
        for out in self.inputs.coverage.nodes:
            node = self.nodes[out.code]
            met = {r.requirement_id: r for r in out.requirements}
            for s in out.shortfalls:
                type_ = cast(GapType, s.type)  # نمط مفتوح في المحرك؛ نموذج ``Gap`` يتحقق منه
                if s.requirement_id is None:
                    self.add(type_, node, [("results_period", s.period)], period=s.period)
                    continue
                r = s.requirement_id
                pending = self.ids(node, "pending", partial(_for, r))
                cited = met[r].evidence_item_ids
                self.add(type_, node, [("evidence_requirement", r),
                                       *(("evidence_item", i) for i in (*cited, *pending))],
                         requirement=r, cited=cited)  # fmt: skip
            done = [r for r in out.requirements if r.satisfied]
            if done and len(done) < len(out.requirements):
                open_ = [r.requirement_id for r in out.requirements if not r.satisfied]
                cited = union(r.evidence_item_ids for r in done)
                self.add("partial_practice", node, [("evidence_requirement", i) for i in open_],
                         reason="requirements", cited=cited)  # fmt: skip

    def rejected(self) -> None:
        """متطلب (أو بند) كل ما قُدِّم له مرفوض: ادعاء قُدِّم ولم يسنده دليل معتمد ولا معلّق."""
        for node in self.nodes.values():
            groups: dict[UUID | None, list[EvidenceFacts]] = {}
            for e in self.at.get(node.node_id, []):
                groups.setdefault(e.requirement_id, []).append(e)
            for requirement, items in sorted(groups.items(), key=lambda g: str(g[0])):
                if all(e.status == "rejected" for e in items):
                    refs: list[Ref] = [("evidence_item", e.evidence_item_id) for e in items]
                    self.add("unsupported_claim", node, refs, requirement=requirement,
                             reason="rejected_evidence")  # fmt: skip

    def claims(self) -> None:
        for claim in self.inputs.claims:
            node = self.nodes[claim.node_code]
            known = [self.items[i] for i in claim.evidence_item_ids if i in self.items]
            cited = [e for e in known if e.status == "approved"]
            ids = [e.evidence_item_id for e in cited]
            refs: list[Ref] = [("claim", claim.claim_key)]
            refs += [("evidence_item", i) for i in claim.evidence_item_ids]
            if not cited:
                self.add("unsupported_claim", node, refs, subject=f"claim:{claim.claim_key}",
                         reason="no_approved_evidence")  # fmt: skip
                continue
            covered = {e.unit_id for e in cited}
            open_units = [u for u in claim.scope_unit_ids if u not in covered]
            if open_units:
                refs += [("organization_unit", u) for u in open_units]
                self.add("partial_practice", node, refs, subject=f"claim:{claim.claim_key}",
                         reason="scope", cited=ids)  # fmt: skip

    def kpi_definitions(self) -> None:
        """مؤشر قائم (معتمد أو معلّق) بلا خط أساس أو بلا منهجية. ما أعلنته التغطية لمتطلبه
        لا يتكرر."""
        told = {g.requirement_id for g in self.found if g.type == "kpi_without_baseline"}
        for node in self.nodes.values():
            for e in self.at.get(node.node_id, []):
                kpi = self.kpis.get(e.evidence_item_id)
                if kpi is None or e.status not in ("approved", "suspended", "pending"):
                    continue
                refs: list[Ref] = [
                    ("kpi_series", kpi.series_id), ("evidence_item", e.evidence_item_id),
                ]  # fmt: skip
                cited = [e.evidence_item_id] if e.status == "approved" else []
                subject = f"evidence:{e.evidence_item_id}"
                if not kpi.has_baseline and e.requirement_id not in told:
                    self.add("kpi_without_baseline", node, refs, requirement=e.requirement_id,
                             subject=subject, cited=cited)  # fmt: skip
                if not kpi.methodology_documented:
                    self.add("kpi_without_methodology", node, refs, requirement=e.requirement_id,
                             subject=subject, cited=cited)  # fmt: skip

    def measured(self, node: CriterionFacts) -> list[KpiFacts]:
        """مؤشرات البند المعتمدة التي لها قيمة مقيسة."""
        return [self.kpis[i] for i in self.ids(node, "approved", lambda e: e.kind != "file")
                if i in self.kpis and self.kpis[i].values]  # fmt: skip

    def effectiveness(self) -> None:
        for node in self.nodes.values():
            exists = self.ids(node, "approved", lambda e: e.kind == "file")
            series = self.measured(node)
            if not exists:
                continue
            trends = [improved(k.direction, k.values, self.inputs.trend_periods) for k in series]
            effective = any(trends) or any(reached(k.direction, k.target, k.values) for k in series)
            if not effective and any(t is not None for t in trends):
                self._ineffective(node, exists, series, "not_improving")
            expects = node.results_periods or any(r.type == "kpi_series" for r in node.requirements)
            if not series and expects:
                self._ineffective(node, exists, [], "no_results")

    def _ineffective(
        self, node: CriterionFacts, exists: list[UUID], series: list[KpiFacts], reason: Reason
    ) -> None:
        cited = [*exists, *(k.evidence_item_id for k in series)]
        refs: list[Ref] = [("kpi_series", k.series_id) for k in series]
        refs += [("evidence_item", i) for i in cited]
        self.add("existence_without_effectiveness", node, refs, reason=reason, cited=cited)

    def practices(self) -> None:
        for p in self.inputs.practices:
            kind, _, code = p.practice.partition(":")
            source: SourceKind = "sop" if kind == "sop" else "mandate"
            why = {s.node_code: s for s in p.suggestions}
            if p.candidate_node_codes:
                for c in p.candidate_node_codes:
                    if c in p.linked_node_codes:
                        continue
                    numbers = self.measured(self.nodes[c])
                    refs: list[Ref] = [(source, code)]
                    refs += [("kpi_series", k.series_id) for k in numbers]
                    self.add("undocumented_practice", self.nodes[c], refs, subject=p.practice,
                             cited=[k.evidence_item_id for k in numbers],
                             severity=MEASURED if numbers else None,
                             suggestion=why.get(c))  # fmt: skip
            elif not set(p.linked_node_codes) & set(self.nodes):
                self.add("undocumented_practice", None, [(source, code)], subject=p.practice)
        known = {c.node_id for c in self.inputs.criteria}
        for e in (i for n, items in self.at.items() if n not in known for i in items):
            if e.status in ("approved", "suspended"):
                i = e.evidence_item_id
                flag = next((f for f in ("moved", "removed") if f in e.review), None)
                self.add("undocumented_practice", None, [("evidence_item", i)],
                         subject=f"evidence:{i}", cited=[i] if e.status == "approved" else [],
                         reason=flag,
                         severity=DOCUMENTED)  # fmt: skip

    def detect(self) -> list[Gap]:
        for rule in (self.coverage, self.rejected, self.claims, self.kpi_definitions,
                     self.effectiveness, self.practices):  # fmt: skip
            rule()
        return self.found

    def held(self, gap: Gap) -> list[UUID]:
        """الأدلة الموقوفة في موضع الفجوة: أدلة الادعاء، أو متطلبها، أو بندها كله."""
        held = {i for i, e in self.items.items() if e.status == "suspended"}
        kind, _, key = (gap.subject or "").partition(":")
        if kind == "claim":
            claim = next(c for c in self.inputs.claims if c.claim_key == key)
            return union([held & set(claim.evidence_item_ids)])
        here = {i for i in held if self.items[i].node_id == gap.node_id}
        if gap.requirement_id is not None:
            here = {i for i in here if self.items[i].requirement_id == gap.requirement_id}
        return union([here])


def _detect(inputs: GapInputs) -> list[Gap]:
    """الفجوات، وما كان منها سيغيب لو احتُسب الموقوف يحمل أدلته الموقوفة (Q-298): المقارنة بالقواعد
    نفسها على اللقطة نفسها، فلا قاعدة ثانية لسبب الفجوة."""
    run = _Detector(inputs)
    gaps = run.detect()
    if inputs.coverage_with_suspended is None:
        return gaps
    evidence = [e.model_copy(update={"status": "approved"}) if e.status == "suspended" else e
                for e in inputs.evidence]  # fmt: skip
    whole = inputs.model_copy(update={"coverage": inputs.coverage_with_suspended,
                                      "evidence": evidence})  # fmt: skip
    stays = {g.id for g in _Detector(whole).detect()}
    return [g if g.id in stays else g.model_copy(update={"suspended_evidence_ids": run.held(g)})
            for g in gaps]  # fmt: skip


def shares(criteria: Sequence[CriterionFacts]) -> dict[str, Decimal]:
    """وزن كل بند من الإطار كله: جداء أوزان مساره. فارغ ما لم يُنشر وزن كل بند، فلا يُقارن موزون بغير
    موزون."""
    by_code = {c.code: c for c in criteria}
    if any(c.weight is None or c.parent_code not in {None, *by_code} for c in criteria):
        return {}
    out: dict[str, Decimal] = {}
    with localcontext(prec=100):  # بلا تقريب، كـ ``framework.leaf_weights``
        for c in criteria:
            share, up = c.weight or Decimal(0), c.parent_code
            while up is not None:
                share, up = share * (by_code[up].weight or 0) / 100, by_code[up].parent_code
            out[c.code] = share
    return out


def priority(gap: Gap, weights: Mapping[str, Decimal]) -> tuple[object, ...]:
    return (not gap.violation, LEVELS.index(gap.severity), gap.node_code is None,
            -weights.get(gap.node_code or "", Decimal(0)), natural_key(gap.node_code or ""),
            gap.type, str(gap.requirement_id), gap.period or "",
            gap.subject or "")  # fmt: skip


class GapDetect(Engine[GapInputs, GapOutput]):
    engine_id = "gap.detect"
    version = "1.4.0"  # 1.3.0: أساس التغطية في اللقطة؛ 1.4.0: البند المقترح والترتيب بالوزن المنشور
    determinism = "exact"
    inputs_model = GapInputs
    outputs_model = GapOutput

    def compute(self, inputs: GapInputs, seed: int | None) -> EngineResult[GapOutput]:
        weights = shares(inputs.criteria)
        gaps = sorted(_detect(inputs), key=partial(priority, weights=weights))
        counts = Counter(g.type for g in gaps)
        output = GapOutput(framework_version_id=inputs.coverage.framework_version_id, gaps=gaps,
                           by_type={t: counts[t] for t in sorted(counts)},
                           order_basis="published_weights" if weights else "code")  # fmt: skip
        keys = dict.fromkeys(f"{g.node_code or '*'}:{g.type}" for g in gaps)
        return EngineResult(output, tuple(keys))

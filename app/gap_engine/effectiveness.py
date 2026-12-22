"""محرك مراجعة فاعلية المؤشر ``kpi.effectiveness`` (C5 خلف S4، T-108-cont2؛ DS-03.R026، DS-06.R007؛
Q-301، Q-302).

لكل مؤشر **محتسب** بنود مسماة، ولكل بند حالته ومرجعه بطبعته وصفحته وأدلته. حتمي بلا نموذج، ولا درجة
فيه ولا وزن ولا عتبة ولا توقع نتيجة جائزة.

| الحالة | المعنى |
|---|---|
| ``met`` | في السجل ما يثبت البند |
| ``missing`` | للبند مكان في السجل، وهو فارغ أو لا يثبته |
| ``not_assessable`` | لا يُعرف: ينتظر إنساناً، أو لا يحفظه النظام، أو لا يكفي للحكم |

**فصل المراجع** (Q-302):
- ``general``: المرجعان العامان لجودة أي مؤشر، في كل إطار. نصيحة لا مخالفة: مصدرهما نفسه يقول إن
  استيفاء كل المعايير معاً غير ممكن عادة. و FABRIC يقبل المقارنة بفترات سابقة **أو** بجهة مماثلة.
- ``framework``: خصائص D إلى I من بطاقة أبوظبي، لإطار منظومة أبوظبي وحده (``CARDS``). غيره، ومنه
  أيزو والمبادرات التعاونية، لا يظهر فيه بند منها. إطار لا بطاقة له هنا يأخذ العام وحده.

**السقف:** بطاقة أبوظبي تجعل درجة D سقفاً لـ E إلى I. فما لم يؤكد إنسان ملاءمة المقياس لا يظهر بند
منها ``met`` بل ``not_assessable`` بسبب ``capped``. والناقص يبقى ناقصاً باسمه. لا سقف على العام.

**لا تناقض مع Q-297 البند 3:** هذه البنود ملاحظات مراجعة. المؤشر الذي بلغ مستهدفه لا فجوة عليه في
``gap.detect``، ولا يقال عنه هنا إنه غير فعال.

عدد فترات الحكم على الاستدامة هو ``gap_engine.effectiveness.periods`` القائم؛ لم يحدده أي مرجع،
فدونه البند غير قابل للتقييم لا ناقص.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field

from app.engines.api import Amount, Engine, EngineResult, EvidenceIds, Frozen, sorted_by, union
from app.evidence.api import EvidenceIndex
from app.framework.api import NodeRef, default_registry
from app.gap_engine.engine import reached
from app.gap_engine.facts import KpiValue
from app.gap_engine.sources import has_text
from app.gap_engine.watch import window

ENGINE = "kpi.effectiveness"
Card = Literal["adaep-model-2026-v2"]
CARDS: Mapping[str, Card] = {"adaep-model-2026-v2": "adaep-model-2026-v2"}
"""معرّف الدليل في سجل المراجع ← بطاقته (T-119). تشابه الاسم أو النوع لا يكفي لتطبيق بطاقة."""


def card_of(framework_code: str) -> Card | None:
    """بطاقة الإطار عبر دليله الذي يربطه السجل برمزه؛ إطار بلا دليل مسجل بلا بطاقة."""
    guide = default_registry().owner(framework_code)
    return None if guide is None else CARDS.get(guide.reference_id)


Aspect = Literal["relevance", "target_justification", "attribution", "benchmark"]
"""ما لا يُستنتج من السجل فيقرره إنسان."""
NEEDS_EVIDENCE: frozenset[str] = frozenset({"attribution", "benchmark"})
"""جوانب لا يكفي فيها قول الإنسان: دليل الخطط المنفذة، ودليل المقارنة."""
Item = Literal[
    "relevance", "definition", "unit", "source", "owner", "frequency", "baseline", "target",
    "target_justification", "attribution", "comparison",
    "metric_suitability", "metric_data", "learning", "target_ambition", "target_reached",
    "attribution_to_plans", "sustained_performance", "benchmarking",
]  # fmt: skip
Status = Literal["met", "missing", "not_assessable"]
Reason = Literal[
    "awaiting_confirmation", "not_confirmed", "not_recorded", "support_not_counted", "no_target",
    "no_values", "below_target", "past_periods", "similar_organisation", "no_comparison",
    "not_favourable", "not_held", "too_few_periods", "not_sustained", "sustained", "improving",
    "capped",
]  # fmt: skip
CAPPING: Item = "metric_suitability"
CAP = "D"


class Reference(Frozen):
    reference_id: str
    edition: str
    pages: str
    """الصفحة المطبوعة، كما في ``docs/inputs/reference-map.md``."""


RACER = Reference(reference_id="kpi-racer", edition="2025", pages="368-369")
FABRIC = Reference(reference_id="kpi-fabric", edition="2001", pages="17")
FABRIC_COMPARABLE = Reference(reference_id="kpi-fabric", edition="2001", pages="22")
FABRIC_TARGET = Reference(reference_id="kpi-fabric", edition="2001", pages="24")
ADAEP = Reference(reference_id="adaep-model-2026-v2", edition="Version 2, 2026", pages="25")


class Assessment(Frozen):
    aspect: Aspect
    confirmed: bool
    evidence_item_ids: EvidenceIds = Field(default_factory=list)
    """أدلته المحتسبة وقت التشغيل."""
    lapsed: bool = False
    """ذُكرت له أدلة ولم يعد أي منها محتسباً."""


class ReviewedKpi(Frozen):
    evidence_item_id: UUID
    series_id: UUID
    criterion_key: str = Field(min_length=3, max_length=61)
    node_code: str = Field(max_length=20)
    unit_id: UUID | None = None
    direction: Literal["higher_is_better", "lower_is_better"]
    target: Amount | None = None
    has_baseline: bool
    has_formula: bool
    has_source: bool
    has_owner: bool
    has_frequency: bool | None = None
    """``None``: العقد لا يحفظ الدورية، ولم يذكرها قرار تعارض."""
    values: Annotated[list[KpiValue], sorted_by("period")] = Field(default_factory=list)
    value_evidence_ids: EvidenceIds = Field(default_factory=list)
    baseline_evidence_ids: EvidenceIds = Field(default_factory=list)
    assessments: Annotated[list[Assessment], sorted_by("aspect")] = Field(default_factory=list)


class ReviewInputs(Frozen):
    card: Card | None = None
    kpis: Annotated[list[ReviewedKpi], Field(min_length=1), sorted_by("evidence_item_id")]
    trend_periods: int = Field(ge=2, le=12)


class Finding(Frozen):
    item: Item
    scope: Literal["general", "framework"]
    attribute: str | None = None
    """حرف الخاصية في بطاقة الإطار."""
    status: Status
    reason: Reason | None = None
    capped_by: str | None = None
    references: Annotated[list[Reference], Field(min_length=1)]
    evidence_item_ids: EvidenceIds


class KpiReview(Frozen):
    evidence_item_id: UUID
    series_id: UUID
    criterion_key: str
    node_code: str
    unit_id: UUID | None
    target_reached: bool | None
    """``None``: بلا مستهدف أو بلا قيمة."""
    findings: list[Finding]


class ReviewOutput(Frozen):
    reviews: list[KpiReview]


Verdict = tuple[Status, Reason | None, list[UUID]]


class _Kpi:
    """أحكام مؤشر واحد من حقائقه؛ كل دالة بند."""

    def __init__(self, kpi: ReviewedKpi, periods: int) -> None:
        self.k, self.periods = kpi, periods
        self.said = {a.aspect: a for a in kpi.assessments}
        self.me = [kpi.evidence_item_id]
        self.measured = union([self.me, kpi.value_evidence_ids])

    def recorded(self, present: bool, ids: Sequence[UUID] = ()) -> Verdict:
        return ("met", None, union([self.me, ids])) if present else ("missing", "not_recorded", [])

    def frequency(self) -> Verdict:
        if self.k.has_frequency is None:
            return "not_assessable", "not_held", []
        return self.recorded(self.k.has_frequency)

    def human(self, aspect: Aspect) -> Verdict:
        a = self.said.get(aspect)
        if a is None:
            return "missing", "not_recorded", []
        if a.lapsed or (a.confirmed and aspect in NEEDS_EVIDENCE and not a.evidence_item_ids):
            return "missing", "support_not_counted", []
        if not a.confirmed:
            return "missing", "not_confirmed", a.evidence_item_ids
        return "met", None, union([self.me, a.evidence_item_ids])

    def relevance(self) -> Verdict:
        if "relevance" not in self.said:
            return "not_assessable", "awaiting_confirmation", []
        status, reason, ids = self.human("relevance")
        if reason == "support_not_counted":  # تأكيد سقط سنده يُعاد، ولا يُقرأ رفضاً
            return "not_assessable", reason, ids
        return status, reason, ids

    def justification(self) -> Verdict:
        if self.k.target is None:
            return "missing", "no_target", []
        return self.human("target_justification")

    def reached(self) -> bool | None:
        if self.k.target is None or not self.k.values:
            return None
        return reached(self.k.direction, self.k.target, self.k.values)

    def target_reached(self) -> Verdict:
        if self.k.target is None:
            return "missing", "no_target", []
        done = self.reached()
        if done is None:
            return "not_assessable", "no_values", []
        return ("met", None, self.measured) if done else ("missing", "below_target", self.measured)

    def comparison(self) -> Verdict:
        """فترتان بالطول نفسه، أو جهة مماثلة سُجلت مقارنتها أياً كانت نتيجتها."""
        if len(window(self.k.values, 2)) == 2:  # noqa: PLR2004 - أقل ما تُقارن به فترة
            return "met", "past_periods", self.measured
        other = self.said.get("benchmark")
        if other is not None and other.evidence_item_ids:
            return "met", "similar_organisation", union([self.me, other.evidence_item_ids])
        return "missing", "no_comparison", []

    def data(self) -> Verdict:
        """المصدر الموثق شرط لموثوقية البيانات ولا يكفي: توقيت ورودها لا يحفظه النظام."""
        if not self.k.has_source:
            return "missing", "not_recorded", []
        return "not_assessable", "not_held", []

    def sustained(self) -> Verdict:
        """عالٍ في كل فترات النافذة، أو تحسن في كل خطوة منها."""
        span = window(self.k.values, self.periods)
        if len(span) < self.periods:
            return "not_assessable", "too_few_periods", []
        higher = self.k.direction == "higher_is_better"
        if all(reached(self.k.direction, self.k.target, [v]) for v in span):
            return "met", "sustained", self.measured
        steps = [(b.value - a.value) if higher else (a.value - b.value)
                 for a, b in zip(span, span[1:], strict=False)]  # fmt: skip
        if all(s > Decimal(0) for s in steps):
            return "met", "improving", self.measured
        return "missing", "not_sustained", self.measured

    def benchmarking(self) -> Verdict:
        status, reason, ids = self.human("benchmark")
        return status, "not_favourable" if reason == "not_confirmed" else reason, ids

    def general(self) -> list[Finding]:
        k = self.k
        rows: list[tuple[Item, Verdict, list[Reference]]] = [
            ("relevance", self.relevance(), [RACER, FABRIC]),
            ("definition", self.recorded(k.has_formula), [RACER, FABRIC]),
            ("unit", self.recorded(True), [RACER]),  # إلزامية في ``kpi-series``
            ("source", self.recorded(k.has_source), [RACER]),
            ("owner", self.recorded(k.has_owner), [RACER]),
            ("frequency", self.frequency(), [RACER]),
            ("baseline", self.recorded(k.has_baseline, k.baseline_evidence_ids), [RACER]),
            ("target", self.recorded(k.target is not None), [RACER, FABRIC_TARGET]),
            ("target_justification", self.justification(), [RACER]),
            ("attribution", self.human("attribution"), [RACER, FABRIC]),
            ("comparison", self.comparison(), [FABRIC_COMPARABLE]),
        ]
        return [Finding(item=i, scope="general", status=v[0], reason=v[1], references=refs,
                        evidence_item_ids=v[2]) for i, v, refs in rows]  # fmt: skip

    def adaep(self) -> list[Finding]:
        """خصائص D إلى I (الإنجليزي ص 25). G ثلاثة شروط في جملتها، فلكل شرط بنده."""
        unknown: Verdict = ("not_assessable", "not_held", [])
        rows: list[tuple[str, Item, Verdict]] = [
            ("D", "metric_suitability", self.relevance()),
            ("E", "metric_data", self.data()),
            ("F", "learning", unknown),
            ("G", "target_ambition", self.justification()),
            ("G", "target_reached", self.target_reached()),
            ("G", "attribution_to_plans", self.human("attribution")),
            ("H", "sustained_performance", self.sustained()),
            ("I", "benchmarking", self.benchmarking()),
        ]
        open_ = rows[0][2][0] == "met"
        out = []
        for letter, item, (status, reason, ids) in rows:
            capped = status == "met" and not open_ and item != CAPPING
            out.append(Finding(
                item=item, scope="framework", attribute=letter,
                status="not_assessable" if capped else status,
                reason="capped" if capped else reason, capped_by=CAP if capped else None,
                references=[ADAEP], evidence_item_ids=ids,
            ))  # fmt: skip
        return out


class KpiEffectiveness(Engine[ReviewInputs, ReviewOutput]):
    engine_id = ENGINE
    version = "1.0.0"
    determinism = "exact"
    inputs_model = ReviewInputs
    outputs_model = ReviewOutput

    def compute(self, inputs: ReviewInputs, seed: int | None) -> EngineResult[ReviewOutput]:
        reviews = []
        for k in inputs.kpis:
            kpi = _Kpi(k, inputs.trend_periods)
            findings = kpi.general() + (kpi.adaep() if inputs.card else [])
            reviews.append(KpiReview(
                evidence_item_id=k.evidence_item_id, series_id=k.series_id,
                criterion_key=k.criterion_key, node_code=k.node_code, unit_id=k.unit_id,
                target_reached=kpi.reached(), findings=findings,
            ))  # fmt: skip
        keys = dict.fromkeys(f"{f.item}:{f.status}" for r in reviews for f in r.findings)
        return EngineResult(ReviewOutput(reviews=reviews), tuple(sorted(keys)))


def review_inputs(
    index: EvidenceIndex, docs: Mapping[str, Mapping[str, Any]], nodes: Collection[NodeRef],
    said: Mapping[tuple[str, str], Sequence[Mapping[str, Any]]], trend_periods: int,
    agreed: Mapping[str, Mapping[str, Any]] | None = None, frequency_held: bool = False,
) -> dict[str, Any] | None:  # fmt: skip
    """لقطة المؤشرات **المحتسبة** على بنود النسخة المنشورة؛ ``None`` حين لا مؤشر. الموقوف لتغيّر نص
    بنده أو لتعارض أرقامه خارجها. ``index`` كل أدلة المستأجر، و ``said``: (الدليل، البند) ←
    أحكامه، و ``agreed``: دليل ← تعريف حسمه قرار تعارض، فيُقرأ مع منهجية السلسلة."""
    counted = set(index.frame.filter(index.frame["counted"])["id"])
    codes = {str(n.id): n.code for n in nodes}
    framework = next(iter(nodes)).framework_code
    rows = index.frame.filter(index.frame["counted"] & index.frame["id"].is_in(list(docs)))
    kpis = []
    for r in rows.sort("id").to_dicts():
        code, d = codes.get(r["subcriterion_id"]), docs[r["id"]]
        if code is None:
            continue
        ruled = (agreed or {}).get(r["id"], {})
        method = {**{k: v for k, v in ruled.items() if v}, **{
            k: v for k, v in (d.get("methodology") or {}).items() if v}}  # fmt: skip
        frequency = has_text(method, "frequency") or (False if frequency_held else None)
        base = d.get("baseline")
        assessments = []
        for a in said.get((r["id"], code), ()):
            live = sorted(set(a["evidence_item_ids"]) & counted)
            assessments.append({"aspect": a["aspect"], "confirmed": a["outcome"] == "confirmed",
                                "evidence_item_ids": live,
                                "lapsed": bool(a["evidence_item_ids"]) and not live})  # fmt: skip
        kpis.append({
            "evidence_item_id": r["id"], "series_id": d["id"], "node_code": code,
            "criterion_key": r["criterion_key"], "unit_id": r["unit_id"],
            "direction": d["direction"], "target": d.get("target"),
            "has_baseline": base is not None, "has_formula": has_text(method, "formula_ar"),
            "has_source": has_text(method, "source_ar"),
            "has_owner": has_text(method, "owner_unit_id") or bool(ruled.get("has_owner")),
            "has_frequency": frequency,
            "values": [{"period": v["period"], "value": v["value"]} for v in d["values"]],
            "value_evidence_ids": sorted(
                {v["source_evidence_item_id"] for v in d["values"]} & counted),
            "baseline_evidence_ids": [] if base is None else
            sorted({base["source_evidence_item_id"]} & counted),
            "assessments": assessments,
        })  # fmt: skip
    if not kpis:
        return None
    return {"card": card_of(framework), "kpis": kpis, "trend_periods": trend_periods}

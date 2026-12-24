"""مدخلات كل قيد من مصادرها (C31، T-205): خط الأساس المجمّد والمسارات المعتمدة من C25، وسلاسل
المؤشرات والأدلة من C4، والمرجعان من الدفتر. لا نسخ: يُعاد البناء من الطلب نفسه عند الاعتماد، فإن
تغير مصدر تغيرت المدخلات ورُفض الاعتماد.

**الوفر المباشر:** على آخر خط أساس مجمّد وحده، وبمسار معتمد قبل بدء الفترة. مسارات من خط أقدم تُرفض
(Q-330). كل رقم من خط الأساس مقيس ومربوط بدليل معتمد (Q-328 البند 10)، ومن خطوات الموظف وحدها: زمن
المتعامل ليس تكلفة على الجهة، وخطوة منفذها غير محدد لا تُخمَّن [افتراض].
وسلسلتا الزمن والعدد مربوطتان بالإجراء ربطاً معتمداً (Q-331 البند 6). وقبل أن تعتمد الجهة تكلفة ساعتها
يخرج القيد بالساعات وحدها، بلا مبلغ.
**تجنب التكلفة:** لمخرج هو دليل ملف معتمد، يوم اعتماده [افتراض]. لا ينتظر تكلفة
الساعة (Q-331 البند 2).
**الأثر المتتابع (DS-07.R007):** من وفر مباشر محتسب بمبلغ، على إجراءات بينها أضلاع. لكل ضلع معامل
وثقة ودليل معتمد وموضع المعامل فيه؛ لا معامل افتراضي.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.evidence.api import EvidenceInvalid, KpiPoint, counted_items, kpi_point, period_bounds
from app.identity.api import local_day
from app.measurement import record
from app.measurement.base import (
    RoiConflict,
    RoiInvalid,
    RoiNotFound,
    cited,
    only,
    text_field,
    uuid_field,
)
from app.policy.api import Operation, Subject
from app.shared.tenancy import Connection
from app.zero_bureaucracy.api import effective_paths, frozen_baseline

DIRECT, AVOIDANCE, CASCADE = "direct_saving", "cost_avoidance", "cascade"
HOUR_COST, MEDIAN = "hour_cost", "regional_median"
FIGURES = ("processing_minutes", "repetitions")
"""ما يدخل حساب الوفر من خط الأساس."""
LINKABLE = ("processing_minutes", "waiting_minutes", "repetitions")
"""ما يُربط بدليل. زمن الانتظار يُعرض بدليله ولا يصير ساعات عمل موفرة (Q-339)."""
SERIES = {"duration": "duration_series_id", "volume": "volume_series_id"}
SERIES_AR = "سلسلة الزمن بالساعات والأقل فيها أفضل، وسلسلة المعاملات بالعدد"
FIELDS = {
    DIRECT: ("procedure_id", "period", *SERIES.values(), "contributors", "coalitions"),
    AVOIDANCE: ("reference_key", "output_evidence_id"),
    CASCADE: ("source_entry_id", "edges"),
}  # fmt: skip


@dataclass(frozen=True)
class Built:
    engine_id: str
    inputs: Mapping[str, Any]
    first: date
    last: date
    claims: tuple[Operation, ...] = ()
    """الأثر المتتابع يطالب بما بلغه حسابه من إجراءات، فتُعرف بعده."""
    reference_id: UUID | None = None
    procedure_id: UUID | None = None
    baseline_version: int | None = None
    source_entry_id: UUID | None = None
    currency: str | None = None
    """عملة مصدر الأثر المتتابع؛ غيره عملته من مخرج محركه."""


def units_of(
    conn: Connection, subject: Subject, kind: str, body: Mapping[str, Any]
) -> tuple[UUID, ...]:
    """وحدات ما يمسه القيد، قبل أي رسالة عن محتواه. ما لا وحدة له يلزمه منحة المستأجر."""
    only(body, *FIELDS[kind])
    if kind == AVOIDANCE:
        found = counted_items(conn, [uuid_field(body, "output_evidence_id")])
        return tuple(i.unit_id for i in found.values() if i.unit_id is not None)
    if kind == DIRECT:
        return procedure_units(conn, subject, uuid_field(body, "procedure_id"))
    source = record.entry(conn, uuid_field(body, "source_entry_id"))
    each = [procedure_units(conn, subject, p)
             for p in sorted({p for edge in _edges(body) for p in edge[:2]}, key=str)]  # fmt: skip
    if source is None or not all(each):
        return ()
    return tuple({*source.unit_ids, *(u for units in each for u in units)})


def procedure_title(conn: Connection, subject: Subject, procedure_id: UUID) -> str:
    """اسم الإجراء من آخر خط أساس مجمّد له."""
    found = frozen_baseline(conn, subject.tenant_id, procedure_id)
    return "إجراء بلا خط أساس مجمّد" if found is None else str(found["title_ar"])


def procedure_units(conn: Connection, subject: Subject, procedure_id: UUID) -> tuple[UUID, ...]:
    """وحدة الإجراء في آخر خط أساس له؛ فارغة إن غاب، فلا يُكشف وجوده لمنحة إدارة."""
    found = frozen_baseline(conn, subject.tenant_id, procedure_id)
    return () if found is None else (UUID(found["unit_id"]),)


def build(
    conn: Connection, subject: Subject, kind: str, body: Mapping[str, Any], today: date
) -> Built:
    if kind == DIRECT:
        return _direct(conn, subject, body, today)
    return (_avoidance if kind == AVOIDANCE else _cascade)(conn, subject, body)


# --- الوفر المباشر ---


def _direct(conn: Connection, subject: Subject, body: Mapping[str, Any], today: date) -> Built:
    procedure_id, period = uuid_field(body, "procedure_id"), str(body.get("period"))
    try:
        first, last = period_bounds(period)
    except EvidenceInvalid as exc:
        raise RoiInvalid("period", exc.message) from None
    if last >= today:
        raise RoiConflict("period_open", "الفترة لم تنتهِ؛ لا وفر مقيس قبل نهايتها")
    baseline = latest_baseline(conn, subject, procedure_id)
    outputs = _outputs(conn, subject, procedure_id, baseline["version"], first)
    steps = _steps(conn, procedure_id, baseline)
    duration_id = uuid_field(body, "duration_series_id")
    if bare := unlinked(record.linked(conn, series_ids(body)), body):
        raise RoiConflict("series_not_linked", "سلسلة غير مربوطة بهذا الإجراء ربطاً معتمداً", bare)
    actual = _point(conn, duration_id, period, "duration_series_id", "hours")
    volume = _point(conn, uuid_field(body, "volume_series_id"), period, "volume_series_id",
                    "count")  # fmt: skip
    cost = record.effective(conn, HOUR_COST, HOUR_COST, first)
    ids = {UUID(i) for s in steps for i in s["evidence_item_ids"]}
    ids |= {*actual.evidence_item_ids, *volume.evidence_item_ids}
    cited(conn, subject, ids | ({cost.evidence_item_id} if cost else set()))
    priced = {} if cost is None else {"hour_cost": {
        "reference_id": str(cost.id), "value": cost.value, "currency": cost.currency,
        "evidence_item_ids": [str(cost.evidence_item_id)]}}  # fmt: skip
    return Built(
        "roi.direct_saving" if cost else "roi.hours_saved",
        {
            "procedure_id": str(procedure_id), "baseline_version": baseline["version"],
            "period": period, "outputs": outputs, "steps": steps,
            "actual_hours": _observed(actual), "volume": _observed(volume), **priced,
        },
        first, last,
        (Operation(f"procedure:{procedure_id}", first, last),
         Operation(f"series:{duration_id}", first, last)),
        cost.id if cost else None, procedure_id, baseline["version"],
    )  # fmt: skip


def latest_baseline(conn: Connection, subject: Subject, procedure_id: UUID) -> dict[str, Any]:
    found = frozen_baseline(conn, subject.tenant_id, procedure_id)
    if found is None:
        raise RoiNotFound("لا خط أساس مجمّداً لإجراء بهذا المعرّف")
    return found


def _outputs(
    conn: Connection, subject: Subject, procedure_id: UUID, version: int, first: date
) -> list[str]:
    """المسارات المعتمدة قبل بدء الفترة، من آخر خط أساس وحده (Q-330)."""
    paths = effective_paths(conn, procedure_id)
    if any(p["baseline_version"] != version for p in paths):
        raise RoiConflict("stale_baseline", "المسارات المعتمدة من خط أساس أقدم؛ أعد الفرز على آخر "
                          "خط مجمّد واعتمده")  # fmt: skip
    ready = [
        p["decision_id"]
        for p in paths
        if p["decided_at"] is not None
        and local_day(conn, subject.tenant_id, datetime.fromisoformat(p["decided_at"])) < first
    ]
    if not ready:
        raise RoiConflict("output_not_approved", "لا مسار معتمداً لهذا الإجراء قبل بدء الفترة؛ لا "
                          "يُحتسب وفر قبل اعتماد مخرجه")  # fmt: skip
    return sorted(ready)


def _steps(
    conn: Connection, procedure_id: UUID, baseline: Mapping[str, Any]
) -> list[dict[str, Any]]:
    unknown = [f"step:{s['step_no']}" for s in baseline["steps"]
               if s.get("performer", "unspecified") == "unspecified"]  # fmt: skip
    if unknown:
        raise RoiConflict("performer_unspecified", "منفذ الخطوة غير محدد، فلا يُعرف أن زمنها على "
                          "الجهة؛ حدده في خط أساس جديد", unknown)  # fmt: skip
    mine = [s for s in baseline["steps"] if s["performer"] == "employee"]
    if not mine:
        raise RoiConflict("no_employee_steps", "لا خطوة ينفذها موظف؛ لا تكلفة ساعات على الجهة")
    names = [(s["step_no"], m, s[m]) for s in mine for m in FIGURES]
    if bad := [f"step:{no}.{m}" for no, m, f in names if f["basis"] != "measured"]:
        raise RoiConflict("baseline_not_measured", "خط الأساس فيه رقم مقدّر أو ناقص؛ التقدير لا "
                          "يصير وفراً مقيساً", bad)  # fmt: skip
    links = record.figure_links(conn, procedure_id, baseline["version"])
    if bare := [f"step:{no}.{m}" for no, m, _ in names if (no, m) not in links]:
        raise RoiConflict("baseline_without_evidence", "رقم مقيس بلا دليل معتمد مربوط به؛ اربطه "
                          "أولاً", bare)  # fmt: skip
    return [
        {"step_no": s["step_no"], "minutes": str(s["processing_minutes"]["value"]),
         "repetitions": str(s["repetitions"]["value"]),
         "evidence_item_ids": sorted({str(links[(s["step_no"], m)]) for m in FIGURES})}
        for s in mine
    ]  # fmt: skip


def _point(conn: Connection, series_id: UUID, period: str, field: str, unit: str) -> KpiPoint:
    point = kpi_point(conn, series_id, period)
    if point is None:
        raise RoiInvalid(field, "لا قيمة لهذه السلسلة في الفترة")
    if point.unit != unit or (unit == "hours" and point.direction != "lower_is_better"):
        raise RoiInvalid(field, SERIES_AR)
    return point


def _observed(point: KpiPoint) -> dict[str, Any]:
    ids = sorted({str(i) for i in point.evidence_item_ids})
    return {"value": point.value, "evidence_item_ids": ids}


def series_ids(body: Mapping[str, Any]) -> list[UUID]:
    return [uuid_field(body, field) for field in SERIES.values()]


def unlinked(links: set[tuple[UUID, UUID, str]], body: Mapping[str, Any]) -> list[str]:
    """سلاسل طلب الوفر المباشر التي لا ربط معتمداً لها الآن بإجرائه ودورها."""
    procedure_id = uuid_field(body, "procedure_id")
    return [f"series:{body[field]}" for role, field in SERIES.items()
            if (procedure_id, uuid_field(body, field), role) not in links]  # fmt: skip


def contributors(body: Mapping[str, Any], output: Mapping[str, Any]) -> dict[str, Any] | None:
    """مدخل ``attribution.shapley``، أو ``None`` لقيد لا شريك فيه. قيمة التحالف الكامل هي الساعات
    المقيسة نفسها، فلا يرسلها أحد."""
    given, coalitions = body.get("contributors"), body.get("coalitions")
    if given is None and coalitions is None:
        return None
    if not isinstance(coalitions, list) or not isinstance(given, list):
        raise RoiInvalid("contributors", "قائمة مساهمين، ومعها قيم تحالفاتهم في coalitions")
    for item in given:
        if not isinstance(item, dict) or not isinstance(item.get("key"), str):
            raise RoiInvalid("contributors", "لكل مساهم key و name_ar")
        only(item, "key", "name_ar", "agent_id")
        text_field(item, "name_ar", 200)
    amount = output.get("amount")
    if Decimal(output["hours_saved"]) <= 0 or (amount is not None and Decimal(amount) <= 0):
        raise RoiConflict("nothing_to_share", "لا وفر موجباً يُوزَّع على المساهمين")
    players = [item["key"] for item in given]
    whole = {"members": players, "value": output["hours_saved"],
             "evidence_item_ids": output["evidence_item_ids"]}  # fmt: skip
    return {"players": players, "coalitions": [*coalitions, whole], "amount": amount}


# --- تجنب التكلفة ---


def _avoidance(conn: Connection, subject: Subject, body: Mapping[str, Any]) -> Built:
    output_id, key = uuid_field(body, "output_evidence_id"), str(body.get("reference_key"))
    output = counted_items(conn, [output_id]).get(output_id)
    if output is None or output.kind != "file" or output.sha256 is None:
        raise RoiConflict("output_not_approved", "المخرج دليل ملف معتمد يُحتسب الآن؛ لا تجنب تكلفة "
                          "قبل اعتماده")  # fmt: skip
    on = local_day(conn, subject.tenant_id, output.decided_at)
    median = record.effective(conn, MEDIAN, key, on)
    if median is None:
        raise RoiConflict("median_unset", "لا وسيط إقليمياً معتمداً بهذا المفتاح سارياً يوم اعتماد "
                          "المخرج")  # fmt: skip
    cited(conn, subject, [output_id, median.evidence_item_id])
    return Built(
        "roi.cost_avoidance",
        {
            "reference_id": str(median.id), "reference_key": key, "median": median.value,
            "tolerance": median.tolerance, "currency": median.currency,
            "median_evidence_ids": [str(median.evidence_item_id)],
            "output_evidence_ids": [str(output_id)],
        },
        on, on,
        (Operation(f"output:{output.sha256}", date.min, date.max),
         Operation(f"avoidance:{key}", date(on.year, 1, 1), date(on.year, 12, 31))),
        median.id,
    )  # fmt: skip


# --- الأثر المتتابع ---


def _edges(body: Mapping[str, Any]) -> list[tuple[UUID, UUID, Mapping[str, Any]]]:
    given = body.get("edges")
    if not isinstance(given, list) or not given or not all(isinstance(e, dict) for e in given):
        raise RoiInvalid("edges", "قائمة أضلاع أثر غير فارغة")
    for e in given:
        only(e, "source_procedure_id", "target_procedure_id", "coefficient", "confidence",
             "source_ar", "evidence_item_ids")  # fmt: skip
        text_field(e, "source_ar", 300)
        if e.get("coefficient") is None or e.get("confidence") is None:
            raise RoiInvalid("edges", "لكل ضلع معامل ومستوى ثقة؛ لا معامل افتراضي")
    return [(uuid_field(e, "source_procedure_id"), uuid_field(e, "target_procedure_id"), e)
            for e in given]  # fmt: skip


def _cited_ids(listed: Any) -> Iterable[UUID]:
    if not isinstance(listed, list) or not listed:
        raise RoiInvalid("evidence_item_ids", "كل ضلع أثر بدليل واحد على الأقل")
    return [uuid_field({"evidence_item_ids": i}, "evidence_item_ids") for i in listed]


def _cascade(conn: Connection, subject: Subject, body: Mapping[str, Any]) -> Built:
    source = record.entry(conn, uuid_field(body, "source_entry_id"))
    if source is None:
        raise RoiNotFound("لا قيد بهذا المعرّف")
    links = record.linked(conn, series_ids(source.request)) if source.kind == DIRECT else set()
    if (source.kind != DIRECT or source.status != "approved" or source.amount is None
            or source.amount <= 0 or unlinked(links, source.request)):  # fmt: skip
        raise RoiConflict("source_not_counted", "الأثر المتتابع يبدأ من وفر مباشر محتسب بمبلغ "
                          "موجب")  # fmt: skip
    edges = _edges(body)
    nodes = sorted({str(p) for a, b, _ in edges for p in (a, b)})
    for node in nodes:
        latest_baseline(conn, subject, UUID(node))
    cited(conn, subject, {*source.evidence_item_ids,
                          *(i for _, _, e in edges for i in _cited_ids(e.get("evidence_item_ids")))
                          })  # fmt: skip
    return Built(
        "graph.cascade",
        {
            "graph": {
                "nodes": [{"id": n, "kind": "procedure"} for n in nodes],
                "edges": [{"source": str(a), "target": str(b), "kind": "affects",
                           "coefficient": e["coefficient"], "confidence": e["confidence"],
                           "evidence_item_ids": e["evidence_item_ids"]} for a, b, e in edges],
            },
            "source": str(source.procedure_id),
            "impact": {"value": source.amount,
                       "evidence_item_ids": [str(i) for i in source.evidence_item_ids]},
        },
        source.from_date, source.to_date, source_entry_id=source.id, currency=source.currency,
    )  # fmt: skip


def claims(built: Built, output: Mapping[str, Any]) -> tuple[Operation, ...]:
    """ما يطالب به القيد. الأثر المتتابع يطالب بكل إجراء بلغه، فلا يُحتسب فوق وفره المباشر."""
    if built.source_entry_id is None:
        return built.claims
    reached = {n["node"] for n in output["nodes"]}
    idle = {n["id"] for n in built.inputs["graph"]["nodes"]} - reached - {built.inputs["source"]}
    if idle:
        raise RoiConflict("not_reached", "إجراء في الأضلاع لا يبلغه أثر المصدر", sorted(idle))
    if Decimal(output["total_downstream_impact"]) == 0:
        raise RoiConflict("no_impact", "لا أثر يبلغ إجراءً آخر من هذا المصدر")
    return tuple(Operation(f"procedure:{n}", built.first, built.last) for n in sorted(reached))

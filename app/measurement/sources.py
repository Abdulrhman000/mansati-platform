"""مدخلات كل قيد من مصادرها (C31، T-205): خط الأساس المجمّد والمسارات المعتمدة من C25، وسلاسل
المؤشرات والأدلة من C4، والمرجعان من الدفتر. لا نسخ: يُعاد البناء من الطلب نفسه عند الاعتماد، فإن
تغير مصدر تغيرت المدخلات ورُفض الاعتماد.

**الوفر المباشر:** على آخر خط أساس مجمّد وحده، وبمسار معتمد قبل بدء الفترة. مسارات من خط أقدم تُرفض
(Q-330). كل رقم من خط الأساس مقيس ومربوط بدليل معتمد (Q-328 البند 10)، ومن خطوات الموظف وحدها: زمن
المتعامل ليس تكلفة على الجهة، وخطوة منفذها غير محدد لا تُخمَّن [افتراض].
**تجنب التكلفة:** لمخرج هو دليل ملف معتمد، يوم اعتماده [افتراض].
لا قيد من أي نوع قبل أن تعتمد الجهة تكلفة ساعتها بمصدرها.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from app.evidence.api import EvidenceInvalid, KpiPoint, counted_items, kpi_point, period_bounds
from app.measurement import record
from app.measurement.base import RoiConflict, RoiInvalid, RoiNotFound, cited, only, uuid_field
from app.measurement.record import Reference
from app.policy.api import Operation, Subject
from app.shared.tenancy import Connection
from app.zero_bureaucracy.api import effective_paths, frozen_baseline

DIRECT, AVOIDANCE = "direct_saving", "cost_avoidance"
ENGINES = {DIRECT: "roi.direct_saving", AVOIDANCE: "roi.cost_avoidance"}
HOUR_COST, MEDIAN = "hour_cost", "regional_median"
FIGURES = ("processing_minutes", "repetitions")
FIELDS = {
    DIRECT: ("procedure_id", "period", "duration_series_id", "volume_series_id"),
    AVOIDANCE: ("reference_key", "output_evidence_id"),
}  # fmt: skip


@dataclass(frozen=True)
class Built:
    inputs: Mapping[str, Any]
    first: date
    last: date
    claims: tuple[Operation, ...]
    reference_id: UUID
    procedure_id: UUID | None = None
    baseline_version: int | None = None


def units_of(
    conn: Connection, subject: Subject, kind: str, body: Mapping[str, Any]
) -> tuple[UUID, ...]:
    """وحدات ما يمسه القيد، قبل أي رسالة عن محتواه. ما لا وحدة له يلزمه منحة المستأجر."""
    only(body, *FIELDS[kind])
    if kind == AVOIDANCE:
        found = counted_items(conn, [uuid_field(body, "output_evidence_id")])
        return tuple(i.unit_id for i in found.values() if i.unit_id is not None)
    return procedure_units(conn, subject, uuid_field(body, "procedure_id"))


def procedure_units(conn: Connection, subject: Subject, procedure_id: UUID) -> tuple[UUID, ...]:
    """وحدة الإجراء في آخر خط أساس له؛ فارغة إن غاب، فلا يُكشف وجوده لمنحة إدارة."""
    found = frozen_baseline(conn, subject.tenant_id, procedure_id)
    return () if found is None else (UUID(found["unit_id"]),)


def build(
    conn: Connection, subject: Subject, kind: str, body: Mapping[str, Any], today: date
) -> Built:
    if kind == DIRECT:
        return _direct(conn, subject, body, today)
    return _avoidance(conn, subject, body)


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
    outputs = _outputs(conn, procedure_id, baseline["version"], first)
    steps = _steps(conn, procedure_id, baseline)
    duration_id = uuid_field(body, "duration_series_id")
    actual = _point(conn, duration_id, period, "duration_series_id", "hours")
    volume = _point(conn, uuid_field(body, "volume_series_id"), period, "volume_series_id",
                    "count")  # fmt: skip
    cost = _hour_cost(conn, first)
    ids = {UUID(i) for s in steps for i in s["evidence_item_ids"]}
    cited(conn, subject, ids | {*actual.evidence_item_ids, *volume.evidence_item_ids,
                                cost.evidence_item_id})  # fmt: skip
    return Built(
        {
            "procedure_id": str(procedure_id), "baseline_version": baseline["version"],
            "period": period, "outputs": outputs, "steps": steps,
            "actual_hours": _observed(actual), "volume": _observed(volume),
            "hour_cost": {"reference_id": str(cost.id), "value": cost.value,
                          "currency": cost.currency,
                          "evidence_item_ids": [str(cost.evidence_item_id)]},
        },
        first, last,
        (Operation(f"procedure:{procedure_id}", first, last),
         Operation(f"series:{duration_id}", first, last)),
        cost.id, procedure_id, baseline["version"],
    )  # fmt: skip


def latest_baseline(conn: Connection, subject: Subject, procedure_id: UUID) -> dict[str, Any]:
    found = frozen_baseline(conn, subject.tenant_id, procedure_id)
    if found is None:
        raise RoiNotFound("لا خط أساس مجمّداً لإجراء بهذا المعرّف")
    return found


def _outputs(conn: Connection, procedure_id: UUID, version: int, first: date) -> list[str]:
    """المسارات المعتمدة قبل بدء الفترة، من آخر خط أساس وحده (Q-330)."""
    paths = effective_paths(conn, procedure_id)
    if any(p["baseline_version"] != version for p in paths):
        raise RoiConflict("stale_baseline", "المسارات المعتمدة من خط أساس أقدم؛ أعد الفرز على آخر "
                          "خط مجمّد واعتمده")  # fmt: skip
    ready = [p["decision_id"] for p in paths if p["decided_at"] is not None
             and _day(datetime.fromisoformat(p["decided_at"])) < first]  # fmt: skip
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
        raise RoiInvalid(field, "سلسلة الزمن بالساعات والأقل فيها أفضل، وسلسلة المعاملات بالعدد")
    return point


def _observed(point: KpiPoint) -> dict[str, Any]:
    ids = sorted({str(i) for i in point.evidence_item_ids})
    return {"value": point.value, "evidence_item_ids": ids}


def _hour_cost(conn: Connection, on: date) -> Reference:
    found = record.effective(conn, HOUR_COST, HOUR_COST, on)
    if found is None:
        raise RoiConflict("hour_cost_unset", "لم تعتمد الجهة تكلفة ساعة سارية في هذا التاريخ؛ لا "
                          "رقم مالي قبلها")  # fmt: skip
    return found


# --- تجنب التكلفة ---


def _avoidance(conn: Connection, subject: Subject, body: Mapping[str, Any]) -> Built:
    output_id, key = uuid_field(body, "output_evidence_id"), str(body.get("reference_key"))
    output = counted_items(conn, [output_id]).get(output_id)
    if output is None or output.kind != "file" or output.sha256 is None:
        raise RoiConflict("output_not_approved", "المخرج دليل ملف معتمد يُحتسب الآن؛ لا تجنب تكلفة "
                          "قبل اعتماده")  # fmt: skip
    on = _day(output.decided_at)
    _hour_cost(conn, on)
    median = record.effective(conn, MEDIAN, key, on)
    if median is None:
        raise RoiConflict("median_unset", "لا وسيط إقليمياً معتمداً بهذا المفتاح سارياً يوم اعتماد "
                          "المخرج")  # fmt: skip
    cited(conn, subject, [output_id, median.evidence_item_id])
    return Built(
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


def _day(moment: datetime) -> date:
    return moment.astimezone(UTC).date()

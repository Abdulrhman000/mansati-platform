"""حزمة أدلة التميز (C27 ← C31 و C3 و C5، T-207-cont؛ DS-07.R004، X-18): إطار منشور وأشهر انتهت.

- **قبل وبعد عبر الأشهر:** زمن المعاملة في خط الأساس وزمنها الفعلي وعددها، من سجل قرار كل قيد.
- **سجل الأثر:** كل قيد برقمه وسجل قراره وبصمتيه، بعد إعادة حسابه ومطابقة بصمته.
- **توزيع الأثر** على الخدمات (الإجراءات) والإدارات، كل نوع وعملة برقمه (Q-331).
- **الإطار:** البنود ومتطلبات أدلتها وفترات نتائجها كما نُشرت، والوزن بمرجعه وصفحته وحده.
  ما لا مصدر له يُسمى، ولا يُفترض وزن ولا قاعدة إثبات. لا درجة هنا ولا توقع لنتيجة.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.engines.api import natural_key
from app.evidence.api import period_bounds
from app.framework.api import NodeRef, cite
from app.organization.api import unit_place
from app.policy.api import Resource, Subject, require
from app.register.cards import STEP
from app.reports.export.content import citation_line, leaves
from app.reports.export.service import ExportInvalid, ExportRefused, ExportService, Scope
from app.reports.premium.sources import (
    MEASURED,
    Entry,
    Sources,
    closed,
    day_of,
    procedure_of,
    saving,
)
from app.reports.premium.story import Cell, Figure, Proposal, Refs, Story, Table, plain
from app.shared.tenancy import Connection
from app.zero_bureaucracy.api import frozen_baseline

MAX_MONTHS = 12
"""أطول مدة للحزمة [افتراض]."""
_MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
TYPES_AR = {"document": "مستند", "kpi_series": "سلسلة مؤشر"}
YES, NO = "نعم", "لا"
OWN_WEIGHT = "من أوزان الجهة لجائزتها الداخلية"
LACKS = {
    "weight_without_source": "لا وزن منشوراً بمرجعه وصفحته في النظام، فلا يُعرض وزن ولا يُقدَّر",
    "no_evidence_rule": "لا متطلب دليل منشوراً لهذا البند في النظام، فلا يُفترض له متطلب",
    "no_counted_evidence": "لا دليل معتمداً يُحتسب الآن على هذا البند",
    "no_measured_change": "لا وفر مباشراً محتسباً في المدة، فلا مقارنة قبل وبعد",
    "not_distributed": "قيد بلا إجراء، فلا يُنسب إلى خدمة ولا إدارة",
    "no_transaction_numbers": "الدفتر يحفظ عدد المعاملات بدليله، ولا يحفظ رقم كل معاملة",
}


def pack(
    src: Sources, exports: ExportService, conn: Connection, subject: Subject, framework_id: UUID,
    months: tuple[str, str], now: datetime,
) -> Story:  # fmt: skip
    if not all(_MONTH.fullmatch(m) for m in months):
        raise ExportInvalid("invalid_period", "الشهر بصيغة 2026-03")
    first, last = period_bounds(months[0])[0], period_bounds(months[1])[1]
    span = (last.year - first.year) * 12 + last.month - first.month + 1
    if not 1 <= span <= MAX_MONTHS:
        raise ExportInvalid("invalid_period", f"مدة الحزمة من شهر إلى {MAX_MONTHS} شهراً")
    scope = exports.scope(conn, subject, framework_id, "")
    story, entries = closed(src, conn, subject, first, last, "المدة", now)
    story.subject_id = framework_id
    head = scope.header
    story.details = [("الإطار", head.framework), ("رمز الإطار", head.code),
                     ("نسخة الإطار", str(head.version_no)), *story.details]  # fmt: skip
    story.references = head.references
    story.context.insert(0, _requirements(story, scope))
    story.evidence.append(_evidence(story, exports, conn, subject, framework_id, scope))
    if entries:
        story.evidence.append(_register(src, conn, subject, entries))
    _change(story, conn, subject, entries)
    _distribution(story, conn, subject, entries)
    return story


# --- الإطار كما نُشر ---


def _lacks(story: Story, code: str, about: str) -> None:
    story.lacks(code, about, LACKS[code])


def _named(node: NodeRef) -> str:
    return f"{node.code} {node.title_ar}"


def _ordered(scope: Scope) -> list[NodeRef]:
    return sorted(scope.nodes, key=lambda n: natural_key(n.code))


def _requirements(story: Story, scope: Scope) -> Table:
    rows: list[tuple[Cell, ...]] = []
    for node in leaves(scope.nodes):
        if not node.requirements:
            _lacks(story, "no_evidence_rule", _named(node))
        for r in node.requirements:
            rows.append((_named(node), r.description_ar, TYPES_AR[r.type],
                         YES if r.requires_baseline else NO,
                         "، ".join(node.results_periods) or None))  # fmt: skip
    head = ("البند", "متطلب الدليل كما نُشر", "نوعه", "يلزمه خط أساس", "فترات النتائج")
    return Table(head, rows, (3, 4, 1, 1, 2))


def _evidence(
    story: Story, exports: ExportService, conn: Connection, subject: Subject, framework_id: UUID,
    scope: Scope,
) -> Table:  # fmt: skip
    """كل بند بوزنه من مرجعه، وأدلته المعتمدة المحتسبة الآن."""
    held: dict[str, list[str]] = {}
    for item in exports.counted(conn, subject, framework_id):
        held.setdefault(item["evidence"]["subcriterion_id"], []).append(item["evidence"]["id"])
    ends = {n.id for n in leaves(scope.nodes)}
    sourced = any(n.published_weight is not None for n in scope.nodes)
    if not sourced:
        _lacks(story, "weight_without_source", scope.header.framework)
    rows: list[tuple[Cell, ...]] = []
    for node in _ordered(scope):
        weight = _weight(node, scope)
        if sourced and weight is None:
            _lacks(story, "weight_without_source", _named(node))
        found = tuple(held.get(str(node.id), ()))
        if node.id in ends and not found:
            _lacks(story, "no_counted_evidence", _named(node))
        rows.append((_named(node), weight, Refs(found) if found else None))
    return Table(("البند", "الوزن ومصدره المنشور", "أدلته المعتمدة"), rows, (4, 4, 2))


def _weight(node: NodeRef, scope: Scope) -> str | None:
    weight, source = node.published_weight, node.weight_source
    if weight is None:
        return None
    if source is None:
        return f"{plain(weight)}، {OWN_WEIGHT}"
    cited = cite(source.reference_id, source.page, source.edition, registry=scope.registry)
    return f"{plain(weight)}، {citation_line(cited)}"


# --- الأثر ---


def _register(
    src: Sources, conn: Connection, subject: Subject, entries: Sequence[Entry]
) -> Table:  # fmt: skip
    rows: list[tuple[Cell, ...]] = []
    for e in entries:
        if not src.ledger.verification(conn, subject, UUID(e["id"]))["reproduced"]:
            raise ExportRefused("not_reproduced", "إعادة حساب قيد لم تعطِ بصمته المحفوظة",
                                [{"code": "not_reproduced", "message_ar": "بصمة لا تطابق",
                                  "text": e["id"]}])  # fmt: skip
        proof = e["proof"]
        rows.append((e["id"], day_of(conn, subject, e["decided_at"]), proof["decision_record_id"],
                     proof["input_hash"], proof["output_hash"]))  # fmt: skip
    head = ("رقم القيد", "يوم الاعتماد", "سجل القرار", "بصمة المدخلات", "بصمة المخرج")
    return Table(head, rows, (5, 2, 5, 5, 5))


def _change(story: Story, conn: Connection, subject: Subject, entries: Sequence[Entry]) -> None:
    """صف لكل خدمة وشهر، وبطاقات المسارات التي أنتجت التغيير."""
    direct = [e for e in entries if e["kind"] == "direct_saving"]
    if not direct:
        _lacks(story, "no_measured_change", "المقارنة قبل وبعد")
        return
    _lacks(story, "no_transaction_numbers", "أرقام المعاملات المفردة")
    rows: list[tuple[Cell, ...]] = []
    seen: dict[str, str] = {}
    for e in sorted(direct, key=lambda e: (procedure_of(conn, subject, e), e["from"])):
        name, inputs, output = procedure_of(conn, subject, e), e["proof"]["inputs"], e["proof"]
        base = [i for s in inputs["steps"] for i in s["evidence_item_ids"]]
        month = f"{e['from']} إلى {e['to']}"

        def figure(
            key: str, claim: str, path: str, value: Any, unit: str, evidence: Sequence[str],
            about: str = f"{name}، {month}", proof: Mapping[str, Any] = output,
        ) -> Figure:  # fmt: skip
            return story.figure(key, f"{about}: {claim}", MEASURED, unit, 4,
                                [(proof, path, Decimal(str(value)))], evidence)  # fmt: skip

        actual, volume, found = inputs["actual_hours"], inputs["volume"], output["output"]
        rows.append((
            name, month,
            figure("before", "زمن المعاملة في خط الأساس", "output.baseline_hours",
                   found["baseline_hours"], "ساعة", base),
            figure("after", "زمن المعاملة الفعلي", "output.actual_hours", found["actual_hours"],
                   "ساعة", actual["evidence_item_ids"]),
            figure("volume", "عدد المعاملات", "inputs.volume.value", volume["value"], "معاملة",
                   volume["evidence_item_ids"]),
        ))  # fmt: skip
        seen.update({i: name for i in inputs["outputs"] if i not in seen})
    head = ("الخدمة", "المدة", "قبل", "بعد", "عدد المعاملات")
    story.effect.append(Table(head, rows, (4, 3, 2, 2, 2)))
    story.proposals += [Proposal(STEP, UUID(i), name) for i, name in seen.items()]


def _distribution(
    story: Story, conn: Connection, subject: Subject, entries: Sequence[Entry]
) -> None:
    """مجموع قيود كل خدمة، ثم كل إدارة تملك خدماتها. قيد بلا إجراء يبقى في المجموع ويُسمى."""
    services: dict[str, list[Entry]] = {}
    units: dict[str, list[Entry]] = {}
    for e in entries:
        if e["procedure_id"] is None:
            _lacks(story, "not_distributed", f"{e['kind_ar']}، {e['from']} إلى {e['to']}")
            continue
        services.setdefault(f"خدمة {procedure_of(conn, subject, e)}", []).append(e)
        units.setdefault(_unit(conn, subject, e), []).append(e)
    for name, mine in [*sorted(services.items()), *sorted(units.items())]:
        saving(story, mine, name)


def _unit(conn: Connection, subject: Subject, e: Entry) -> str:
    require(subject, "org.read", Resource("org_graph", subject.tenant_id))
    base = frozen_baseline(conn, subject.tenant_id, UUID(e["procedure_id"]), e["baseline_version"])
    place = None if base is None else unit_place(conn, UUID(base["unit_id"]))
    return "إدارة غير معروفة" if place is None else f"إدارة {place.code} {place.name_ar}"

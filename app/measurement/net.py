"""الوفر الصافي بعد خصم تكلفة تشغيل النماذج (C31، T-205-cost؛ DS-07.R003، Q-332).

لا صافي إلا بثلاثة معاً: وفر مقيس محتسب بمبلغ، واستدعاءات مربوطة بالإجراء في فترته، ومراجع معتمدة
لما يلزمها (تكلفة النموذج المحلي، وسعر غيره، وسعر الصرف). أو بإقرار معتمد بدليل أن الإجراء لا يستعمل
نموذجاً، ما دام لم يُشغَّل له نموذج قط (Q-339، ``statements.py``). وإلا يبقى الوفر «قبل خصم
تكلفة تشغيل النماذج» بسبب كل ناقص. ما لا صلة له يُعدّ ولا يُوزَّع. والمراجع هي السارية يوم
بدء الفترة، كتكلفة الساعة.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.evidence.api import counted_items
from app.measurement import record, statements
from app.measurement.record import Reference, RoiEntry
from app.measurement.sources import DIRECT
from app.model_gateway.api import LinkedCall, linked_calls, model_ran, unattributed
from app.shared.tenancy import Connection

LOCAL_COST, EXCHANGE, PRICE = "local_model_cost", "exchange_rate", "model_price"
ENGINE, STATED_ENGINE = "roi.net_saving", "roi.net_without_model"
PRICED_ENGINE = "roi.net_priced"
"""حين يكون في الاستدعاءات نموذج غير محلي بسعره المعتمد (T-205-link)."""
RECORDED = "roi.net_saving_recorded"
"""مقترح ``audit-event`` 1.43.0؛ حساب الصافي وحده ينتظره."""
NET_AR = "صافٍ بعد خصم تكلفة تشغيل النماذج المربوطة"
STATED_AR = "صافٍ بلا تكلفة نماذج، بإقرار معتمد أن الإجراء لا يستعمل نموذجاً"
"""نص وسمه [يراجعه المالك]."""
MISSING_AR = {
    "entry_not_counted": "القيد غير محتسب الآن",
    "no_amount": "الوفر ساعات بلا مبلغ",
    "no_linked_calls": "لا استدعاء نموذج مربوطاً بهذا الإجراء في الفترة، ولا إقرار معتمداً بأنه"
    " لا يستعمل نموذجاً",
    "statement_void": "سقط إقرار أن الإجراء لا يستعمل نموذجاً: شُغّل له نموذج",
    "statement_lapsed": "دليل إقرار أن الإجراء لا يستعمل نموذجاً لم يعد يُحتسب",
    "usage_unknown": "استدعاء مربوط لم يُسجل استهلاكه من التوكنز",
    "price_unknown": "استدعاء مربوط بلا سعر مسجل",
    "price_unapproved": "سعر النموذج غير المحلي من إعداد التوجيه، بلا مرجع معتمد بدليل",
    "local_cost_unset": "لا تكلفة تشغيل معتمدة للنموذج المحلي سارية في بدء الفترة",
    "exchange_rate_unset": "لا سعر صرف معتمداً سارياً في بدء الفترة",
    "reference_lapsed": "دليل مرجع التكلفة لم يعد يُحتسب",
    "not_computed": "المدخلات مكتملة ولم يُحسب الصافي بها بعد",
}
SHOWN = 20
"""أكثر ما يُسمى من سجلات تحت سبب واحد؛ ``count`` عددها كلها."""


@dataclass(frozen=True)
class Net:
    model_cost: Decimal
    amount: Decimal
    currency: str
    decision_record_id: UUID
    statement_id: UUID | None = None
    """الإقرار الذي قام مقام الاستدعاءات."""


@dataclass
class Gathered:
    missing: list[dict[str, Any]] = field(default_factory=list)
    inputs: dict[str, Any] = field(default_factory=dict)
    engine: str = ENGINE
    statement_id: UUID | None = None
    evidence: set[UUID] = field(default_factory=set)
    """أدلة المراجع أو الإقرار وحدها؛ أدلة الوفر فُحصت مع القيد."""

    def lacks(self, code: str, items: list[str] | None = None) -> None:
        found = items or []
        self.missing.append({"code": code, "message_ar": MISSING_AR[code], "items": found[:SHOWN],
                             "count": len(found)})  # fmt: skip


def gather(conn: Connection, e: RoiEntry, counts: bool) -> Gathered:
    """مدخلات الصافي من مصادرها الآن، أو كل ما ينقصها."""
    g = Gathered()
    if e.amount is None or e.currency is None or not counts:
        g.lacks("entry_not_counted" if not counts else "no_amount")
        return g
    assert e.procedure_id is not None  # noqa: S101 - وفر مباشر دائماً بإجرائه (0056)
    calls = linked_calls(conn, "procedure_id", e.procedure_id, e.from_date, e.to_date)
    if not calls:
        _stated(conn, e, e.procedure_id, g)
        return g
    if silent := [f"invocation:{c.id}" for c in calls if c.tokens is None]:
        g.lacks("usage_unknown", silent)
    prices = {m: record.effective(conn, PRICE, m, e.from_date)
              for m in sorted({c.model for c in calls if not _local(c)})}  # fmt: skip
    unset_price = [c for c in calls if not _local(c) and prices[c.model] is None]
    if bare := [f"invocation:{c.id}" for c in unset_price if _unpriced(c)]:
        g.lacks("price_unknown", bare)
    if unproven := [f"invocation:{c.id}" for c in unset_price if not _unpriced(c)]:
        g.lacks("price_unapproved", unproven)  # رقم بلا دليل لا يدخل رقماً معروضاً (Q-337)
    priced = {m: r for m, r in prices.items() if r is not None}
    local = None
    if any(_local(c) for c in calls):
        local = record.effective(conn, LOCAL_COST, LOCAL_COST, e.from_date)
        if local is None:
            g.lacks("local_cost_unset")
    used = {c.currency for c in unset_price if c.currency} | {r.currency for r in priced.values()}
    used |= {local.currency} if local else set()
    rates: dict[str, Reference | None] = {
        base: record.effective(conn, EXCHANGE, pair(base, e.currency), e.from_date)
        for base in sorted(used - {e.currency})
    }
    if unset := [pair(base, e.currency) for base, r in rates.items() if r is None]:
        g.lacks("exchange_rate_unset", unset)
    references = {base: r for base, r in rates.items() if r is not None}
    cited = (*references.values(), *priced.values(), *([local] if local else []))
    g.evidence = {r.evidence_item_id for r in cited}
    if lost := sorted(map(str, g.evidence - set(counted_items(conn, g.evidence)))):
        g.lacks("reference_lapsed", [f"evidence:{i}" for i in lost])
    if g.missing:
        return g
    g.inputs = {
        **_gross(e),
        "calls": [{"id": str(c.id), "local": True, "tokens": c.tokens} for c in calls],
        "local_cost": None if local is None else _cited(local),
        "rates": [{**_cited(r), "base": base} for base, r in references.items()],
    }  # fmt: skip
    if priced:  # محرك مستقل، فبصمات الصافي المحلي وحده باقية
        g.engine = PRICED_ENGINE
        g.inputs["calls"] = [{"id": str(c.id), "model": None if _local(c) else c.model,
                              "input_tokens": c.input_tokens, "output_tokens": c.output_tokens}
                             for c in calls]  # fmt: skip
        g.inputs["prices"] = [{**_cited(r), "model": m, "output_value": r.output_value}
                              for m, r in priced.items()]  # fmt: skip
    return g


def _gross(e: RoiEntry) -> dict[str, Any]:
    return {
        "entry_id": str(e.id), "gross": e.amount, "currency": e.currency,
        "gross_record_id": str(e.decision_record_id),
        "evidence_item_ids": [str(i) for i in e.evidence_item_ids],
        "first": e.from_date.isoformat(), "last": e.to_date.isoformat(),
    }  # fmt: skip


def _stated(conn: Connection, e: RoiEntry, procedure_id: UUID, g: Gathered) -> None:
    """لا استدعاء في الفترة. صمت السجل لا يكفي: يلزم إقرار معتمد قائم، بلا استدعاء في أي يوم."""
    found = statements.approved(conn, procedure_id)
    if found is None:
        g.lacks("no_linked_calls")
    elif model_ran(conn, procedure_id):
        g.lacks("statement_void", [f"statement:{found.id}"])
    elif not counted_items(conn, [found.evidence_item_id]):
        g.lacks("statement_lapsed", [f"evidence:{found.evidence_item_id}"])
    else:
        g.engine, g.statement_id, g.evidence = STATED_ENGINE, found.id, {found.evidence_item_id}
        g.inputs = {**_gross(e), "statement_id": str(found.id),
                    "statement_evidence_ids": [str(found.evidence_item_id)]}  # fmt: skip


def pair(base: str, currency: str) -> str:
    """مفتاح سعر الصرف: كم من ``currency`` تساوي وحدة من ``base``."""
    return f"{base}_{currency}".lower()


def _local(c: LinkedCall) -> bool:
    return c.adapter_class == "local"


def _unpriced(c: LinkedCall) -> bool:
    """سعر صفر في التوجيه يعني سعراً لم يُضبط، لا استدعاءً مجانياً."""
    return not _local(c) and c.tokens is not None and (
        c.cost is None or c.currency is None or (c.cost == 0 and c.tokens > 0))  # fmt: skip


def _cited(r: Reference) -> dict[str, Any]:
    return {"reference_id": str(r.id), "value": r.value, "currency": r.currency,
            "evidence_item_ids": [str(r.evidence_item_id)]}  # fmt: skip


# --- الحفظ (migrations/0062) ---


def latest(conn: Connection, entry_id: UUID) -> Net | None:
    row = conn.execute(
        "SELECT model_cost, amount, currency, decision_record_id, no_model_statement_id"
        " FROM measurement.net_savings WHERE entry_id = %s ORDER BY seq DESC LIMIT 1", (entry_id,)
    ).fetchone()  # fmt: skip
    return None if row is None else Net(*row)


def add(conn: Connection, tenant_id: UUID, entry_id: UUID, n: Net, by: UUID, now: datetime) -> None:
    conn.execute(
        "INSERT INTO measurement.net_savings (tenant_id, entry_id, model_cost, amount, currency,"
        " decision_record_id, no_model_statement_id, created_by, created_at)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            tenant_id,
            entry_id,
            n.model_cost,
            n.amount,
            n.currency,
            n.decision_record_id,
            n.statement_id,
            by,
            now,
        ),
    )


# --- العرض ---


def net_view(n: Net | None, missing: list[dict[str, Any]]) -> dict[str, Any]:
    """الصافي بوسمه، أو ``null`` بأسبابه. لا صفر مكان ما لم يُحسب."""
    return {
        "amount": None if n is None else str(n.amount),
        "model_cost": None if n is None else str(n.model_cost),
        "currency": None if n is None else n.currency,
        "label_ar": None if n is None else NET_AR if n.statement_id is None else STATED_AR,
        "no_model_statement_id": None
        if n is None or n.statement_id is None
        else str(n.statement_id),
        "decision_record_id": None if n is None else str(n.decision_record_id),
        "missing": missing,
    }


def calls_view(conn: Connection, first: date, last: date) -> dict[str, int]:
    """ما لم يُنسب إلى إجراء في المدة على مستوى الجهة: عدد وحده، ولا يُخصم بتقدير."""
    found = unattributed(conn, first, last)
    return {"unlinked": found.unlinked, "agent_only": found.agent_only}


def total(entries: list[RoiEntry], nets: Mapping[UUID, dict[str, Any]]) -> dict[str, Any]:
    """مجموع الصافي لعملة حين يكون لكل قيودها المقيسة صافٍ؛ مجموع بعضها يُقارن خطأً بالوفر كله."""
    mine = [e for e in entries if e.kind == DIRECT]
    lacking = [{"entry_id": str(e.id), "codes": [m["code"] for m in nets[e.id]["missing"]]}
               for e in mine if nets[e.id]["amount"] is None]  # fmt: skip
    ready = bool(mine) and not lacking

    def add_up(name: str) -> str | None:
        if not ready:
            return None
        return str(sum((Decimal(nets[e.id][name]) for e in mine), Decimal("0.00")))

    return {"amount": add_up("amount"), "model_cost": add_up("model_cost"),
            "label_ar": "، و".join(dict.fromkeys(nets[e.id]["label_ar"] for e in mine))
            if ready else None, "missing": lacking}  # fmt: skip

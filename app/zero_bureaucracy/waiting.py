"""مسارات الخطوات التي تنتظر قرار القارئ (صندوق الاعتماد، C30؛ T-211-cont، T-211-studio).

ما يعرضه من آخر خط أساس مجمّد وآخر فرز عليه، بقراءة واحدة لكل جدول مهما كثرت الإجراءات. والقواعد التي
تمنع اعتماد الحذف أو الدمج (صاحب A وشاغل وظيفته ومرجع موافقته) هنا، ويسألها مسار البت نفسه.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from functools import cache, partial
from typing import Any
from uuid import UUID

from app.identity.api import local_day
from app.organization.api import Holder, holder_on, sop_outlines, step_accountables
from app.policy.api import Awaiting, Deciding, Subject
from app.shared.tenancy import Connection
from app.zero_bureaucracy import record
from app.zero_bureaucracy import triage_record as store
from app.zero_bureaucracy.base import ZbConflict, resource_of
from app.zero_bureaucracy.triage_record import Decision, Run, StoredRules
from app.zero_bureaucracy.view import text_or_none

DECIDE = "zb.decision.approve"
NEEDS_ACCOUNTABLE = frozenset({"eliminate", "merge"})


def accountable(held: UUID | None) -> UUID:
    if held is None:
        raise ZbConflict("accountable_missing", "الحذف والدمج يلزمهما صاحب A في RACI لهذه الخطوة؛ "
                         "سجّله في دليل الإجراء أو راجعه")  # fmt: skip
    return held


def holding(held: Holder | None, user_id: UUID) -> UUID:
    """الربط المعتمد الذي يثبت أن ``user_id`` هو صاحب A يوم القرار."""
    if held is None:
        raise ZbConflict("accountable_vacant", "وظيفة صاحب A لهذه الخطوة شاغرة يوم القرار: لا "
                         "مستخدم مربوط بها ربطاً معتمداً؛ سجّل الربط واعتمده أولاً")  # fmt: skip
    if held.user_id != user_id:
        raise ZbConflict("not_the_holder", "اعتماد الحذف أو الدمج لصاحب A نفسه، وحسابك غير مربوط "
                         "بوظيفته يوم القرار؛ لا تُسجل موافقة باسم غير صاحبها")  # fmt: skip
    return held.id


def reference_chars(rules: Sequence[StoredRules], run: Run) -> Any:
    """طول المرجع الأدنى في نسخة القواعد التي فُرز بها."""
    used = next(r for r in rules if r.id == run.ruleset_id)
    return used.content["thresholds"]["reference_chars"]["value"]


def steps_waiting(
    conn: Connection, subject: Subject, rules: Sequence[StoredRules], now: datetime
) -> Awaiting:
    """``conn`` داخل ``tenant_scope``. قرار الصلاحية بوحدة الإجراء، فيُسأل مرة لكل وحدة."""
    out, deciding = Awaiting(), Deciding(subject, DECIDE)
    open_steps = store.pending(conn)
    runs = {k: r for k, r in store.latest_runs(conn).items() if r.id in open_steps}
    rows = {r.id: r for r in record.procedures(conn).values() if r.id in runs}
    baselines = {k: frozen[-1] for k, v in record.versions(conn, rows).items()
                 if (frozen := [i for i in v if i.frozen])}  # fmt: skip
    current = {k: r for k, r in runs.items()
               if k in baselines and baselines[k].version == r.version}  # fmt: skip
    sops = sop_outlines(conn, [rows[k].code for k in current], with_steps=False)
    titles = record.step_titles(conn, [baselines[k].id for k in current])
    owners = step_accountables(conn, [s.id for s in sops.values()])
    day = local_day(conn, subject.tenant_id, now)
    holder = cache(partial(_holder, conn, day))

    def blocked(held: UUID | None) -> str | None:
        """ما يمنع القارئ من اعتماد الحذف أو الدمج الآن؛ وله الرفض."""
        try:
            holding(holder(accountable(held)), subject.user_id)
        except ZbConflict as exc:
            return exc.message
        return None

    def item(d: Decision, run: Run) -> dict[str, Any]:
        base, sop = baselines[run.procedure_id], sops.get(rows[run.procedure_id].code)
        step = titles[base.id, d.step_no]
        position, why, least = None, None, None
        if d.path in NEEDS_ACCOUNTABLE:
            position = None if sop is None else owners.get((sop.id, d.step_no, step))
            why = blocked(position)
            least = reference_chars(rules, run)
            if least is None and why is None:
                why = "طول مرجع الموافقة غير محدد في قواعد الفرز"
        return {"id": str(d.id), "since": run.run_at.isoformat(), "path": d.path,
                "title_ar": f"{base.title_ar}، الخطوة {d.step_no}: {step}",
                "accountable_position_id": text_or_none(position),
                "reference_chars": None if least is None else int(Decimal(least)),
                "approval_blocked_ar": why}  # fmt: skip

    for procedure_id, run in current.items():
        row = rows[procedure_id]
        sop = sops.get(row.code)
        unit = sop.unit_id if row.sop_id is not None and sop is not None else row.unit_id
        verdict = deciding.verdict(
            unit, partial(resource_of, conn, subject, row, sop), [run.run_by]
        )
        for d in open_steps[run.id]:
            out.add(verdict, partial(item, d, run))
    return out


def _holder(conn: Connection, day: Any, position_id: UUID) -> Holder | None:
    return holder_on(conn, position_id, day)

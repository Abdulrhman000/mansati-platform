"""منفذ ``EvidenceLookup`` للمدقق الرقمي من سجل الأدلة (C4 ← C7؛ Q-233؛ CLAUDE.md §3.1؛ DS-01.R004).

``LedgerLookup.facts(tenant_id, ids)`` يقرأ الأدلة المطلوبة في مستأجرها وحده (``tenant_scope`` و
RLS)
على اتصاله الخاص، ويعيد لكل دليل موجود:
- ``status``: حالته، إلا المعتمد الذي لا يُحتسب فلا يُسند إليه (PC-004): ``superseded`` إن حل محله
  بديل، و ``suspended`` إن تغيّر نص بنده ولم يُراجع بعد (Q-298).
- ``values``: لدليل سلسلة المؤشر قيمها وخط أساسها مطبّعة كما يطبّع المدقق الرقم (أرقام غربية بلا أصفار
  زائدة)؛ ``None`` لدليل الملف (القيمة تُطابق بمراجعة بشرية: PC-005).

ما ليس في المستأجر لا يُعاد (PC-003)، ولا يُقرأ ملف خام ولا عنوان.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from decimal import Decimal
from uuid import UUID

from app.drafting.api import EvidenceFacts
from app.evidence.record import suspended_sql
from app.shared.tenancy import Connection, tenant_scope

_FACTS = f"""
SELECT i.id, i.status, i.superseded_by IS NOT NULL, {suspended_sql("i")}, i.kind, s.baseline_value,
       coalesce(array_agg(v.value) FILTER (WHERE v.value IS NOT NULL), '{{}}')
  FROM evidence.items i
  LEFT JOIN evidence.kpi_series s ON s.id = i.kpi_series_id
  LEFT JOIN evidence.kpi_values v ON v.series_id = i.kpi_series_id
 WHERE i.id = ANY(%s)
 GROUP BY i.id, i.status, i.superseded_by, i.kind, s.baseline_value
"""  # noqa: S608 - شرط ثابت من هذا السياق، والقيم معاملات


def canonical(value: str) -> str:
    """كـ ``canonical`` في المدقق: القيمة العشرية بلا أصفار زائدة."""
    return format(Decimal(value).normalize(), "f")


class LedgerLookup:
    def __init__(self, connect: Callable[[], Connection]) -> None:
        self._connect = connect

    def facts(self, tenant_id: UUID, ids: Collection[UUID]) -> Mapping[UUID, EvidenceFacts]:
        if not ids:
            return {}
        with self._connect() as conn, tenant_scope(conn, tenant_id):
            rows = conn.execute(_FACTS, (sorted(ids),)).fetchall()
        out: dict[UUID, EvidenceFacts] = {}
        for item_id, status, superseded, suspended, kind, baseline, values in rows:
            state = "superseded" if superseded else "suspended" if suspended else status
            found = None
            if kind == "kpi_series":
                found = frozenset(
                    canonical(v) for v in [*values, *([baseline] if baseline else [])]
                )
            out[item_id] = EvidenceFacts(item_id, state, found)
        return out

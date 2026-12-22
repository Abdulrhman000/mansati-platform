"""منفذ ``EvidenceLookup`` للمدقق الرقمي من سجل الأدلة (C4 ← C7؛ Q-233؛ CLAUDE.md §3.1؛ DS-01.R004).

``LedgerLookup.facts(tenant_id, ids)`` يقرأ الأدلة المطلوبة في مستأجرها وحده (``tenant_scope`` و
RLS)
على اتصاله الخاص، ويعيد لكل دليل موجود:
- ``status``: حالته، إلا المعتمد الذي لا يُحتسب فلا يُسند إليه (PC-004): ``superseded`` إن حل محله
  بديل، و ``suspended`` إن تغيّر نص بنده ولم يُراجع بعد (Q-298)، و ``disputed`` إن كان رقمه محل تعارض
  لم يحسمه إنسان، و ``not_adopted`` إن حُسم التعارض لسلسلة غيره (T-116-cont).
- ``values``: لدليل سلسلة المؤشر قيمها وخط أساسها مطبّعة كما يطبّع المدقق الرقم (أرقام غربية بلا أصفار
  زائدة)؛ ``None`` لدليل الملف (القيمة تُطابق بمراجعة بشرية: PC-005).
- ``refused``: لدليل الملف (وكل ربط به) القيم التي استندت إليه وهي مجمدة أو خسرت القرار: لا يدخل رقم
  متعارض من باب ملفه. ``name``: الاسم الساري لمؤشر أُعيدت تسميته بقرار.

ما ليس في المستأجر لا يُعاد (PC-003)، ولا يُقرأ ملف خام ولا عنوان.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from decimal import Decimal
from uuid import UUID

from app.drafting.api import EvidenceFacts
from app.evidence.record import disputed_sql, not_adopted_sql, renamed_sql, suspended_sql
from app.shared.tenancy import Connection, tenant_scope

_FACTS = f"""
SELECT i.id, i.status, i.superseded_by IS NOT NULL, {suspended_sql("i")}, i.kind, s.baseline_value,
       {disputed_sql("i")}, {not_adopted_sql("i")}, ({renamed_sql("i.kpi_series_id")}),
       coalesce(array_agg(v.value) FILTER (WHERE v.value IS NOT NULL), '{{}}')
  FROM evidence.items i
  LEFT JOIN evidence.kpi_series s ON s.id = i.kpi_series_id
  LEFT JOIN evidence.kpi_values v ON v.series_id = i.kpi_series_id
 WHERE i.id = ANY(%s)
 GROUP BY i.id, i.status, i.superseded_by, i.kind, i.kpi_series_id, s.baseline_value
"""  # noqa: S608 - شرط ثابت من هذا السياق، والقيم معاملات


_REFUSED = """
SELECT i.id, s.value, s.canonical, d.conflict_id IS NULL
  FROM evidence.items i
  JOIN evidence.items f ON f.id = coalesce(i.linked_from_id, i.id)
    OR f.linked_from_id = coalesce(i.linked_from_id, i.id)
  JOIN evidence.conflict_sources s ON s.cited_evidence_id = f.id
  LEFT JOIN evidence.conflict_decisions d ON d.conflict_id = s.conflict_id
 WHERE i.id = ANY(%s) AND i.kind = 'file' AND (d.conflict_id IS NULL OR (
       d.outcome = 'merge' AND NOT EXISTS (
           SELECT 1 FROM evidence.conflict_sources a
            WHERE a.conflict_id = s.conflict_id AND a.evidence_id = d.adopted_evidence_id
              AND a.period = s.period AND a.canonical = s.canonical)))
"""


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
            blocked: dict[UUID, dict[str, str]] = {}
            for item_id, value, key, is_open in conn.execute(_REFUSED, (sorted(ids),)).fetchall():
                state = "disputed" if is_open else "not_adopted"
                for v in (canonical(value), key.partition(":")[2]):  # 0.85 و 85%
                    if blocked.setdefault(item_id, {}).get(v) != "disputed":
                        blocked[item_id][v] = state
        out: dict[UUID, EvidenceFacts] = {}
        for row in rows:
            item_id, status, superseded, suspended, kind, baseline, disputed, lost, name, values = (
                row
            )
            held = ("superseded", superseded), ("not_adopted", lost), ("disputed", disputed)
            state = next(
                (s for s, yes in (*held, ("suspended", suspended)) if yes), status
            )  # fmt: skip
            found = None
            if kind == "kpi_series":
                found = frozenset(
                    canonical(v) for v in [*values, *([baseline] if baseline else [])]
                )
            out[item_id] = EvidenceFacts(item_id, state, found, blocked.get(item_id, {}), name)
        return out

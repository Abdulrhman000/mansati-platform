"""عدستا الاستشاري (C23، T-115؛ DS-03.R011، DS-03.R022، DS-03.R025): ما يراه وكيل استشاري، حتمياً.

- ``micro``: داخل وحدة واحدة وما تحتها. ``macro``: عبر الوحدات.
- **الصلاحية** صلاحية الإنسان الطالب: كل جدول يُقرأ من سياقه بفاعله، وما لا يملكه حالته
  ``not_permitted`` لا فارغ. ثم تقصره وحدة الوكيل.
- **جداول لا محادثة** (DS-03.R025): المتخصص والاستشاري يتبادلان هذه الجداول والحدث
  ``gap.run_completed``. الأعمدة معلنة في ``COLUMNS``: معرّفات ورموز وأعداد وتواريخ، بلا عنوان ولا
  وصف ولا اسم شخص، فلا قناة لنص حر.
- كل جدول يُبنى حين يُطلب، مرة واحدة للعدسة.

فجوة بلا دليل ولا وحدة في مصادرها (متطلب لم يُقدَّم له شيء) لا وحدة لها، فلا تظهر في ``micro``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cached_property
from typing import Any, Literal
from uuid import UUID

from app.advisor.base import Ports
from app.evidence.api import EvidenceIndex
from app.framework.api import NodeRef
from app.gap_engine.api import GapNotFound, confirmed_places
from app.organization.api import unit_path
from app.policy.api import PermissionDenied, Resource, Subject, authorize
from app.shared.tenancy import Connection

Lens = Literal["micro", "macro"]
TableStatus = Literal["ok", "not_permitted", "no_data"]
COLUMNS: Mapping[str, tuple[str, ...]] = {
    "units": ("unit_id", "code", "parent_id"),
    "links": ("from_unit_id", "kind", "to_unit_id"),
    "evidence": ("evidence_id", "criterion_key", "node_code", "unit_id", "kind",
                 "evidence_date"),
    "kpis": ("series_id", "evidence_id", "criterion_key", "node_code", "unit_id", "metric_key",
             "measure", "direction", "target"),
    "kpi_values": ("series_id", "period", "value"),
    "gaps": ("gap_id", "type", "severity", "criterion_key", "node_code", "node_id", "reason",
             "period", "evidence_ids", "decision_record_id"),
    "coverage": ("node_code", "node_id", "covered", "evidence_ids"),
}  # fmt: skip


@dataclass(frozen=True)
class Table:
    name: str
    status: TableStatus
    rows: tuple[dict[str, Any], ...] = ()

    def document(self) -> dict[str, Any]:
        return {"name": self.name, "status": self.status, "columns": list(COLUMNS[self.name]),
                "rows": [dict(r) for r in self.rows]}  # fmt: skip


def metric_key(name_ar: str, measure: str, direction: str) -> str:
    """مفتاح المؤشر نفسه عبر الوحدات: بصمة اسمه ووحدة قياسه واتجاهه، فلا يخرج الاسم في الجدول."""
    text = "|".join((" ".join(name_ar.split()), measure.strip(), direction))
    return "metric:" + hashlib.sha256(text.encode()).hexdigest()[:16]


class LensView:
    def __init__(
        self, conn: Connection, subject: Subject, ports: Ports, lens: Lens, framework_id: UUID,
        nodes: list[NodeRef], unit_id: UUID | None = None, ip: str | None = None,
    ) -> None:  # fmt: skip
        """داخل ``tenant_scope``. ``unit_id`` إلزامي لـ ``micro``، و ``None`` لـ ``macro``."""
        self._conn, self._subject, self._ports, self._ip = conn, subject, ports, ip
        self.lens, self.framework_id, self.unit_id = lens, framework_id, unit_id
        self._nodes = nodes
        self._tables: dict[str, Table] = {}
        self._builders: dict[str, Callable[[], list[dict[str, Any]]]] = {
            "units": self._units, "links": self._links, "evidence": self._evidence,
            "kpis": self._kpis, "kpi_values": self._kpi_values, "gaps": self._gaps,
            "coverage": self._coverage,
        }  # fmt: skip

    def table(self, name: str) -> Table:
        if name not in self._tables:
            self._tables[name] = self._build(name)
        return self._tables[name]

    def document(self) -> dict[str, Any]:
        unit = None if self.unit_id is None else str(self.unit_id)
        return {"lens": self.lens, "framework_id": str(self.framework_id), "unit_id": unit,
                "tables": [self.table(n).document() for n in COLUMNS]}  # fmt: skip

    def _build(self, name: str) -> Table:
        try:
            rows = self._builders[name]()
        except PermissionDenied:
            return Table(name, "not_permitted")
        except GapNotFound:
            return Table(name, "no_data")
        columns = set(COLUMNS[name])
        for row in rows:
            if set(row) != columns:  # عمود غير معلن قناة لم تُراجع
                raise ValueError(f"أعمدة غير معلنة في جدول {name}")
        return Table(name, "ok" if rows else "no_data", tuple(rows))

    # --- المصادر ---

    @cached_property
    def _org(self) -> dict[str, Any]:
        graph: dict[str, Any] = self._ports.org.graph(
            self._conn, self._subject, root=self.unit_id, ip=self._ip
        )
        return graph

    def _units(self) -> list[dict[str, Any]]:
        return [{"unit_id": u["id"], "code": u["code"], "parent_id": u.get("parent_id")}
                for u in self._org["units"]]  # fmt: skip

    def _links(self) -> list[dict[str, Any]]:
        return [{c: k[c] for c in COLUMNS["links"]} for k in self._org["links"]]

    @cached_property
    def _index(self) -> list[dict[str, Any]]:
        """بيانات أدلة هذا الإطار الوصفية (كل الحالات) في نطاق الفاعل ثم في الوحدة."""
        keys = {n.criterion_key for n in self._nodes}
        index = EvidenceIndex.load(self._conn, self._ports.evidence.settings.index)
        allowed: dict[tuple[str, str | None], bool] = {}
        rows = []
        for row in index.restrict(sorted(keys)).frame.sort("id").to_dicts():
            group = (row["criterion_key"], row["unit_id"])
            if group not in allowed:
                allowed[group] = self._visible(*group)
            if allowed[group]:
                rows.append(row)
        return rows

    def _visible(self, key: str, unit: str | None) -> bool:
        path = None if unit is None else unit_path(self._conn, UUID(unit))
        if self.unit_id is not None and str(self.unit_id) not in (path or ()):
            return False
        resource = Resource("evidence", self._subject.tenant_id, criterion_id=key, unit_path=path)
        return authorize(self._subject, "evidence.read", resource).allowed

    def _evidence(self) -> list[dict[str, Any]]:
        codes = {str(n.id): n.code for n in self._nodes}
        return [{"evidence_id": r["id"], "criterion_key": r["criterion_key"],
                 "node_code": codes.get(r["subcriterion_id"]), "unit_id": r["unit_id"],
                 "kind": r["kind"],
                 "evidence_date": None if r["evidence_date"] is None
                 else r["evidence_date"].isoformat()}
                for r in self._index if r["counted"]]  # fmt: skip

    @cached_property
    def _series(self) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        """(صف دليله، وثيقة ``kpi-series``) لكل مؤشر معتمد حالي في العدسة."""
        ids = {r["id"]: r["kpi_series_id"] for r in self._index}
        rows = [r for r in self.table("evidence").rows if r["kind"] == "kpi_series"]
        docs = self._ports.evidence.series_batch(
            self._conn, self._subject, [UUID(ids[r["evidence_id"]]) for r in rows])  # fmt: skip
        return [(r, docs[ids[r["evidence_id"]]]["series"]) for r in rows]

    def _kpis(self) -> list[dict[str, Any]]:
        return [
            {"series_id": d["id"], "evidence_id": r["evidence_id"],
             "criterion_key": r["criterion_key"], "node_code": r["node_code"],
             "unit_id": r["unit_id"], "direction": d["direction"], "measure": d["unit"],
             "metric_key": metric_key(d["name_ar"], d["unit"], d["direction"]),
             "target": d.get("target")}
            for r, d in self._series
        ]  # fmt: skip

    def _kpi_values(self) -> list[dict[str, Any]]:
        return [{"series_id": d["id"], "period": v["period"], "value": v["value"]}
                for _, d in self._series for v in d["values"]]  # fmt: skip

    @cached_property
    def _latest(self) -> dict[str, Any]:
        latest: dict[str, Any] = self._ports.gaps.latest(
            self._conn, self._subject, self.framework_id
        )
        return latest

    def _gaps(self) -> list[dict[str, Any]]:
        rows = []
        mine = {r["id"] for r in self._index} if self.unit_id is not None else set()
        for g in confirmed_places(self._latest):
            refs = {s["ref"] for s in g["sources"] if s["kind"] == "evidence_item"}
            if self.unit_id is not None and not mine & (refs | set(g["evidence_item_ids"])):
                continue
            rows.append({"gap_id": g["id"], "evidence_ids": list(g["evidence_item_ids"]),
                         **{c: g[c] for c in COLUMNS["gaps"]
                            if c not in ("gap_id", "evidence_ids")}})  # fmt: skip
        return rows

    def _coverage(self) -> list[dict[str, Any]]:
        """بنود مقاسة لا أبناء لها. التغطية على الإطار كله، فلا جدول لها في ``micro``."""
        if self.unit_id is not None:
            return []
        leaves = [(s["subcriterion_id"], s) for c in self._latest["coverage"]["criteria"]
                  for s in c["subcriteria"]]  # fmt: skip
        leaves += [(c["criterion_id"], c) for c in self._latest["coverage"]["criteria"]
                   if not c["subcriteria"]]  # fmt: skip
        summary = self._latest["coverage_summary"]  # بند بلا رقم لأن أجزاءه بلا أوزان يبقى ظاهراً
        own = dict.fromkeys(summary["covered_codes"], True)
        own |= dict.fromkeys(summary["uncovered_codes"], False)
        return [{"node_code": n["code"], "node_id": i,
                 "covered": own[n["code"]] if n["coverage"] is None else n["coverage"] == "1.0000",
                 "evidence_ids": list(n["evidence_item_ids"])}
                for i, n in leaves if n["coverage"] is not None or n["code"] in own]  # fmt: skip

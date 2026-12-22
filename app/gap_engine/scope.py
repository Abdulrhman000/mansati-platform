"""ما يراه القارئ من تشغيل الفجوات (C5، T-108-cont2؛ DS-06.R007، DS-02.R001؛ Q-303 البند 5).

- منحة المستأجر ترى الكل، ومنحة المعيار فجوات معيارها (كما كانت).
- **منحة الإدارة** ترى فجوة وحدتها وما تحتها. وحدة الفجوة من سجلاتها: وحدة الممارسة، وإلا وحدات
  أدلتها (المحتسب والمعلّق والموقوف) ووحدات نطاق الادعاء. تُعرض حين تقع **كلها** في نطاقه، وفجوة بلا
  وحدة (متطلب لم يُقدَّم له شيء) ليست لإدارة بعينها فلا تُعرض. وفجوة ممارسته التي تستند إلى مؤشر
  خارج نطاقه تُعرض بلا معرّفه.
  وكذلك مراجعة مؤشر وحدته.
- التغطية وأعدادها للمعيار كله، فلا تُعرض لمن نطاقه إدارة وحدها.

القرار من ``authorize`` لكل وحدة مرة واحدة؛ لا قاعدة نطاق ثانية هنا.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from app.engines.api import DecisionRecord
from app.organization.api import unit_path
from app.policy.api import PermissionDenied, Resource, ScopeKind, Subject, authorize
from app.shared.tenancy import Connection

ACTION, RESOURCE = "gap.read", "gap"


class Reader:
    def __init__(self, conn: Connection, subject: Subject, keys: Sequence[str]) -> None:
        """يرفع ``PermissionDenied`` لمن لا يرى شيئاً: لا مستأجر ولا معيار في الإطار ولا إدارة."""
        self._conn, self._subject = conn, subject
        self._units: dict[str, bool] = {}
        tenant = authorize(subject, ACTION, Resource(RESOURCE, subject.tenant_id))
        self.keys: set[str] | None = None if tenant.allowed else {
            k for k in keys
            if authorize(subject, ACTION,
                         Resource(RESOURCE, subject.tenant_id, criterion_id=k)).allowed
        }  # fmt: skip
        granted = {g.scope.id for g in subject.grants if g.scope.kind is ScopeKind.DEPARTMENT}
        self.by_unit = self.keys is not None and any(self.unit(u) for u in sorted(granted))
        if self.keys is not None and not self.keys and not self.by_unit:
            raise PermissionDenied(tenant)

    def unit(self, unit_id: str | None) -> bool:
        if unit_id is None:
            return False
        if unit_id not in self._units:
            path = unit_path(self._conn, UUID(unit_id))
            resource = Resource(RESOURCE, self._subject.tenant_id, unit_path=path)
            self._units[unit_id] = (
                path is not None and authorize(self._subject, ACTION, resource).allowed
            )
        return self._units[unit_id]

    def sees(self, key: str | None, unit_id: str | None = None) -> bool:
        return self.keys is None or key in self.keys or (self.by_unit and self.unit(unit_id))

    def practices(self, record: DecisionRecord) -> set[str]:
        """ممارسات وحدات القارئ. سجل قبل ``gap.detect`` 1.4.0 بلا وحدة، فلا يُنسب."""
        if not self.by_unit:
            return set()
        return {p["practice"] for p in record.inputs["practices"] if self.unit(p.get("unit_id"))}

    def gaps(self, record: DecisionRecord) -> list[dict[str, Any]]:
        """فجوات السجل التي يراها القارئ، بترتيبها."""
        found: list[dict[str, Any]] = record.output["gaps"]
        if self.keys is None:
            return found
        units = {e["evidence_item_id"]: e["unit_id"] for e in record.inputs["evidence"]}
        series = {k["series_id"]: k["evidence_item_id"] for k in record.inputs["kpis"]}
        mine = self.practices(record)
        out = []
        for g in found:
            if g["criterion_key"] in self.keys:
                out.append(g)
            elif self.by_unit and g["subject"] in mine:
                out.append(self._redacted(g, units, series))
            elif self.by_unit and self._all_mine(g, units):
                out.append(g)
        return out

    def reviews(
        self, record: DecisionRecord, found: Sequence[Mapping[str, Any]],
        said: Mapping[tuple[str, str], Sequence[Mapping[str, Any]]],
    ) -> list[dict[str, Any]]:  # fmt: skip
        """مراجعات المؤشرات التي يراها القارئ ومعها أحكام الإنسان (``assessments``). من يراها بوحدته
        لا يرى معرّف دليل خارج نطاقه."""
        units = {e["evidence_item_id"]: e["unit_id"] for e in record.inputs["evidence"]}

        def cut(body: Mapping[str, Any]) -> dict[str, Any]:
            return {**body, "evidence_item_ids": [
                i for i in body["evidence_item_ids"] if self.unit(units.get(i))]}  # fmt: skip

        out = []
        for r in found:
            whole = self.sees(r["criterion_key"])
            if not whole and not self.sees(r["criterion_key"], r["unit_id"]):
                continue
            findings = r["findings"]
            notes = said.get((r["evidence_item_id"], r["node_code"]), ())
            out.append({**r, "findings": [f if whole else cut(f) for f in findings],
                        "assessments": [dict(a) if whole else cut(a) for a in notes]})  # fmt: skip
        return out

    def _all_mine(self, gap: Mapping[str, Any], units: Mapping[str, str | None]) -> bool:
        if (gap["subject"] or "").startswith(("sop:", "mandate:")):
            return False
        refs = {s["ref"] for s in gap["sources"] if s["kind"] == "evidence_item"}
        refs |= {*gap["evidence_item_ids"], *gap.get("suspended_evidence_ids", ())}
        homes = [units.get(i) for i in sorted(refs)]
        homes += [s["ref"] for s in gap["sources"] if s["kind"] == "organization_unit"]
        return bool(homes) and all(self.unit(u) for u in homes)

    def _redacted(
        self, gap: Mapping[str, Any], units: Mapping[str, str | None], series: Mapping[str, str]
    ) -> dict[str, Any]:
        def known(evidence_id: str | None) -> bool:
            return evidence_id is not None and self.unit(units.get(evidence_id))

        shown = [
            s for s in gap["sources"]
            if s["kind"] not in ("evidence_item", "kpi_series")
            or known(s["ref"] if s["kind"] == "evidence_item" else series.get(s["ref"]))
        ]  # fmt: skip
        held = [i for i in gap.get("suspended_evidence_ids", ()) if known(i)]
        return {**gap, "sources": shown, "suspended_evidence_ids": held,
                "evidence_item_ids": [i for i in gap["evidence_item_ids"] if known(i)]}  # fmt: skip

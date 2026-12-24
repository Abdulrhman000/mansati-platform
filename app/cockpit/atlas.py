"""الخريطة ثنائية الأبعاد (C30، T-211؛ DS-08.R004 إلى DS-08.R006): قطاع ← إدارة ← قسم ← وكيل.

- الوحدات ما يقرؤه الفاعل بـ ``org.read``: الجهة كلها، أو إدارته وما تحتها. وما خارجها يُذكر غيابه.
- لون الوحدة أعلى شدة أعطاها محرك الفجوات لفجوة تخص الوحدة أو إجراءها أو اختصاصها: لا عتبة هنا.
  وفجوة لا تُنسب إلى وحدة ظاهرة تُعد في ``unplaced`` ولا تُوزع.
- ``ripple``: الوحدات المرتبطة بوحدة من ``graph.dependency`` بلا سجل ولا كتابة. ومقدار الأثر يلزمه
  معامل موثق بدليل (``graph.cascade``)، وعلاقات الهيكل بلا معاملات، فلا مقدار.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.agents.api import AgentRegistry, autonomy_display
from app.cockpit.base import CockpitInvalid
from app.engines.api import EngineHub, org_graph
from app.framework.api import PublishedFramework
from app.gap_engine.api import GapNotFound, GapService
from app.organization.api import Graph, current_graph, reach, unit_ids
from app.policy.api import PermissionDenied, Resource, Subject, authorize
from app.shared.tenancy import Connection

RANK = {"high": 0, "medium": 1, "low": 2}
STATES = {
    "high": "فجوة شدتها عالية", "medium": "فجوة شدتها متوسطة", "low": "فجوة شدتها منخفضة",
    "none": "لا فجوة تقرؤها منسوبة إليها في آخر حساب", "unknown": "الفجوات غير معروفة هنا",
}  # fmt: skip
HIDDEN = "الخريطة لإدارتك وما تحتها وحدها؛ لا يُعرض ما فوقها ولا ما بجانبها"
NO_AMOUNT = "لا معامل أثر موثقاً بدليل على علاقات الوحدات، فتظهر العلاقة ومسافتها بلا مقدار أثر"


@dataclass(frozen=True)
class Seen:
    """الهيكل كما يقرؤه الفاعل. ``ids`` رمز الوحدة الظاهرة ← معرّفها."""

    graph: Graph
    ids: Mapping[str, UUID]
    partial: bool

    def id_of(self, code: str | None) -> str | None:
        found = None if code is None else self.ids.get(code)
        return None if found is None else str(found)

    @property
    def codes(self) -> dict[str, str]:
        return {str(i): c for c, i in self.ids.items()}


def seen(conn: Connection, subject: Subject) -> Seen:
    """``conn`` داخل ``tenant_scope``. الوحدات غير النشطة خارج الخريطة، كما في شاشة الهيكل."""
    whole = authorize(subject, "org.read", Resource("org_graph", subject.tenant_id))
    mine = None if whole.allowed else reach(conn, subject, "org.read", "org_graph")
    if mine is not None and not mine:
        raise PermissionDenied(whole)
    graph, ids = current_graph(conn, subject.tenant_id), unit_ids(conn)
    active = {c for c, u in graph.units.items() if u.status != "inactive"}
    shown = {c: i for c, i in ids.items() if c in active and (mine is None or str(i) in mine)}
    return Seen(graph, shown, mine is not None)


def units(s: Seen, gaps: Mapping[str, Any], agents: Mapping[str, Any]) -> list[dict[str, Any]]:
    """``gaps`` و ``agents`` قسمان؛ غير المتاح منهما ``null`` على الوحدة لا قائمة فارغة."""
    out = []
    for code in sorted(s.ids):
        u = s.graph.units[code]
        held = gaps["by_unit"].get(code, []) if gaps["available"] and gaps["runs"] else None
        state = "unknown" if held is None else held[0]["severity"] if held else "none"
        out.append({
            "id": str(s.ids[code]), "code": code, "name_ar": u.name_ar, "level": u.level,
            "parent_id": s.id_of(u.parent_code),
            "state": state, "state_ar": STATES[state], "gaps": held,
            "agents": agents["by_unit"].get(code, []) if agents["available"] else None,
            "links": [{"kind": k.kind, "unit_id": str(s.ids[k.to_code])}
                      for k in sorted(s.graph.links, key=lambda k: (k.kind, k.to_code))
                      if k.from_code == code and k.to_code in s.ids],
        })  # fmt: skip
    return out


def agents(registry: AgentRegistry, conn: Connection, subject: Subject, s: Seen) -> dict[str, Any]:
    by_unit: dict[str, list[dict[str, Any]]] = {}
    unplaced: list[dict[str, Any]] = []
    for a in registry.list_agents(conn, subject):
        code = s.codes.get(str((a.placement or {}).get("organization_unit_id")))
        card = {"id": str(a.id), "code": a.code, "name_ar": a.name_ar, "status": a.status,
                "maturity_level": a.maturity_level,
                "autonomy": autonomy_display(a.autonomy_level)}  # fmt: skip
        (unplaced if code is None else by_unit.setdefault(code, [])).append(card)
    return {"by_unit": by_unit, "unplaced": unplaced}


def gaps(
    service: GapService, conn: Connection, subject: Subject, s: Seen,
    frameworks: Sequence[PublishedFramework],
) -> dict[str, Any]:  # fmt: skip
    """فجوات آخر تشغيل لكل إطار كما يراها القارئ، منسوبة إلى وحداتها بمصادرها المسجلة وحدها."""
    by_unit: dict[str, list[dict[str, Any]]] = {}
    runs, never, unplaced = [], [], 0
    for fw in frameworks:
        try:
            view = service.latest(conn, subject, fw.id)
        except GapNotFound:
            never.append(fw.name_ar)
            continue
        runs.append({"framework_id": str(fw.id), "name_ar": fw.name_ar,
                     "computed_at": view["computed_at"], "stale": view["stale"],
                     "partial": view["partial"]})  # fmt: skip
        for g in view["gaps"]:
            homes = _homes(s, g)
            unplaced += not homes
            row = {"id": g["id"], "framework_id": str(fw.id), "severity": g["severity"],
                   "type": g["type"], "node_code": g["node_code"],
                   "decision_record_id": g["decision_record_id"]}  # fmt: skip
            for code in homes:
                by_unit.setdefault(code, []).append(row)
    for rows in by_unit.values():
        rows.sort(key=lambda g: (RANK[g["severity"]], g["framework_id"], g["id"]))
    return {"by_unit": by_unit, "runs": runs, "never_run_ar": never, "unplaced": unplaced}


def _homes(s: Seen, gap: Mapping[str, Any]) -> set[str]:
    codes = s.codes
    found = {codes.get(x["ref"]) for x in gap["sources"] if x["kind"] == "organization_unit"}
    kind, _, ref = (gap["subject"] or "").partition(":")
    if kind == "sop" and ref in s.graph.sops:
        found.add(s.graph.sops[ref].unit_code)
    if kind == "mandate" and ref in s.graph.mandates:
        found.add(s.graph.mandates[ref].unit_code)
    return {c for c in found if c is not None and c in s.ids}


def ripple(hub: EngineHub, system: Subject, s: Seen, unit_id: UUID) -> dict[str, Any]:
    """ما يتصل بالوحدة صعوداً وهبوطاً في ما يراه القارئ من الهيكل، بالمسافة وأقصر مسار."""
    focus = s.codes.get(str(unit_id))
    if focus is None:
        raise CockpitInvalid("unknown_unit", "لا وحدة بهذا المعرّف في ما تقرؤه من الهيكل")
    whole = org_graph(s.graph)
    hidden = {f"unit:{c}" for c in s.graph.units if c not in s.ids}
    hidden |= {f"{k}:{c}" for k, rows in (("mandate", s.graph.mandates), ("sop", s.graph.sops))
               for c, x in rows.items() if x.unit_code not in s.ids}  # fmt: skip
    graph = {"nodes": [n for n in whole["nodes"] if n["id"] not in hidden],
             "edges": [_toward(e) for e in whole["edges"]
                       if not {e["source"], e["target"]} & hidden]}  # fmt: skip
    made = hub.simulate(system, "graph.dependency", {"graph": graph, "focus": f"unit:{focus}"})
    rows = [_reached(s, r, way) for way in ("downstream", "upstream") for r in made.output[way]]
    return {"unit_id": str(unit_id), "simulation": trace(made), "partial": s.partial,
            "hidden_ar": HIDDEN if s.partial else None, "in_cycle": made.output["in_cycle"],
            "affected": [r for r in rows if r["kind"] == "unit"],
            "records": [r for r in rows if r["kind"] != "unit"],
            "amount": None, "amount_reason_ar": NO_AMOUNT}  # fmt: skip


def _toward(edge: dict[str, str]) -> dict[str, str]:
    """الضلع من المؤثر إلى المتأثر. ``depends_on`` مسجلة من المعتمِد إلى ما يعتمد عليه، فتُعكس؛ وسائر
    العلاقات مسجلة بهذا الاتجاه أصلاً. [افتراض]"""
    if edge["kind"] != "depends_on":
        return edge
    return {**edge, "source": edge["target"], "target": edge["source"]}


def _reached(s: Seen, row: Mapping[str, Any], way: str) -> dict[str, Any]:
    kind, _, code = row["node"].partition(":")
    name = {"unit": lambda: s.graph.units[code].name_ar, "sop": lambda: s.graph.sops[code].title_ar,
            "mandate": lambda: s.graph.mandates[code].text_ar}[kind]()  # fmt: skip
    return {"kind": kind, "code": code, "name_ar": name, "direction": way,
            "unit_id": s.id_of(code) if kind == "unit" else None,
            "distance": row["distance"], "path": row["path"]}  # fmt: skip


def trace(made: Any) -> dict[str, Any]:
    """وسم المحاكاة وما يعيد حسابها: المحرك وإصداره والبصمتان، بلا سجل قرار."""
    return {"label_ar": "محاكاة: لم يتغير سجل ولم يُحفظ شيء", "engine_id": made.engine_id,
            "engine_version": made.engine_version, "input_hash": made.input_hash,
            "output_hash": made.output_hash}  # fmt: skip

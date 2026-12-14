"""محركا السلاسل ``graph.value_chain`` و ``graph.capability_gap`` (C17، T-107؛ DS-03.R014،
DS-06.R003، DS-10.R028) على الرسم العام وخوارزمياته في ``graph.py``.

- ``graph.value_chain`` (DS-03.R014: «المحرك الخوارزمي يرسم سلسلة القيمة»): طبقات السلسلة (أطول
  مسار من عقدة بلا سابق)، والمسار الحرج بأوزان العقد من مدخل إلى مخرج، والعقد المنقطعة عن المداخل
  أو المخارج. الرسم بلا دورة.
- ``graph.capability_gap`` (02 C5 ``capability_radar``): السلسلة المطلوبة مقابل المغطاة بأدلة؛
  القدرة المغطاة التي تتطلب (ولو بواسطة) قدرة ناقصة «معطلة»، والنسبة على الفعال وحده.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Annotated

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from app.engines.graph import (
    Cited,
    Graph,
    GraphEdge,
    GraphNode,
    acyclic,
    bfs,
    fixed,
    known,
    topo,
)
from app.engines.numbers import (
    CONTEXT,
    EvidenceIds,
    Fixed,
    Frozen,
    Key,
    Ratio,
    ratio,
    sorted_by,
    union,
)
from app.engines.port import Engine, EngineResult

# --- graph.value_chain ---


class ValueChainInputs(Frozen):
    graph: Graph
    entries: Annotated[list[Key], Field(min_length=1), AfterValidator(sorted)]
    exits: Annotated[list[Key], Field(min_length=1), AfterValidator(sorted)]

    @model_validator(mode="after")
    def _chain(self) -> ValueChainInputs:
        known(self.graph, [*self.entries, *self.exits])
        acyclic(self.graph)
        return self


class ValueChainOutput(Frozen):
    layers: list[list[Key]]
    critical_path: list[Key]
    critical_length: Fixed | None
    unreachable_from_entries: list[Key]
    not_reaching_exits: list[Key]
    evidence_item_ids: EvidenceIds


class GraphValueChain(Engine[ValueChainInputs, ValueChainOutput]):
    engine_id = "graph.value_chain"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = ValueChainInputs
    outputs_model = ValueChainOutput

    def compute(self, inputs: ValueChainInputs, seed: int | None) -> EngineResult[ValueChainOutput]:
        g = inputs.graph
        adj, back = g.adjacency(), g.adjacency(reverse=True)
        order = topo([n.id for n in g.nodes], adj) or []
        layer: dict[str, int] = {}
        for n in order:
            layer[n] = max((layer[p] + 1 for p in back[n]), default=0)
        layers = [sorted(n for n in order if layer[n] == i)
                  for i in range(max(layer.values()) + 1)]  # fmt: skip
        weight = {n.id: n.weight for n in g.nodes}
        from_entry = set(inputs.entries).union(*(bfs(adj, e, 1 << 30) for e in inputs.entries))
        to_exit = set(inputs.exits).union(*(bfs(back, e, 1 << 30) for e in inputs.exits))
        best: dict[str, tuple[Decimal, list[str]]] = {}
        with localcontext(CONTEXT):
            for n in order:
                if n not in from_entry:
                    continue
                options = [(best[p][0] + weight[n], [*best[p][1], n]) for p in back[n] if p in best]
                if n in inputs.entries:
                    options.append((weight[n], [n]))
                best[n] = _longest(options)
        ends = [best[x] for x in inputs.exits if x in best]
        top = _longest(ends) if ends else None
        path = [] if top is None else top[1]
        evidence = {n.id: n.evidence_item_ids for n in g.nodes}
        output = ValueChainOutput(
            layers=layers, critical_path=path,
            critical_length=None if top is None else fixed(top[0]),
            unreachable_from_entries=sorted(set(order) - from_entry),
            not_reaching_exits=sorted(set(order) - to_exit),
            evidence_item_ids=union(evidence[n] for n in path),
        )  # fmt: skip
        return EngineResult(output, tuple(f"critical:{n}" for n in path))


def _longest(options: list[tuple[Decimal, list[str]]]) -> tuple[Decimal, list[str]]:
    """الأطول وزناً، والأصغر معجمياً بين المتساوية."""
    return min(options, key=lambda o: (-o[0], o[1]))


# --- graph.capability_gap ---


class Required(Frozen):
    capability: Key
    requires: Annotated[list[Key], AfterValidator(lambda v: sorted(set(v)))] = Field(
        default_factory=list
    )


class Covered(Frozen):
    capability: Key
    evidence_item_ids: Cited


class CapabilityInputs(Frozen):
    required: Annotated[list[Required], Field(min_length=1), sorted_by("capability")]
    covered: Annotated[list[Covered], sorted_by("capability")] = Field(default_factory=list)

    @model_validator(mode="after")
    def _chain(self) -> CapabilityInputs:
        nodes = [GraphNode(id=r.capability, kind="capability") for r in self.required]
        known = {r.capability for r in self.required}
        edges = []
        for r in self.required:
            for dep in r.requires:
                if dep not in known:
                    raise ValueError(f"قدرة مطلوبة غير معرّفة: {dep}")
                edges.append(GraphEdge(source=r.capability, target=dep, kind="requires"))
        acyclic(Graph(nodes=nodes, edges=edges))
        return self


class CapabilityOut(Frozen):
    capability: Key
    status: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,59}$")]
    """``covered`` أو ``blocked`` أو ``missing`` في هذا الإصدار؛ نمط مفتوح لحالات C5 (CR-004)."""
    blocked_by: list[Key]
    evidence_item_ids: EvidenceIds


class CapabilityOutput(Frozen):
    coverage: Ratio
    capabilities: list[CapabilityOut]
    missing: list[Key]
    blocked: list[Key]
    not_required: list[Key]
    evidence_item_ids: EvidenceIds


class GraphCapabilityGap(Engine[CapabilityInputs, CapabilityOutput]):
    engine_id = "graph.capability_gap"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = CapabilityInputs
    outputs_model = CapabilityOutput

    def compute(self, inputs: CapabilityInputs, seed: int | None) -> EngineResult[CapabilityOutput]:
        adj = {r.capability: r.requires for r in inputs.required}
        cover = {c.capability: c.evidence_item_ids for c in inputs.covered}
        rows = []
        for r in inputs.required:
            if r.capability not in cover:
                rows.append(CapabilityOut(capability=r.capability, status="missing",
                                          blocked_by=[], evidence_item_ids=[]))  # fmt: skip
                continue
            lacking = sorted(n for n in bfs(adj, r.capability, 1 << 30) if n not in cover)
            rows.append(CapabilityOut(
                capability=r.capability, status="blocked" if lacking else "covered",
                blocked_by=lacking, evidence_item_ids=cover[r.capability],
            ))  # fmt: skip
        effective = [c for c in rows if c.status == "covered"]
        with localcontext(CONTEXT):
            share = Decimal(len(effective)) / Decimal(len(rows))
        output = CapabilityOutput(
            coverage=ratio(share), capabilities=rows,
            missing=[c.capability for c in rows if c.status == "missing"],
            blocked=[c.capability for c in rows if c.status == "blocked"],
            not_required=sorted(set(cover) - set(adj)),
            evidence_item_ids=union(c.evidence_item_ids for c in effective),
        )  # fmt: skip
        keys = [f"missing:{c}" for c in output.missing] + [f"blocked:{c}" for c in output.blocked]
        return EngineResult(output, tuple(keys))

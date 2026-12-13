"""محركات الرسم ``graph.*`` (C17، T-107؛ DS-09.R007، DS-07.R007، DS-03.R014، DS-09.R009،
DS-10.R028).

رسم موجّه عام: عقد بمعرّف ونوع، وأضلاع بمصدر وهدف ونوع. ``sources.org_graph`` يبنيه من الرسم
التنظيمي (C2) قراءةً فقط: الوحدات والاختصاصات والإجراءات وعلاقاتها. الخوارزميات هنا بحث بالعرض
وترتيب طوبولوجي بـ Python صافٍ، والجيران يُزارون بترتيب المعرّف فالنتيجة واحدة في كل تشغيل.
NetworkX المسمّى في 02 C17 غير مقفل في V1.0؛ هذه الخوارزميات لا تحتاجه [سؤال في وصف الـ PR].

- ``graph.dependency`` (DS-09.R007 §2): كل ما يتأثر بعقدة صعوداً (من يصل إليها) وهبوطاً (ما تصل
  إليه)، بالمسافة وأقصر مسار.
- ``graph.cascade`` (DS-07.R007): أثر متتابع على رسم بلا دورة بمعاملات موثقة بأدلة، لكل عقدة أثرها
  وعمقها ومستوى ثقتها. تقدير لا يُضاف إلى رقم معتمد إلا باعتماد بشري (``requires_human_approval``).
- ``graph.value_chain`` و ``graph.capability_gap`` في ``graph_chain.py`` على الرسم نفسه.
"""

from __future__ import annotations

import heapq
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal, localcontext
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from app.engines.numbers import (
    CONTEXT,
    ONE,
    ZERO,
    EvidenceIds,
    Fixed,
    Frozen,
    Key,
    Weight,
    sorted_by,
    union,
)
from app.engines.port import Engine, EngineResult

Kind = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,30}$")]
Confidence = Literal["high", "medium", "low"]
RANK = {"low": 0, "medium": 1, "high": 2}
Depth = Annotated[int, Field(ge=1, le=64)]
Cited = Annotated[EvidenceIds, Field(min_length=1)]


class GraphNode(Frozen):
    id: Key
    kind: Kind
    weight: Weight = ONE
    evidence_item_ids: EvidenceIds = Field(default_factory=list)


class GraphEdge(Frozen):
    source: Key
    target: Key
    kind: Kind
    coefficient: Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)] | None = None
    confidence: Confidence | None = None
    evidence_item_ids: EvidenceIds = Field(default_factory=list)


def _edges(items: list[GraphEdge]) -> list[GraphEdge]:
    keys = [(e.source, e.target, e.kind) for e in items]
    if len(set(keys)) != len(keys):
        raise ValueError("ضلع مكرر")
    return sorted(items, key=lambda e: (e.source, e.target, e.kind))


class Graph(Frozen):
    nodes: Annotated[list[GraphNode], Field(min_length=1), sorted_by("id")]
    edges: Annotated[list[GraphEdge], AfterValidator(_edges)] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ends(self) -> Graph:
        known = {n.id for n in self.nodes}
        for e in self.edges:
            if e.source not in known or e.target not in known:
                raise ValueError(f"ضلع إلى عقدة غير معرّفة: {e.source} ← {e.target}")
            if e.source == e.target:
                raise ValueError(f"ضلع من العقدة إلى نفسها: {e.source}")
        return self

    def adjacency(self, kinds: Sequence[str] = (), reverse: bool = False) -> dict[str, list[str]]:
        adj: dict[str, set[str]] = {n.id: set() for n in self.nodes}
        for e in self.edges:
            if not kinds or e.kind in kinds:
                a, b = (e.target, e.source) if reverse else (e.source, e.target)
                adj[a].add(b)
        return {k: sorted(v) for k, v in adj.items()}


def bfs(adj: Mapping[str, Sequence[str]], start: str, depth: int) -> dict[str, list[str]]:
    """أقصر مسار إلى كل عقدة بلغها البحث (بلا البداية)، الأصغر معجمياً بين المتساوية."""
    paths = {start: [start]}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        if len(paths[node]) > depth:
            continue
        for nxt in adj[node]:
            if nxt not in paths:
                paths[nxt] = [*paths[node], nxt]
                queue.append(nxt)
    del paths[start]
    return paths


def topo(nodes: Iterable[str], adj: Mapping[str, Sequence[str]]) -> list[str] | None:
    """ترتيب طوبولوجي (الأصغر معرّفاً أولاً بين المتاح)، أو ``None`` إن وُجدت دورة."""
    members = set(nodes)
    indeg = dict.fromkeys(members, 0)
    for n in members:
        for m in adj[n]:
            if m in members:
                indeg[m] += 1
    heap = sorted(n for n, d in indeg.items() if d == 0)
    order: list[str] = []
    while heap:
        n = heapq.heappop(heap)
        order.append(n)
        for m in adj[n]:
            if m in members:
                indeg[m] -= 1
                if indeg[m] == 0:
                    heapq.heappush(heap, m)
    return order if len(order) == len(members) else None


def acyclic(graph: Graph) -> None:
    if topo([n.id for n in graph.nodes], graph.adjacency()) is None:
        raise ValueError("الرسم يحوي دورة")


def known(graph: Graph, keys: Iterable[str]) -> None:
    known = {n.id for n in graph.nodes}
    missing = sorted(set(keys) - known)
    if missing:
        raise ValueError(f"عقدة غير معرّفة: {missing[0]}")


# --- graph.dependency ---


class DependencyInputs(Frozen):
    graph: Graph
    focus: Key
    follow: Annotated[list[Kind], AfterValidator(lambda v: sorted(set(v)))] = Field(
        default_factory=list
    )
    max_depth: Depth = 64

    @model_validator(mode="after")
    def _focus(self) -> DependencyInputs:
        known(self.graph, [self.focus])
        return self


class Reached(Frozen):
    node: Key
    kind: Kind
    distance: int
    path: list[Key]


class DependencyOutput(Frozen):
    focus: Key
    downstream: list[Reached]
    upstream: list[Reached]
    in_cycle: bool


class GraphDependency(Engine[DependencyInputs, DependencyOutput]):
    engine_id = "graph.dependency"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = DependencyInputs
    outputs_model = DependencyOutput

    def compute(self, inputs: DependencyInputs, seed: int | None) -> EngineResult[DependencyOutput]:
        g, kinds = inputs.graph, inputs.follow
        kind = {n.id: n.kind for n in g.nodes}

        def reached(reverse: bool) -> list[Reached]:
            paths = bfs(g.adjacency(kinds, reverse), inputs.focus, inputs.max_depth)
            rows = [Reached(node=n, kind=kind[n], distance=len(p) - 1, path=p)
                    for n, p in paths.items()]  # fmt: skip
            return sorted(rows, key=lambda r: (r.distance, r.node))

        down, up = reached(False), reached(True)
        cycle = bool({r.node for r in down} & {r.node for r in up})
        output = DependencyOutput(focus=inputs.focus, downstream=down, upstream=up, in_cycle=cycle)
        keys = [f"down:{r.node}" for r in down] + [f"up:{r.node}" for r in up]
        return EngineResult(output, tuple(keys))


# --- graph.cascade ---


class Impact(Frozen):
    value: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
    evidence_item_ids: Cited


class CascadeInputs(Frozen):
    graph: Graph
    source: Key
    impact: Impact

    @model_validator(mode="after")
    def _documented(self) -> CascadeInputs:
        known(self.graph, [self.source])
        for e in self.graph.edges:
            if e.coefficient is None or e.confidence is None or not e.evidence_item_ids:
                raise ValueError(f"ضلع الأثر {e.source} ← {e.target} بلا معامل وثقة وأدلة")
        acyclic(self.graph)
        return self


class CascadeNode(Frozen):
    node: Key
    impact: Fixed
    depth: int
    confidence: Confidence
    evidence_item_ids: EvidenceIds


class CascadeOutput(Frozen):
    source: Key
    nodes: list[CascadeNode]
    total_downstream_impact: Fixed
    requires_human_approval: Literal[True] = True
    evidence_item_ids: EvidenceIds


class GraphCascade(Engine[CascadeInputs, CascadeOutput]):
    engine_id = "graph.cascade"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = CascadeInputs
    outputs_model = CascadeOutput

    def compute(self, inputs: CascadeInputs, seed: int | None) -> EngineResult[CascadeOutput]:
        g = inputs.graph
        adj = g.adjacency()
        reach = {inputs.source, *bfs(adj, inputs.source, 1 << 30)}
        order = topo(reach, adj) or []
        incoming: dict[str, list[GraphEdge]] = {n: [] for n in reach}
        for e in g.edges:
            if e.source in reach and e.target in reach:
                incoming[e.target].append(e)
        value = {inputs.source: inputs.impact.value}
        depth = {inputs.source: 0}
        conf: dict[str, Confidence] = {inputs.source: "high"}
        cited = {inputs.source: list(inputs.impact.evidence_item_ids)}
        with localcontext(CONTEXT):
            for n in order[1:]:
                edges = incoming[n]
                value[n] = sum((value[e.source] * (e.coefficient or ZERO) for e in edges), ZERO)
                depth[n] = max(depth[e.source] for e in edges) + 1
                levels: list[Confidence] = [
                    c for e in edges for c in (conf[e.source], e.confidence or "low")
                ]
                conf[n] = min(levels, key=RANK.__getitem__)
                cited[n] = union([*(cited[e.source] for e in edges),
                                  *(e.evidence_item_ids for e in edges)])  # fmt: skip
            total = sum((value[n] for n in order[1:]), ZERO)
        rows = sorted(order[1:], key=lambda n: (depth[n], n))
        nodes = [CascadeNode(node=n, impact=fixed(value[n]), depth=depth[n],
                             confidence=conf[n], evidence_item_ids=cited[n])
                 for n in rows]  # fmt: skip
        output = CascadeOutput(
            source=inputs.source, nodes=nodes, total_downstream_impact=fixed(total),
            evidence_item_ids=union(cited.values()),
        )  # fmt: skip
        return EngineResult(output, tuple(f"{n.node}:{n.confidence}" for n in nodes))


def fixed(value: Decimal) -> str:
    with localcontext(CONTEXT):
        return str(value.quantize(Decimal("0.0001")))

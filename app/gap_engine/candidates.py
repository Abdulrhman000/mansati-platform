"""البنود المرشحة لممارسة غير مربوطة (C5، T-108-cont2؛ DS-03.R026؛ Q-300 البند 1).

حتمي بلا نموذج: كلمات الممارسة (عنوان الإجراء وخطواته ونص الاختصاصات التي ينفذها) تُطابق بكلمات البند
(عنوانه ونيته ووصف متطلباته) بعد تطبيع القاموس والدروس نفسه (``organization.api.stems``).

- **المربوط لا يُقترح له:** ممارسة ربطها إنسان ببند من النسخة المنشورة لا مرشح لها.
- **الكلمة العامة لا تُحتسب:** ما ورد في أكثر من ``max_nodes`` بند لا يميز بنداً، ولا ما
  يسمي نوع العمل (``GENERIC``).
- **صلة مؤكدة تسبق الكلمات:** بند ربط به إنسان ممارسة أخرى تنفذ الاختصاص نفسه.
- **الأقوى وحده:** يُقترح صاحب أكثر الصلات ثم أكثر الكلمات؛ والمتعادلون معاً، فإن زادوا على
  ``max_nodes`` فالمطابقة لا تميز ولا اقتراح.
- **المرفوض لا يعود:** زوج رفضه إنسان خارج المطابقة.

البنود الطرفية وحدها، فمن له فروع تُقترح فروعه. الاقتراح ليس ربطاً ولا توثيقاً: يؤكده إنسان
(``gap.link``) أو يرفضه.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from app.engines.api import natural_key
from app.framework.api import NodeRef
from app.gap_engine.sources import practice_units
from app.organization.api import Graph, stems

MAX_TERM = 100
GENERIC = frozenset(
    stems(
        "إدارة الإدارة إجراء إجراءات الإجراءات عملية عمليات العمليات قسم وحدة"
        " مؤسسي مؤسسية المؤسسي المؤسسية"
    )
)
"""كلمات تسمي نوع العمل لا موضوعه: «إدارة الشراكات» لا تُقترح لبند «إدارة المخاطر»،
ولا «المخاطر المؤسسية» لبند «الاتصال المؤسسي»."""


def _node_text(node: NodeRef) -> str:
    return " ".join([node.title_ar, node.intent_ar or "",
                     *(r.description_ar for r in node.requirements)])  # fmt: skip


def _mandates(graph: Graph, practice: str) -> set[str]:
    """اختصاصات الممارسة: ما تنفذه خطوات الإجراء، أو الاختصاص نفسه."""
    kind, _, code = practice.partition(":")
    if kind == "mandate":
        return {code}
    return {s.mandate_code for s in graph.steps.values() if s.sop_code == code}


def _practice_text(graph: Graph, practice: str) -> str:
    kind, _, code = practice.partition(":")
    parts = []
    if kind == "sop":
        parts.append(graph.sops[code].title_ar)
        parts += [s.title_ar for _, s in sorted(graph.steps.items()) if s.sop_code == code]
    parts += [graph.mandates[m].text_ar for m in sorted(_mandates(graph, practice))
              if m in graph.mandates]  # fmt: skip
    return " ".join(parts)


def suggest(
    graph: Graph, nodes: Sequence[NodeRef], links: Collection[tuple[str, str]],
    rejected: Collection[tuple[str, str]], max_nodes: int,
) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """ممارسة ← اقتراحاتها بترتيب الرمز؛ ما لا اقتراح له غائب."""
    codes, parents = {n.code for n in nodes}, {n.parent_code for n in nodes}
    texts = {n.code: set(stems(_node_text(n))) for n in nodes if n.code not in parents}
    spread = Counter(s for words in texts.values() for s in words)
    linked = {p for p, code in links if code in codes}
    refused = set(rejected)
    duties: Mapping[str, set[str]] = {p: _mandates(graph, p) for p, _ in links}
    out: dict[str, list[dict[str, Any]]] = {}
    for practice in sorted(practice_units(graph)):
        if practice in linked:
            continue
        words = {s: w for s, w in stems(_practice_text(graph, practice)).items()
                 if s not in GENERIC and 0 < spread[s] <= max_nodes}  # fmt: skip
        mine = _mandates(graph, practice)
        found = []
        for code, text in texts.items():
            if (practice, code) in refused:
                continue
            terms = sorted({w[:MAX_TERM] for s, w in words.items() if s in text})
            peers = sorted({p for p, c in links if c == code and duties[p] & mine})
            if terms or peers:
                found.append({"node_code": code, "matched_terms": terms, "matched_links": peers})
        best = max(((len(f["matched_links"]), len(f["matched_terms"])) for f in found),
                   default=None)  # fmt: skip
        top = [f for f in found if (len(f["matched_links"]), len(f["matched_terms"])) == best]
        if 0 < len(top) <= max_nodes:
            out[practice] = sorted(top, key=lambda f: natural_key(f["node_code"]))
    return out

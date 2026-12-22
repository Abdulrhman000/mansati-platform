"""سؤال عربي عن دليل نصه إنجليزي وحده: بعناوين معايير إطاره (T-120-cont؛ DS-10.R015).

حتمي بلا ترجمة ولا نموذج: كلمات السؤال تُطابق عناوين المعايير **المنشورة** بالعربية بالحصة نفسها
``min_term_share``، ثم يُبحث في الدليل برمز المعيار وعنوانه الإنجليزي كما في الإطار. والنتيجة تذكر
المعيار المستعمل. لا معيار يطابق ← لا نتيجة.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from app.framework.library import text
from app.framework.record import FrameworkNotFound
from app.framework.refs import NodeRef, published
from app.shared.tenancy import Connection

Stems = Callable[[Sequence[text.Term]], Sequence[tuple[str, text.Term]]]
"""كلمات ← كل كلمة وجذرها في PostgreSQL، بلا ما يسقطه إعداده."""

_GENERIC = frozenset(t.key for t in text.terms("متطلب متطلبات يتطلب معيار معايير تعامل شرح يشترط"))
"""كلمات يصف بها السائل طلبه لا موضوعه: لا تُحسب في حصة المطابقة مع العناوين."""

_ENGLISH_ONLY = """
SELECT reference_id FROM framework.library_documents
 WHERE (reference_id, edition) IN (SELECT * FROM unnest(%s::text[], %s::text[]))
 GROUP BY reference_id HAVING bool_and(language <> 'ar') ORDER BY reference_id
"""


@dataclass(frozen=True)
class Criterion:
    code: str
    title_ar: str
    title_en: str

    @property
    def query(self) -> str:
        return f"{self.code} {self.title_en}"

    @property
    def note_ar(self) -> str:
        return (f"السؤال بالعربية ونص المرجع بالإنجليزية: بُحث فيه بالمعيار {self.code} "
                f"«{self.title_ar}»، فتأكد أنه المقصود")  # fmt: skip


def without_arabic(conn: Connection, allowed: Mapping[str, str]) -> list[str]:
    """من المراجع وطبعاتها: ما رُكّب نصه ولا نص عربياً له."""
    rows = conn.execute(_ENGLISH_ONLY, (list(allowed), list(allowed.values()))).fetchall()
    return [str(r[0]) for r in rows]


def matched(
    conn: Connection, framework_id: UUID, asked: Collection[text.Term], stems: Stems,
    share: float, limit: int,
) -> list[Criterion]:  # fmt: skip
    """أقرب معايير آخر نسخة منشورة: الأكثر كلمات من السؤال، ثم الأقل كلمات غيرها، ثم الرمز."""
    subject = [t for t in asked if t.arabic and t.key not in _GENERIC]
    wanted = {stem for stem, _ in stems(subject)}
    if not wanted:
        return []
    try:
        nodes = [n for n in published(conn, framework_id) if n.title_en]
    except FrameworkNotFound:  # لا نسخة منشورة: لا عناوين معتمدة يُطابق بها
        return []
    titles = [text.terms(n.title_ar) for n in nodes]
    known = {t.key: stem for stem, t in stems(list({t for ts in titles for t in ts}))}
    ranked: list[tuple[int, int, str, NodeRef]] = []
    for node, title in zip(nodes, titles, strict=True):
        inside = {known.get(t.key, t.key) for t in title}
        hits = len(wanted & inside)
        if hits >= math.ceil(len(wanted) * share):
            ranked.append((-hits, len(inside), node.code, node))
    ranked.sort(key=lambda r: r[:3])
    return [Criterion(n.code, n.title_ar, str(n.title_en)) for *_, n in ranked[:limit]]

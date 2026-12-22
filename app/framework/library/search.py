"""البحث في مكتبة المراجع بمنحة T-119 (C3، T-120؛ CR-005 البنود 3 إلى 5، DS-10.R015، DS-06.R004).

- **الصلاحية قبل البحث:** كل مرجع يمر بـ ``registry.resolve`` لغرض الطالب، وما رُفض لا يدخل
  الاستعلام أصلاً. مرجع بلا منحة، ومرجع غير موجود، ومرجع غير مركّب: الاستجابة نفسها «لم أجد».
- **طالب بشري** (``library.search``): المراجع العامة، والمتخصصة بلا إطار لأغراضها، ومع
  ``framework_id`` دليل ذلك الإطار (``registry.readable``). ودليل نطاق آخر يظهر ممارسة
  للاستئناس بنص ``applicability``.
- **وكيل** (``library.agent_search`` لفاعل النظام): منح خطته المختومة يمررها منفذ المصنع.
- **الطبعة:** السارية عند المستأجر. والأقدم لا تُبحث إلا بمرجعها واسمها، وتوسم ``old`` بتحذيرها.
- **سؤال عربي ودليل إنجليزي:** بعناوين معايير الإطار (``criteria``)، والنتيجة تذكر المعيار.
- **لا تخمين:** صفحة لا ترد فيها أرقام بنود السؤال كلها وحصة ``min_term_share`` من كلماته ليست
  نتيجة.
- **لا نص كاملاً:** مقطع قصير لا يتجاوز نصف صفحته، وسقف لمجموع المقاطع في الاستجابة.
- **حقوق الاستعمال:** خارج التطوير والاختبار لا يُقرأ إلا ``client_allowed``، ولو كان في الفهرس غيره.
- **التدقيق** ``library.searched``: معرّفات وأعداد وغرض، بلا سؤال ولا مقطع. وقبل ضمه إلى العقد 409.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import Any
from uuid import UUID

from app.audit.api import Actor, append
from app.framework.library import criteria, text
from app.framework.library.index import OPEN_ENVIRONMENTS
from app.framework.refs import framework_code, governing
from app.framework.registry import (
    PURPOSES,
    Grant,
    Reference,
    ReferenceRefused,
    Registry,
    applicability,
    readable,
    resolve,
)
from app.framework.reviews import effective
from app.identity.api import entity_jurisdiction
from app.policy.api import Resource, Subject, require
from app.shared.config import Setting, load_defaults
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

ACTION, AGENT_ACTION, SEARCHED = "library.search", "library.agent_search", "library.searched"
NOT_FOUND_AR = "لم أجد"
GUIDANCE_AR = ("إرشاد من مرجع، وليس دليلاً على أداء الجهة: لا يُنقل منه رقم إلى مسودة، ويُراجع النص "
               "في المرجع نفسه عند ناشره")  # fmt: skip
STRENGTH_AR = {"law_or_policy": "قانون أو سياسة", "standard": "معيار", "award_guide": "دليل جائزة",
               "guidance": "إرشاد", "research": "بحث أو تقرير"}  # fmt: skip

_TERMS = """
SELECT t.n, plainto_tsquery(t.config::regconfig, t.word)::text
  FROM unnest(%s::int[], %s::text[], %s::text[]) AS t (n, config, word)
 WHERE numnode(plainto_tsquery(t.config::regconfig, t.word)) > 0 ORDER BY t.n
"""
_SEARCH = """
SELECT * FROM (
  SELECT p.reference_id, p.edition, p.language, p.page, p.body,
         (SELECT count(*) FROM unnest(%(terms)s::text[]) q WHERE p.search @@ q::tsquery) AS matched,
         ts_rank_cd(p.search, %(any)s::tsquery) AS rank
    FROM framework.library_pages p
    JOIN framework.library_documents d USING (reference_id, edition, language)
   WHERE (p.reference_id, p.edition) IN
         (SELECT * FROM unnest(%(ids)s::text[], %(editions)s::text[]))
     AND p.search @@ %(any)s::tsquery AND p.search @@ ALL (%(required)s::text[]::tsquery[])
     AND (d.release = 'client_allowed' OR NOT %(client_only)s)
) found
 WHERE matched >= %(need)s
 ORDER BY matched DESC, rank DESC, reference_id, edition, language, page LIMIT %(limit)s
"""


class LibraryRejected(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """``kind``: ``invalid`` (422) أو ``conflict`` (409)."""

    def __init__(self, code: str, message: str, kind: str = "invalid") -> None:
        super().__init__(message)
        self.code, self.message, self.kind = code, message, kind


@dataclass(frozen=True)
class SearchSettings:
    max_query_chars: int
    default_limit: int
    max_limit: int
    max_passage_chars: int
    max_page_share: float
    max_response_chars: int
    min_term_share: float
    max_criteria: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> SearchSettings:
        s = load_defaults() if settings is None else settings
        return cls(**{f: (float if f.endswith("share") else int)(s[f"library.search.{f}"].value)
                      for f in cls.__dataclass_fields__})  # type: ignore[arg-type]  # fmt: skip


@dataclass(frozen=True)
class Query:
    text: str
    purpose: str
    reference_id: str | None = None
    edition: str | None = None
    limit: int | None = None


@dataclass(frozen=True)
class _Hit:
    row: tuple[str, str, str, int, str]
    """المرجع، والطبعة، واللغة، والصفحة، ونصها."""
    stems: list[str]
    note_ar: str | None = None


def _stems(conn: Connection, asked: Sequence[text.Term]) -> list[tuple[str, text.Term]]:
    config = ["arabic" if t.arabic else "english" for t in asked]
    rows = conn.execute(
        _TERMS, (list(range(len(asked))), config, [t.key for t in asked])
    ).fetchall()
    return [(str(query), asked[n]) for n, query in rows]


def _utcnow() -> datetime:
    return datetime.now(UTC)


class LibraryService:
    def __init__(
        self, settings: SearchSettings, environment: str, *,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:  # fmt: skip
        self.settings, self._clock = settings, clock
        self._client_only = environment not in OPEN_ENVIRONMENTS

    def search(
        self, conn: Connection, subject: Subject, query: Query, *,
        framework_id: UUID | None = None, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """بحث إنسان: ما يعطيه السجل لهذا الغرض والإطار."""
        require(subject, ACTION, Resource("reference", subject.tenant_id))
        self._check(query)
        with tenant_scope(conn, subject.tenant_id):
            registry = effective(conn)
            guides, code = frozenset[str](), None
            if framework_id is not None:
                guides = governing(conn, framework_id)
                code = framework_code(conn, framework_id)
            grants = readable(registry, guides, code, query.reference_id)
            actor = Actor(type="user", id=str(subject.user_id), ip=ip)
            place = {"framework_id": None if framework_id is None else str(framework_id)}
            return self._answer(conn, subject.tenant_id, registry, grants, query, actor, place,
                                framework_id)  # fmt: skip

    def search_for_agent(
        self, conn: Connection, subject: Subject, query: Query, grants: Collection[Grant],
        *, agent_id: UUID, skill_id: str, framework_id: UUID | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """بحث وكيل بمنح خطته. يستدعيه منفذ المصنع وحده (``app.studio.library``) بعد فحص الأداة.
        ``framework_id`` إطار خطته: لعناوين معاييره وحدها، ولا يزيد منحة."""
        require(subject, AGENT_ACTION, Resource("reference", subject.tenant_id))
        self._check(query)
        with tenant_scope(conn, subject.tenant_id):
            actor = Actor(type="agent", id=str(agent_id), agent_id=agent_id)
            return self._answer(conn, subject.tenant_id, effective(conn), grants, query, actor,
                                {"skill_id": skill_id}, framework_id)  # fmt: skip

    # --- داخلي ---

    def _check(self, q: Query) -> None:
        if q.purpose not in PURPOSES:
            raise LibraryRejected("purpose_unknown", "الغرض ليس من أغراض سجل المراجع")
        if not 0 < len(q.text.strip()) <= self.settings.max_query_chars:
            raise LibraryRejected("query_length", "السؤال فارغ أو أطول من "
                                  f"{self.settings.max_query_chars} حرفاً")  # fmt: skip
        if q.limit is not None and not 1 <= q.limit <= self.settings.max_limit:
            raise LibraryRejected("limit_invalid", f"الحد من 1 إلى {self.settings.max_limit}")
        if q.edition is not None and q.reference_id is None:
            raise LibraryRejected("edition_without_reference", "الطبعة تُذكر مع مرجعها")
        if SEARCHED not in load_schema("audit-event")["properties"]["action"]["enum"]:
            raise LibraryRejected("contract_pending", "البحث في المكتبة بانتظار اعتماد حدث التدقيق",
                                  "conflict")  # fmt: skip

    def _answer(
        self, conn: Connection, tenant_id: UUID, registry: Registry, grants: Collection[Grant],
        q: Query, actor: Actor, place: Mapping[str, Any], framework_id: UUID | None,
    ) -> dict[str, Any]:  # fmt: skip
        allowed = self._allowed(registry, grants, q)
        entity = entity_jurisdiction(conn, tenant_id)
        limit = q.limit or self.settings.default_limit
        hits = self._find(conn, allowed, text.terms(q.text), limit)
        if hits is None:
            raise LibraryRejected("query_too_general", "اكتب كلمة تصف ما تبحث عنه، أو رقم البند")
        if framework_id is not None:
            hits = self._by_criteria(conn, framework_id, allowed, q, hits, limit)
        results, room = [], self.settings.max_response_chars
        for hit in hits:
            reference_id, edition, lang, page, body = hit.row
            share = math.floor(len(body) * self.settings.max_page_share)
            piece = text.passage(body, hit.stems, min(self.settings.max_passage_chars, share))
            if not piece:
                continue
            if len(piece) > room:
                break
            room -= len(piece)
            cited = resolve(grants, reference_id, q.purpose, page=page, edition=edition,
                            registry=registry)  # fmt: skip
            results.append(_result(registry.rows[reference_id], cited, lang, piece, entity,
                                   hit.note_ar))  # fmt: skip
        asked = q.reference_id if q.reference_id in registry.rows else None
        details = {**place, "purpose": q.purpose, "requested_reference_id": asked,
                   "searched_reference_ids": sorted(allowed),
                   "found_reference_ids": sorted({r["reference_id"] for r in results}),
                   "results": len(results)}  # fmt: skip
        append(conn, tenant_id=tenant_id, actor=actor, action=SEARCHED, resource_type="reference",
               resource_id=asked or "library", details=details, now=self._clock())  # fmt: skip
        return {"purpose": q.purpose, "message_ar": None if results else NOT_FOUND_AR,
                "guidance_ar": GUIDANCE_AR, "results": results}  # fmt: skip

    @staticmethod
    def _allowed(registry: Registry, grants: Collection[Grant], q: Query) -> dict[str, str]:
        """المرجع الممنوح للغرض ← طبعته المطلوبة. ما رفضه السجل لا يُذكر ولا يُعد."""
        out: dict[str, str] = {}
        for grant in grants:
            if q.reference_id not in (None, grant.reference_id):
                continue
            try:
                cited = resolve(grants, grant.reference_id, q.purpose, edition=q.edition,
                                registry=registry)  # fmt: skip
            except ReferenceRefused as exc:
                if exc.code == "edition_unknown":  # مرجع ممنوح طُلبت منه طبعة لا يعرفها السجل
                    raise LibraryRejected(exc.code, exc.message) from exc
                continue
            if cited["edition"] is not None:
                out[grant.reference_id] = cited["edition"]
        return out

    def _find(
        self, conn: Connection, allowed: Mapping[str, str], asked: Sequence[text.Term], limit: int,
        note_ar: str | None = None,
    ) -> list[_Hit] | None:  # fmt: skip
        """``None``: لا كلمة تصلح للبحث."""
        queries = dict(_stems(conn, asked))
        if not queries:
            return None
        rows = conn.execute(_SEARCH, {
            "terms": list(queries), "any": " | ".join(queries),
            "required": [k for k, t in queries.items() if t.clause],
            "ids": list(allowed), "editions": list(allowed.values()),
            "client_only": self._client_only,
            "need": math.ceil(len(queries) * self.settings.min_term_share),
            "limit": limit,
        }).fetchall()  # fmt: skip
        stems = [k.strip("'") for k in queries]
        return [_Hit(r[:5], stems, note_ar) for r in rows]

    def _by_criteria(
        self, conn: Connection, framework_id: UUID, allowed: Mapping[str, str], q: Query,
        hits: list[_Hit], limit: int,
    ) -> list[_Hit]:  # fmt: skip
        """يضيف نتائج دليل الإطار الذي لا نص عربياً له، إن كان السؤال عربياً ولم يجد فيه شيئاً. ودليل
        الإطار أولاً بنصف النتائج على الأقل، وبعده بقيتها."""
        asked = text.terms(q.text)
        if not any(t.arabic for t in asked):
            return hits
        own = governing(conn, framework_id) - {h.row[0] for h in hits}
        guides = {i: allowed[i] for i in criteria.without_arabic(
            conn, {i: e for i, e in allowed.items() if i in own})}  # fmt: skip
        if not guides:
            return hits
        found: dict[tuple[Any, ...], _Hit] = {}
        s = self.settings
        near = criteria.matched(
            conn, framework_id, asked, partial(_stems, conn), s.min_term_share, s.max_criteria
        )
        for c in near:
            for hit in self._find(conn, guides, text.terms(c.query), limit, c.note_ar) or ():
                found.setdefault(hit.row[:4], hit)
        first = list(found.values())
        half = max(math.ceil(limit / 2), limit - len(hits))
        return (first[:half] + hits)[:limit]


def _result(
    row: Reference,
    cited: Mapping[str, Any],
    lang: str,
    piece: str,
    entity: str | None,
    note_ar: str | None,
) -> dict[str, Any]:
    applies = applicability(row, entity)
    return {
        "reference_id": row.reference_id, "title_ar": row.title_ar, "edition": cited["edition"],
        "edition_status": "current" if cited["edition"] == row.edition else "old",
        "page": cited["page"], "language": lang, "passage": piece,
        "strength": row.strength, "strength_ar": STRENGTH_AR[row.strength],
        "applicability": {"status": applies.status, "message_ar": applies.message_ar},
        "warnings": cited["warnings"],
        "note_ar": "، و".join(n for n in (cited.get("note_ar"), note_ar) if n) or None,
    }  # fmt: skip

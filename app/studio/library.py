"""منفذ مكتبة المراجع لتشغيل وكيل (C22، T-120؛ CR-005 البندان 4 و 5، DS-03.R007، CLAUDE.md §3.5).

``open_library`` يعطي مهارة بعينها من وكيل منشور منفذاً مضبوطاً عليها، ولا يستطيع حامله توسيعه: المنح
من خطة الوكيل المختومة، تُقرأ من جديد عند كل بحث، ويقصرها ما للمهارة من قائمة (T-119).

- **الأداة:** المهارة تعلن ``library.search`` في ``allowed_tools`` بملفها المراجَع. المحمّل يرفض أداة
  لمهارة ``llm_assisted``، فوكيل الصياغة لا يصل إلى هنا؛ والمنفذ يفحص النوع ثانية.
- **المقطع إرشاد لا دليل:** بلا ``evidence_item_id``، ونصه ملفوف بوسم المكتبة
  (``app.shared.library_text``) فترفع بوابة النماذج تصنيف أي طلب يحمله إلى سري.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol
from uuid import UUID

from app.agents.api import LIBRARY_TOOL, AgentNotFound, AgentRegistry
from app.framework.api import Grant, LibraryQuery, LibraryService, common, skill_grants
from app.policy.api import Subject
from app.shared.library_text import wrap
from app.shared.tenancy import Connection, tenant_scope
from app.studio.base import StudioRejected
from app.studio.record import BuildNotFound, framework_of
from app.studio.service import grants_of


@dataclass(frozen=True)
class LibraryPassage:
    reference_id: str
    title_ar: str
    edition: str
    edition_status: Literal["current", "old"]
    page: int
    language: str
    text: str
    """المقطع ملفوفاً بوسم المكتبة؛ لا يُنزع."""
    strength: str
    applicability: str
    warnings_ar: tuple[str, ...]
    note_ar: str | None
    kind: Literal["guidance"] = "guidance"


@dataclass(frozen=True)
class LibraryAnswer:
    message_ar: str | None
    """«لم أجد» حين لا نتيجة، ولا يُخمَّن بعدها."""
    guidance_ar: str
    passages: tuple[LibraryPassage, ...]


class LibraryPort(Protocol):
    """ما تراه المهارة من المكتبة: بحث لغرض، ولا شيء غيره."""

    def search(
        self, query: str, purpose: str, *, reference_id: str | None = None,
        edition: str | None = None, limit: int | None = None,
    ) -> LibraryAnswer: ...  # fmt: skip


class AgentLibrary:
    def __init__(
        self, registry: AgentRegistry, library: LibraryService, conn: Connection,
        subject: Subject, agent_id: UUID, skill_id: str,
    ) -> None:  # fmt: skip
        self._registry, self._library, self._conn = registry, library, conn
        self._subject, self._agent_id, self._skill_id = subject, agent_id, skill_id

    def grants(self) -> tuple[Grant, ...]:
        """منح الوكيل لهذه المهارة الآن: الوكيل منشور، والمهارة في فريقه وتعلن الأداة."""
        with tenant_scope(self._conn, self._subject.tenant_id):
            try:
                _, team = self._registry.deployed(self._conn, self._subject.tenant_id,
                                                  self._agent_id)  # fmt: skip
            except AgentNotFound as exc:
                raise BuildNotFound("لا وكيل منشوراً بهذا المعرّف") from exc
            skill = next((s for s in team.skills if s.id == self._skill_id), None)
            if skill is None:
                raise StudioRejected("skill_not_in_team", "المهارة ليست من فريق الوكيل")
            if skill.kind != "deterministic" or LIBRARY_TOOL not in skill.allowed_tools:
                raise StudioRejected("tool_not_allowed", "المهارة بلا أداة البحث في المكتبة",
                                     "forbidden")  # fmt: skip
            plan = grants_of(self._conn, self._agent_id)
        own = skill_grants(self._skill_id)
        return common(plan, own) if own else tuple(plan)

    def search(
        self, query: str, purpose: str, *, reference_id: str | None = None,
        edition: str | None = None, limit: int | None = None,
    ) -> LibraryAnswer:  # fmt: skip
        grants = self.grants()
        with tenant_scope(self._conn, self._subject.tenant_id):
            framework_id = framework_of(self._conn, self._agent_id)
        found = self._library.search_for_agent(
            self._conn, self._subject, LibraryQuery(query, purpose, reference_id, edition, limit),
            grants, agent_id=self._agent_id, skill_id=self._skill_id, framework_id=framework_id,
        )  # fmt: skip
        return LibraryAnswer(found["message_ar"], found["guidance_ar"],
                             tuple(_passage(r) for r in found["results"]))  # fmt: skip


def _passage(r: dict[str, Any]) -> LibraryPassage:
    return LibraryPassage(
        r["reference_id"], r["title_ar"], r["edition"], r["edition_status"], r["page"],
        r["language"], wrap(r["passage"]), r["strength"], r["applicability"]["status"],
        tuple(w["message_ar"] for w in r["warnings"]), r["note_ar"],
    )  # fmt: skip


def open_library(
    registry: AgentRegistry, library: LibraryService, conn: Connection, subject: Subject,
    agent_id: UUID, skill_id: str,
) -> LibraryPort:  # fmt: skip
    """منفذ لمهارة من وكيل، أو رفض قبل أي بحث. ``subject`` فاعل النظام للمستأجر: إنسان يبحث
    بصلاحيته من ``/library/search`` لا بمنح وكيل."""
    port = AgentLibrary(registry, library, conn, subject, agent_id, skill_id)
    port.grants()
    return port

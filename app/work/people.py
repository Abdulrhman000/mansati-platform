"""أسماء أعضاء المشروع، والبحث عن شخص لإضافته، ومهام القارئ وأشرطة مشاريعه (T-430، Q-366).

- الأسماء وحسابات الجهة من منفذين يحقنهما ``app/main.py``. لا يخرج من هنا بريد ولا دور منصة.
- البحث ببريد كامل لمالك المشروع وحده: يعيد اسماً واحداً أو لا شيء، ويُدقَّق وُجد الشخص أو لم يوجد،
  وله حد لكل مستخدم.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from app.shared.tenancy import Connection
from app.work import store
from app.work.service import Page, Work, WorkRefused, _audited, _missing

LOOKUP_ACTION = "project.member_looked_up"
"""ينتظر البحث وحده ضم هذا الحدث (``audit-event`` 1.58.0)."""


class Limiter(Protocol):
    def hit(self, key: str) -> int | None: ...


@dataclass(frozen=True)
class Directory:
    """منفذ حسابات الجهة، وكل استدعاء داخل ``tenant_scope``."""

    names: Callable[[Connection, Collection[UUID]], Mapping[UUID, str]]
    active_by_email: Callable[[Connection, str], tuple[UUID, str] | None]
    limiter: Limiter


class LookupLimited(WorkRefused):
    def __init__(self, retry_after: int) -> None:
        super().__init__(429, "too_many_lookups", "بحثت مرات كثيرة. أعد المحاولة بعد قليل")
        self.retry_after = retry_after


@dataclass(frozen=True, kw_only=True)
class People(Work):
    directory: Directory

    def members(self, project: UUID) -> list[dict[str, Any]]:
        """الأعضاء النشطون بأسمائهم، لعضو في المشروع."""
        with self._scope():
            self._project("project.read", project)
            rows = store.members(self.conn, project)
            names = self.directory.names(self.conn, [r["user_id"] for r in rows])
            return [{"user_id": str(r["user_id"]), "name": names[r["user_id"]],
                     "role": r["role"], "added_at": r["added_at"].isoformat()}
                    for r in rows]  # fmt: skip

    def find(self, project: UUID, email: str) -> dict[str, str]:
        """صاحب البريد بحساب نشط في الجهة. من لا يضيف عضواً لا يبحث عنه."""
        with self._scope():
            self._project("project.manage", project)
            if not _audited({LOOKUP_ACTION}):
                raise WorkRefused(409, "contract_pending", "البحث عن شخص ينتظر ضم حدث تدقيقه")
            retry = self.directory.limiter.hit(f"{self.subject.tenant_id}:{self.subject.user_id}")
            if retry is not None:
                raise LookupLimited(retry)
            found = self.directory.active_by_email(self.conn, email)
            who = {} if found is None else {"member_id": str(found[0])}
            self._audit(LOOKUP_ACTION, project, found=found is not None, **who)
        if found is None:  # بعد المعاملة، فيبقى حدث من بحث ولم يجد
            raise _missing("person")
        return {"user_id": str(found[0]), "name": found[1]}

    def my_tasks(self, cursor: UUID | None, size: int) -> Page:
        """المفتوحة التي ينفذها القارئ، وما لم يُكلَّف به مما أنشأه أو يملكه. الأحدث أولاً."""
        user = self.subject.user_id
        with self._scope():
            # لا تعيد إلا ما في مشاريعه، فدوره عليها كدور أضعف عضو.
            self._require("task.read", "task", None, "member")
            after = self._after(cursor, lambda c: store.my_task_position(self.conn, c, user))
            found = store.my_tasks(self.conn, self.subject.tenant_id, user, after, size + 1)
        items = found[:size]
        return Page(items, items[-1]["task"]["id"] if len(found) > size else None)

    def bars(self, cursor: UUID | None, size: int, segments: int) -> Page:
        """أشرطة مشاريع القارئ المفتوحة، الأحدث أولاً، بعدد استعلامات لا يتبع عددها."""
        tenant, user = self.subject.tenant_id, self.subject.user_id
        with self._scope():
            self._require("project.read", "project", None, "member")
            after = self._after(cursor, lambda c: store.project_position(self.conn, c, user))
            rows = store.open_projects(self.conn, user, after, size + 1)
            page = rows[:size]
            found = store.bars(self.conn, tenant, user, [r["id"] for r in page], segments)
            heads = store.project_heads(self.conn, tenant, page)
        items = [{"project": h, **found[r["id"]]} for h, r in zip(heads, page, strict=True)]
        return Page(items, str(page[-1]["id"]) if len(rows) > size else None)

    def bar(self, project: UUID, segments: int) -> dict[str, Any]:
        """شريط مشروع واحد بالقاعدة نفسها، ولو كان مؤرشفاً."""
        with self._scope():
            self._project("project.read", project)
            return store.bars(self.conn, self.subject.tenant_id, self.subject.user_id, [project],
                              segments)[project]  # fmt: skip

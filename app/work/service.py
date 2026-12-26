"""المشروع والمهمة: من يرى، ومن يغير، وما يُدقَّق (T-420؛ DS-10.R003).

- **العضوية قبل الدور:** ``authorize()`` يأخذ دور الفاعل في المشروع (``Resource.project_role``)، فلا
  تكفي منحة على الجهة كلها. وغير العضو يأخذ 404 نفسه الذي يأخذه من سأل عن معرّف لا وجود له.
- **القاعدة تحكم الحالات والتبعيات** (``migrations/0076_work.sql``)، وهنا تُترجم أسباب رفضها وحدها.
- **كل كتابة بحدث تدقيق** بمعرّفات وأسماء حقول وحالات، بلا نص من المشروع أو المهمة.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg import errors

from app.audit.api import Actor, append
from app.identity.api import user_status
from app.policy.api import PermissionDenied, Resource, Subject, authorize
from app.shared.contracts import list_contracts, load_schema
from app.shared.tenancy import Connection, tenant_scope
from app.work import store

CONTRACTS = {"project", "task"}
ACTIONS = {"project.created", "project.updated", "project.status_changed",
           "project.member_changed", "task.created", "task.updated",
           "task.status_changed"}  # fmt: skip
SOURCE_ACTIONS = {"project.source_linked", "project.source_unlinked"}
"""الربط والفك وحدهما ينتظران ضم هذين (``audit-event`` 1.56.0)؛ بقية ``work`` تعمل قبله."""
SourceNames = Callable[[Connection, UUID, Sequence[UUID]], Mapping[UUID, str]]
"""منفذ: أسماء ما وُجد من المصادر للجهة. يحقنه ``app/main.py``، فلا يستورد ``work`` سياقها."""
RULES = {
    "project_not_open": "المشروع مؤرشف. أعد فتحه أولاً",
    "project_has_open_tasks": "في المشروع مهام مفتوحة. أغلقها أو ألغها قبل الأرشفة",
    "last_owner": "للمشروع مالك واحد على الأقل. عيّن مالكاً آخر أولاً",
    "member_has_open_tasks": "لهذا العضو مهام مفتوحة. انقلها أو أغلقها قبل إخراجه",
    "not_an_owner": "يربط المصدر مالك المشروع",
    "not_a_member": "المالك والمنفذ عضوان في المشروع. أضف الشخص إلى المشروع أولاً",
    "task_transition": "لا تنتقل المهمة من حالتها الحالية إلى هذه الحالة",
    "task_frozen": "لا يتغير هذا بعد التكليف أو الإغلاق. ألغ المهمة وأنشئ غيرها",
    "dependency_cycle": "هذه التبعية تصنع دائرة بين المهام",
    "task_not_runnable": "كلّف وكيلاً بالمهمة قبل تشغيلها",
    "dependency_open": "تسبق هذه المهمة مهام لم تُغلق منجزة",
}  # fmt: skip
"""قواعد القاعدة بأسمائها، ونص كل منها للمستخدم."""


class WorkRefused(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _missing(kind: str) -> WorkRefused:
    text = {"project": "المشروع غير موجود، أو لست عضواً فيه",
            "task": "المهمة غير موجودة، أو لست عضواً في مشروعها",
            "run": "التشغيل غير موجود، أو لست عضواً في مشروعه",
            "artifact": "المخرج غير موجود، أو لست عضواً في مشروعه",
            "source": "لا مصدر بهذا المعرّف في الجهة",
            "person": "لا حساب نشطاً بهذا البريد في الجهة"}[kind]  # fmt: skip
    return WorkRefused(404, f"unknown_{kind}", text)


def _audited(actions: set[str]) -> bool:
    return actions <= set(load_schema("audit-event")["properties"]["action"]["enum"])


@dataclass(frozen=True)
class Page:
    items: list[dict[str, Any]]
    next_cursor: str | None


@dataclass(frozen=True)
class Work:
    """خدمة طلب واحد: فاعله واتصاله وساعته."""

    conn: Connection
    subject: Subject
    clock: Callable[[], datetime]
    source_names: SourceNames
    ip: str | None = None

    @contextmanager
    def _scope(self) -> Iterator[None]:
        if not CONTRACTS <= set(list_contracts()) or not _audited(ACTIONS):
            raise WorkRefused(409, "contract_pending", "عقود المشروع والمهمة لم تُضم بعد")
        try:
            with tenant_scope(self.conn, self.subject.tenant_id):
                yield
        except errors.CheckViolation as exc:
            rule = exc.diag.constraint_name or ""
            if rule not in RULES:
                raise
            raise WorkRefused(409, rule, RULES[rule]) from exc
        except errors.ForeignKeyViolation as exc:
            if exc.diag.table_name != "task_dependencies":
                raise
            raise WorkRefused(409, "unknown_dependency",
                              "التبعية لمهمة في المشروع نفسه") from exc  # fmt: skip

    # --- الصلاحية ---

    def _require(self, action: str, kind: str, item: UUID | None, role: str | None) -> None:
        resource = Resource(kind, self.subject.tenant_id,
                            None if item is None else str(item), project_role=role)  # fmt: skip
        decision = authorize(self.subject, action, resource)
        if role is None:
            raise _missing(kind)  # القرار مسجل، والرد واحد لغير العضو ولما لا وجود له
        if not decision.allowed:
            raise PermissionDenied(decision)

    def _project(self, action: str, item: UUID) -> None:
        self._require(action, "project", item,
                      store.project_role(self.conn, item, self.subject.user_id))  # fmt: skip

    def _task(self, action: str, item: UUID) -> UUID:
        place = store.task_place(self.conn, item, self.subject.user_id)
        self._require(action, "task", item, place and place[1])
        assert place is not None  # noqa: S101 - _require رفض غيره
        return place[0]

    def _write(self, project: UUID) -> None:
        store.lock_project(self.conn, self.subject.tenant_id, project)

    def _actor(self) -> Actor:
        return Actor(type="user", id=str(self.subject.user_id), ip=self.ip)

    def _audit(self, action: str, item: UUID, **details: Any) -> None:
        append(self.conn, tenant_id=self.subject.tenant_id, actor=self._actor(), action=action,
               resource_type=action.split(".", 1)[0], resource_id=str(item), details=details,
               now=self.clock())  # fmt: skip

    def _page(self, items: list[dict[str, Any]], size: int) -> Page:
        more = len(items) > size
        return Page(items[:size], items[size - 1]["id"] if more else None)

    @staticmethod
    def _after(cursor: UUID | None, find: Callable[[UUID], int | None]) -> int | None:
        if cursor is None:
            return None
        found = find(cursor)
        if found is None:
            raise WorkRefused(422, "invalid_cursor", "مؤشر الصفحة غير صالح. ابدأ من أول القائمة")
        return found

    # --- المشاريع ---

    def create_project(self, name: str, goal: str | None) -> dict[str, Any]:
        tenant, user, item, now = (
            self.subject.tenant_id,
            self.subject.user_id,
            uuid4(),
            self.clock(),
        )
        with self._scope():
            # من ينشئه يصير مالكه: الدور هنا ما سيكون عليه.
            self._require("project.create", "project", None, "owner")
            store.insert(self.conn, "projects", {
                "tenant_id": tenant, "id": item, "created_by": user, "created_at": now,
                "updated_at": now, **store.sealed(self.conn, tenant, "projects", item,
                                                  {"name": name, "goal": goal})})  # fmt: skip
            store.insert(self.conn, "project_members", {
                "tenant_id": tenant, "project_id": item, "user_id": user, "role": "owner",
                "added_by": user, "added_at": now})  # fmt: skip
            self._audit("project.created", item)
            return store.project(self.conn, tenant, item, user)

    def projects(self, cursor: UUID | None, size: int) -> Page:
        user = self.subject.user_id
        with self._scope():
            # القائمة لا تعيد إلا ما هو عضو فيه، فدوره عليها كدور أضعف عضو.
            self._require("project.read", "project", None, "member")
            after = self._after(cursor, lambda c: store.project_position(self.conn, c, user))
            return self._page(store.projects(self.conn, self.subject.tenant_id, user, after,
                                             size + 1), size)  # fmt: skip

    def project(self, item: UUID) -> dict[str, Any]:
        with self._scope():
            self._project("project.read", item)
            return store.project(self.conn, self.subject.tenant_id, item, self.subject.user_id)

    def update_project(self, item: UUID, changes: Mapping[str, Any]) -> dict[str, Any]:
        tenant, user, now = self.subject.tenant_id, self.subject.user_id, self.clock()
        with self._scope():
            self._project("project.manage", item)
            store.hold_project(self.conn, item)
            before = store.project(self.conn, tenant, item, user)
            fields = {n: v for n, v in changes.items() if v != before[n]}
            status = fields.pop("status", None)
            if fields or status:
                values = store.sealed(self.conn, tenant, "projects", item, fields)
                values["updated_at"] = now
                if status:
                    closing = status == "archived"
                    values |= {"status": status, "archived_by": user if closing else None,
                               "archived_at": now if closing else None}  # fmt: skip
                store.update(self.conn, "projects", item, values)
            if fields:
                self._audit("project.updated", item, fields=sorted(fields))
            if status:
                self._audit("project.status_changed", item, status_from=before["status"],
                            status_to=status)  # fmt: skip
            return store.project(self.conn, tenant, item, user)

    def set_member(self, item: UUID, member: UUID, role: str | None) -> dict[str, Any] | None:
        """``role`` = ``None`` يخرج العضو ويبقى صفه بتاريخه."""
        tenant, user, now = self.subject.tenant_id, self.subject.user_id, self.clock()
        with self._scope():
            self._project("project.manage", item)
            self._write(item)
            row = store.member_row(self.conn, item, member)
            current = row["role"] if row and row["removed_at"] is None else None
            if role is not None and current is None and user_status(self.conn, member) != "active":
                raise WorkRefused(409, "user_not_available", "لا حساب نشطاً بهذا المعرّف في الجهة")
            if role != current:
                joined = {"role": role, "added_by": user, "added_at": now}
                if role is None:
                    values = {"removed_by": user, "removed_at": now}
                    store.set_member(self.conn, item, member, values)
                elif row is None:
                    store.insert(self.conn, "project_members", {
                        "tenant_id": tenant, "project_id": item, "user_id": member,
                        **joined})  # fmt: skip
                else:
                    back = {"removed_by": None, "removed_at": None}
                    store.set_member(self.conn, item, member,
                                     {"role": role} if current else joined | back)  # fmt: skip
                self._audit("project.member_changed", item, member_id=str(member),
                            role_from=current, role_to=role)  # fmt: skip
            return store.project(self.conn, tenant, item, user) if role else None

    # --- مصادر المشروع (T-410) ---

    def sources(self, project: UUID) -> list[dict[str, Any]]:
        """أسماء المصادر المربوطة لكل عضو، بلا جذرها ولا مجلدها ولا ما فيها."""
        with self._scope():
            self._project("project.read", project)
            return self._sources(project)

    def link_source(self, project: UUID, source: UUID) -> list[dict[str, Any]]:
        tenant = self.subject.tenant_id
        with self._scope():
            self._decides_source(project, source)
            if source not in self.source_names(self.conn, tenant, [source]):
                raise _missing("source")
            self._write(project)
            if source not in {r["source_id"] for r in store.source_links(self.conn, project)}:
                store.insert(self.conn, "project_sources", {
                    "tenant_id": tenant, "project_id": project, "source_id": source,
                    "added_by": self.subject.user_id, "added_at": self.clock()})  # fmt: skip
                self._audit("project.source_linked", project, source_id=str(source))
            return self._sources(project)

    def unlink_source(self, project: UUID, source: UUID) -> None:
        with self._scope():
            self._decides_source(project, source)
            if store.drop_source(self.conn, project, source):
                self._audit("project.source_unlinked", project, source_id=str(source))

    def _decides_source(self, project: UUID, source: UUID) -> None:
        """مالك المشروع وله إدارة المصادر على المنصة معاً: الربط يفتح المصدر لأعضاء المشروع."""
        self._project("project.manage", project)
        resource = Resource("file_source", self.subject.tenant_id, str(source))
        decision = authorize(self.subject, "source.manage", resource)
        if not decision.allowed:
            raise PermissionDenied(decision)
        if not _audited(SOURCE_ACTIONS):
            raise WorkRefused(409, "contract_pending", "ربط المصادر ينتظر ضم أحداث تدقيقه")

    def _sources(self, project: UUID) -> list[dict[str, Any]]:
        links = store.source_links(self.conn, project)
        ids = [r["source_id"] for r in links]
        names = self.source_names(self.conn, self.subject.tenant_id, ids)
        return [{"source_id": str(r["source_id"]), "name": names[r["source_id"]],
                 "added_by": str(r["added_by"]), "added_at": r["added_at"].isoformat()}
                for r in links]  # fmt: skip

    # --- المهام ---

    def create_task(self, project: UUID, body: Mapping[str, Any]) -> dict[str, Any]:
        tenant, user, item, now = (
            self.subject.tenant_id,
            self.subject.user_id,
            uuid4(),
            self.clock(),
        )
        owner = body["owner_id"] or user
        executor = body["executor"] or {"kind": "human", "user_id": owner, "agent_id": None}
        with self._scope():
            self._project("task.create", project)
            texts = {n: body[n] for n in ("title", "request", "goal")}
            store.insert(self.conn, "tasks", {
                "tenant_id": tenant, "id": item, "project_id": project, "owner_id": owner,
                "created_by": user, "created_at": now, "updated_at": now, **_executor(executor),
                **store.sealed(self.conn, tenant, "tasks", item, texts)})  # fmt: skip
            self._link(project, item, body["depends_on"], now)
            self._audit("task.created", item, project_id=str(project), owner_id=str(owner),
                        executor=_plain(executor))  # fmt: skip
            return store.task(self.conn, tenant, item)

    def _link(self, project: UUID, item: UUID, wanted: Any, now: datetime) -> bool:
        """يجعل تبعيات المهمة ``wanted`` بالضبط. يعيد هل تغير شيء."""
        before, after = store.depends_on(self.conn, item), set(wanted)
        for gone in before - after:
            store.drop_dependency(self.conn, item, gone)
        for new in sorted(after - before):
            store.insert(self.conn, "task_dependencies", {
                "tenant_id": self.subject.tenant_id, "project_id": project, "task_id": item,
                "depends_on_id": new, "created_by": self.subject.user_id,
                "created_at": now})  # fmt: skip
        return before != after

    def tasks(self, project: UUID, cursor: UUID | None, size: int) -> Page:
        with self._scope():
            self._project("task.read", project)
            after = self._after(cursor, lambda c: store.task_position(self.conn, c, project))
            return self._page(store.tasks(self.conn, self.subject.tenant_id, project, after,
                                          size + 1), size)  # fmt: skip

    def task(self, item: UUID) -> dict[str, Any]:
        with self._scope():
            self._task("task.read", item)
            return store.task(self.conn, self.subject.tenant_id, item)

    def update_task(self, item: UUID, changes: Mapping[str, Any]) -> dict[str, Any]:
        tenant, now = self.subject.tenant_id, self.clock()
        with self._scope():
            project = self._task("task.manage", item)
            self._write(project)
            before = store.task(self.conn, tenant, item)
            depends = changes.get("depends_on")
            linked = depends is not None and self._link(project, item, depends, now)
            fields = {n: v for n, v in changes.items()
                      if n != "depends_on" and _plain(v) != before[n]}  # fmt: skip
            values = store.sealed(self.conn, tenant, "tasks", item, {
                n: v for n, v in fields.items() if n in ("title", "request", "goal")})  # fmt: skip
            if "owner_id" in fields:
                values["owner_id"] = fields["owner_id"]
            if "executor" in fields:
                values |= _executor(fields["executor"])
            if fields or linked:
                store.update(self.conn, "tasks", item, values | {"updated_at": now})
                people = {n: _plain(fields[n]) for n in ("owner_id", "executor") if n in fields}
                self._audit("task.updated", item, project_id=str(project),
                            fields=sorted([*fields, *(["depends_on"] if linked else [])]),
                            **people)  # fmt: skip
            return store.task(self.conn, tenant, item)

    def move_task(self, item: UUID, to: str) -> dict[str, Any]:
        """انتقال بيد إنسان. ``completed`` إغلاق مالك المهمة لها، لا اعتماد رسمي لمخرج."""
        now = self.clock()
        with self._scope():
            project = self._task("task.manage", item)
            self._write(project)
            row = store.task_row(self.conn, item)
            if row["status"] == to:
                raise WorkRefused(409, "task_transition", RULES["task_transition"])
            if to == "assigned" and not (row["executor_user_id"] or row["executor_agent_id"]):
                raise WorkRefused(409, "executor_missing", "حدد منفذ المهمة قبل التكليف")
            step = "assigned" if to == "assigned" else "closed"
            store.update(self.conn, "tasks", item, {
                "status": to, f"{step}_by": self.subject.user_id, f"{step}_at": now,
                "updated_at": now})  # fmt: skip
            self._audit("task.status_changed", item, project_id=str(project),
                        status_from=row["status"], status_to=to)  # fmt: skip
            return store.task(self.conn, self.subject.tenant_id, item)


def _executor(value: Mapping[str, Any]) -> dict[str, Any]:
    return {"executor_kind": value["kind"], "executor_user_id": value["user_id"],
            "executor_agent_id": value["agent_id"]}  # fmt: skip


def _plain(value: Any) -> Any:
    """المعرّفات نصوصاً، كما تخرج في الرد والتدقيق."""
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    return str(value) if isinstance(value, UUID) else value

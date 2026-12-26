"""مخرج التشغيل ونسخه: كتل بمعرّفات ثابتة، بلا صيغة ملف (T-426).

- **تكتبه خطوة** بـ ``write_artifact`` أو تعيد نسخة سابقة بـ ``restore_artifact``. معرّف النسخة مفتاح
  أثر الخطوة، فإعادة الخطوة أو استئنافها لا يكتب نسخة ثانية.
- **القاعدة تكتب** نوع التشغيل، وما جرى لكل كتلة منذ النسخة السابقة، وترفض التعديل والاعتماد
  (``migrations/0083_artifacts.sql``). والعقد ``artifact`` يفحص المحتوى.
- **مستواها ``L2``** (T-435): خطوة تحتاج أدنى منه تُرفض برمز ``artifact_level``.
- **ما لا يفحصه أحد هنا:** رقم في النص لم يذكره كاتبه في ``numbers``، وأن المصدر يسند الحكم. الأول
  للتحقق الحتمي في المسار (T-423)، والثاني لربط الحكم بمقطعه (T-446).
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4, uuid5

from psycopg import errors
from psycopg.types.json import Jsonb

from app.audit.api import append
from app.shared.contracts import ContractError, list_contracts, load_schema, validate
from app.work import moves, store
from app.work.pipelines import Reference, StepContext, StepFailed, digest
from app.work.service import Page, Work, WorkRefused

ACTION = "artifact.version_written"
_REFERENCE = {"type", "id", "sha256"}
CODES = {"artifact_block_type", "artifact_finding_basis", "artifact_blocks_listed", "artifact_step",
         "artifact_run_kind", "artifact_version_order", "artifact_level"}  # fmt: skip
"""قواعد القاعدة التي يحمل رمز الفشل اسمها؛ وغيرها ``artifact_invalid``."""


@dataclass(frozen=True)
class Block:
    """كتلة كما يكتبها المسار. ``key`` اسمها عنده: الاسم نفسه في نسخة لاحقة هو الكتلة نفسها."""

    key: str
    type: str
    content: Mapping[str, Any] = field(repr=False)


@dataclass(frozen=True)
class _Entry:
    id: UUID
    sha256: str


def wired() -> bool:
    return "artifact" in list_contracts() and ACTION in set(
        load_schema("audit-event")["properties"]["action"]["enum"]
    )


def write_artifact(
    ctx: StepContext, name: str, title: str, blocks: Sequence[Block], artifact: UUID | None = None
) -> Reference:
    """يكتب مخرجاً جديداً، أو نسخة تالية من ``artifact`` لمهمة الخطوة نفسها، كاملةً بكل كتلها.

    ``name`` يميز مخرجات الخطوة الواحدة. ويُستدعى آخر الخطوة: حدث تدقيقه يقفل سلسلة الجهة."""
    item = artifact or ctx.effect_key(f"artifact.{name}")
    found = [(_Entry(uuid5(item, b.key), digest({"type": b.type, "content": b.content})), b)
             for b in blocks]  # fmt: skip
    with _refusals():
        if (again := _written(ctx, name, title, [e for e, _ in found])) is not None:
            return again
        if artifact is None:
            store.insert(ctx.conn, "artifacts", {
                "tenant_id": ctx.subject.tenant_id, "id": item, "run_id": ctx.run_id,
                "created_at": ctx.now})  # fmt: skip
        elif store.artifact_row(ctx.conn, item) is None:
            raise StepFailed("unknown_artifact")
        for entry, block in found:
            _keep(ctx, item, entry, block)
        return _version(ctx, item, name, title, [e for e, _ in found])


def restore_artifact(ctx: StepContext, name: str, artifact: UUID, version: int) -> Reference:
    """نسخة جديدة بعنوان ``version`` وكتلها كما كانت."""
    old = store.version_row(ctx.conn, artifact, version)
    if old is None:
        raise StepFailed("unknown_artifact")
    title = store.Reader(ctx.conn, ctx.subject.tenant_id).text("artifact_versions", old, "title")
    entries = [_Entry(UUID(b["id"]), b["sha256"]) for b in _live(old)]
    with _refusals():
        return _written(ctx, name, title or "", entries) or _version(
            ctx, artifact, name, title or "", entries, version)  # fmt: skip


@contextmanager
def _refusals() -> Iterator[None]:
    """ما ترفضه القاعدة أو العقد لا تصلحه إعادة الخطوة: يصير رمز فشل، بلا نص من المحتوى."""
    if not wired():
        raise StepFailed("contract_pending")
    try:
        yield
    except errors.CheckViolation as exc:
        rule = exc.diag.constraint_name or ""
        raise StepFailed(rule if rule in CODES else "artifact_invalid") from None
    except (ContractError, errors.ForeignKeyViolation):
        raise StepFailed("artifact_invalid") from None


def _key(ctx: StepContext, name: str) -> UUID:
    return ctx.effect_key(f"artifact_version.{name}")


def _sha(title: str, entries: Sequence[_Entry]) -> str:
    return digest({"title": title, "blocks": [[str(e.id), e.sha256] for e in entries]})


def _written(ctx: StepContext, name: str, title: str, entries: Sequence[_Entry]
             ) -> Reference | None:  # fmt: skip
    """النسخة التي كتبها هذا المفتاح من قبل، إن وُجدت."""
    row = store.version_of_key(ctx.conn, _key(ctx, name))
    if row is None:
        return None
    if row["sha256"] != _sha(title, entries):
        raise StepFailed("artifact_key_reused")
    return Reference("artifact", row["artifact_id"], row["sha256"])


def _keep(ctx: StepContext, artifact: UUID, entry: _Entry, block: Block) -> None:
    """محتوى الكتلة، إن لم تحمله نسخة سابقة."""
    if store.has_block(ctx.conn, artifact, entry.id, entry.sha256):
        return
    tenant, item = ctx.subject.tenant_id, uuid4()
    refs = {digest(r): r for r in _references(block.content)}
    store.insert(ctx.conn, "artifact_blocks", {
        "tenant_id": tenant, "artifact_id": artifact, "block_id": entry.id,
        "sha256": entry.sha256, "id": item, "type": block.type,
        "basis": block.content.get("basis"), "refs": Jsonb(list(refs.values())),
        **store.sealed(ctx.conn, tenant, "artifact_blocks", item, {
            "content": json.dumps(block.content, ensure_ascii=False)})})  # fmt: skip


def _references(value: Any) -> Iterator[dict[str, Any]]:
    """مراجع المحتوى حيث وقعت، بلا موضعها: الموضع يبقى في النص المشفر."""
    if isinstance(value, Mapping):
        if value.keys() >= _REFERENCE:
            yield {n: value[n] for n in sorted(_REFERENCE)}
            return
        value = list(value.values())
    if isinstance(value, list | tuple):
        for part in value:
            yield from _references(part)


def _version(ctx: StepContext, artifact: UUID, name: str, title: str, entries: Sequence[_Entry],
             restored_from: int | None = None) -> Reference:  # fmt: skip
    conn, tenant, item = ctx.conn, ctx.subject.tenant_id, _key(ctx, name)
    number = store.latest_version(conn, artifact) + 1
    sha = _sha(title, entries)
    store.insert(conn, "artifact_versions", {
        "tenant_id": tenant, "artifact_id": artifact, "version": number, "id": item,
        "step_id": ctx.step_id, "sha256": sha, "restored_from": restored_from,
        "created_at": ctx.now,
        "blocks": Jsonb([{"id": str(e.id), "sha256": e.sha256} for e in entries]),
        **store.sealed(conn, tenant, "artifact_versions", item, {"title": title})})  # fmt: skip
    row = store.version_row(conn, artifact, number)
    assert row is not None  # noqa: S101 - كُتبت الآن
    found = _document(ctx.conn, tenant, row)
    validate("artifact", found)  # كما ستقرؤه الواجهة، بعد فك ما كُتب
    if not all(_consistent(b["content"]) for b in found["blocks"]):
        raise StepFailed("artifact_invalid")
    append(conn, tenant_id=tenant, actor=moves.SYSTEM, action=ACTION, resource_type="artifact",
           resource_id=str(artifact), now=ctx.now, details={
               "task_id": str(ctx.task_id), "run_id": str(ctx.run_id),
               "step_id": str(ctx.step_id), "version": number, "run_kind": row["run_kind"],
               "restored_from": restored_from, "blocks": found["version"]["changes"],
               "findings": dict(Counter(b["content"]["basis"] for b in found["blocks"]
                                        if b["type"] == "finding"))})  # fmt: skip
    return Reference("artifact", artifact, sha)


def _consistent(content: Mapping[str, Any]) -> bool:
    """ما لا يقوله المخطط: الرقم في موضعه من النص، وخلايا كل صف بعدد الأعمدة."""
    if "rows" in content:
        return all(len(row) == len(content["columns"]) for row in content["rows"])
    return all(content["text"].startswith(n["number_text"], n["offset"])
               for n in content["numbers"])  # fmt: skip


# --- القراءة ---


def _live(row: store.Row) -> list[dict[str, str]]:
    return [b for b in row["blocks"] if b["change"] != "dropped"]


def _head(reader: store.Reader, row: store.Row) -> dict[str, Any]:
    changes = Counter(b["change"] for b in row["blocks"])
    return {
        "id": str(row["id"]), "number": row["version"], "status": row["status"],
        "title": reader.text("artifact_versions", row, "title"), "sha256": row["sha256"],
        "run_id": str(row["run_id"]), "step_id": str(row["step_id"]),
        "restored_from": row["restored_from"], "created_at": row["created_at"].isoformat(),
        "changes": {c: changes[c] for c in ("new", "changed", "unchanged", "dropped")},
    }  # fmt: skip


def _document(conn: Any, tenant: UUID, row: store.Row) -> dict[str, Any]:
    """المخرج بعقد ``artifact`` عند نسخة واحدة."""
    reader, artifact = store.Reader(conn, tenant), row["artifact_id"]
    texts = {(str(b["block_id"]), b["sha256"]): reader.text("artifact_blocks", b, "content")
             for b in store.block_rows(conn, artifact, row["version"])}  # fmt: skip
    return {
        "id": str(artifact), "tenant_id": str(tenant), "project_id": str(row["project_id"]),
        "task_id": str(row["task_id"]), "run_kind": row["run_kind"],
        "latest_version": store.latest_version(conn, artifact), "version": _head(reader, row),
        "blocks": [b | {"content": json.loads(texts[b["id"], b["sha256"]] or "null")}
                   for b in _live(row)],
        "dropped": [{n: b[n] for n in ("id", "type", "sha256")} for b in row["blocks"]
                    if b["change"] == "dropped"],
    }  # fmt: skip


@dataclass(frozen=True)
class Artifacts(Work):
    """قراءة المخرج لمن يقرأ تشغيله (``run.read``): أعضاء المشروع."""

    def _open(self, item: UUID) -> None:
        if not wired():
            raise WorkRefused(409, "contract_pending", "عقد المخرج لم يُضم بعد")
        row = store.artifact_row(self.conn, item)
        place = row and store.run_place(self.conn, row["run_id"], self.subject.user_id)
        self._require("run.read", "artifact", item, place or None)

    def read(self, item: UUID, version: int | None) -> dict[str, Any]:
        with self._scope():
            self._open(item)
            number = store.latest_version(self.conn, item) if version is None else version
            row = store.version_row(self.conn, item, number)
            if row is None:
                raise WorkRefused(404, "unknown_version", "لا نسخة بهذا الرقم من هذا المخرج")
            return _document(self.conn, self.subject.tenant_id, row)

    def versions(self, item: UUID, cursor: UUID | None, size: int) -> Page:
        """النسخ بلا كتلها، الأحدث أولاً."""
        with self._scope():
            self._open(item)
            after = self._after(cursor, lambda c: store.version_position(self.conn, item, c))
            reader = store.Reader(self.conn, self.subject.tenant_id)
            return self._page([_head(reader, r) for r in store.version_rows(
                self.conn, item, after, size + 1)], size)  # fmt: skip

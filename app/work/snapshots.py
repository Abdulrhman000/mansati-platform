"""لقطة ما عمل به التشغيل: كاملة أو لا تشغيل (T-421؛ DS-10.R007).

``AgentSource`` يملأها من خارج ``work``. ومحتواها في عقد ``run`` (``$defs.snapshot_document``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.policy.api import Subject
from app.shared.tenancy import Connection
from app.work import store
from app.work.pipelines import Pipeline, digest

SOURCE_PARTS = ("definition", "charter", "skills", "models", "engines", "policy_bundle")
"""ما يأتي من ``AgentSource``، و ``None`` غياب. والقائمة الفارغة قيمة: لا نموذج في المسار."""
PARTS = (*SOURCE_PARTS, "prompts", "pipeline", "autonomy")


class AgentRefused(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """وكيل لا يبدأ به تشغيل، برمز ثابت ورسالة للمستخدم."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Capture:
    """الوكيل كما هو الآن. ``ceiling`` أدنى سقوفه: استقلاليته، ونضجه، وسقف كل مهارة فيه."""

    kind: str
    agent_id: UUID
    member: str | None
    revision: int
    autonomy: str
    ceiling: str
    parts: Mapping[str, Any] = field(repr=False)


class AgentSource(Protocol):
    def capture(
        self, conn: Connection, subject: Subject, agent_id: UUID, member: str | None,
        task_types: Sequence[str],
    ) -> Capture:  # fmt: skip
        """داخل ``tenant_scope``. يرفع ``AgentRefused``. لا يشترط أن يكون الوكيل منشوراً."""
        ...

    def stopped(
        self, conn: Connection, subject: Subject, kind: str, agent_id: UUID, member: str | None
    ) -> str | None:
        """رمز ما يمنع الوكيل من خطوة أخرى (أُوقف، أو تقاعد، أو زال)، أو ``None``."""
        ...

    def ceiling(
        self, conn: Connection, subject: Subject, kind: str, agent_id: UUID, member: str | None
    ) -> str:
        """سقف الوكيل الآن، بحساب ``Capture.ceiling`` نفسه. يرفع ``AgentRefused`` إن سقط تفويضه أو
        تعذّرت قراءته."""
        ...


def missing(parts: Mapping[str, Any]) -> list[str]:
    return [name for name in SOURCE_PARTS if parts.get(name) is None]


def document(found: Capture, pipeline: Pipeline, requested: str, effective: str) -> dict[str, Any]:
    prompts = [{"step": s.name, "sha256": digest(s.prompt), "text": s.prompt}
               for s in pipeline.steps if s.prompt]  # fmt: skip
    return {
        **{name: found.parts[name] for name in SOURCE_PARTS}, "prompts": prompts,
        "pipeline": {"name": pipeline.name, "version": pipeline.version,
                     "sha256": pipeline.sha256},
        "autonomy": {"requested": requested, "effective": effective},
    }  # fmt: skip


def keep(conn: Connection, tenant: UUID, value: Mapping[str, Any], now: datetime) -> UUID:
    """معرّف اللقطة ذات هذه البصمة: قائمة، أو جديدة."""
    sha = digest(value)
    found = store.snapshot_id(conn, sha)
    if found is None:
        item = uuid4()
        store.insert(conn, "agent_snapshots", {
            "tenant_id": tenant, "id": item, "sha256": sha, "created_at": now,
            **store.sealed(conn, tenant, "agent_snapshots", item, {
                "document": json.dumps(value, ensure_ascii=False)})},
            unless_exists=True)  # fmt: skip
        found = store.snapshot_id(conn, sha)
        assert found is not None  # noqa: S101 - كُتبت الآن هنا أو في طلب متزامن
    return found

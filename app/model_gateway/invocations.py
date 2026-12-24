"""سجل ``model_invocation`` وحساب المستهلك (C9 §التسجيل، T-009d؛ DS-10.R027، DS-11.R003).

- **بلا نص:** ``prompt_sha256`` (sha256 للرسائل بصيغة JSON ثابتة) و ``prompt_chars`` فقط.
- **العقد:** ``to_contract()`` يعطي وثيقة ``model-invocation`` 1.1.0 بلا تحويل (Q-81): الفئة
  الحقيقية في ``adapter`` (``local`` و ``sovereign_private`` و ``hosted_public`` و ``mock``)، ومعها
  ``adapter_name`` و ``reasoning_effort`` و ``max_tokens`` و ``cost`` و ``currency`` و
  ``department_id`` و ``capability``. يُتحقق منها قبل كل كتابة.
- **الصلة (T-205-cost، Q-332):** ``agent_id`` و ``procedure_id`` حين يعرفهما المستدعي. العمودان
  يُكتبان دائماً، وفي الوثيقة حين يضمهما العقد (المقترح 1.5.0)؛ وما لا صلة له يبقى بلا صلة.
- **الحفظ:** ``PgInvocationLog`` يكتب الصف وحدث تدقيقه في معاملة واحدة تحت ``tenant_scope`` (RLS،
  migrations/0017)، **باتصال خاص قصير** لا بمعاملة المستدعي: الاستدعاء الخارجي وقع وكلّف ولو تراجعت
  معاملة المهمة بعده (Q-68)، فسجله وسقفه لا يتراجعان معها.
- **التدقيق (audit-event 1.6.0):** ``success`` و ``error`` و ``timeout`` ← ``model.invoked``؛
  ``blocked_by_classification`` ← ``model.blocked_by_classification``؛ ``blocked_by_cap`` ←
  ``model.token_cap_reached``؛ ``blocked_by_g2`` ← ``model.blocked_by_g2`` (Q-82).
  التفاصيل بلا موجّه ولا رد ولا مفتاح.
- **رفض الحواجز (audit-event 1.7.0، Q-93):** حدث ``model.guardrail_refused`` واحد بالرمز وحده، بلا
  محتوى. رفض المخرجات استدعاء وقع فعلاً: صفه ``error`` برمز المخالفة، وحدثه الوحيد
  ``model.guardrail_refused`` بدل ``model.invoked``. رفض المدخلات قبل أي استدعاء: لا صف، و
  ``refused()`` يكتب الحدث وحده لمستأجر سياق الاستدعاء (``CallContext``) وفاعله.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, Protocol, get_args
from uuid import UUID

from app.audit.api import Actor, append
from app.model_gateway.caps import CapScope
from app.model_gateway.routing import AdapterClass
from app.shared.contracts import load_schema, validate
from app.shared.db import DbSettings
from app.shared.tenancy import tenant_scope

Status = Literal[
    "success", "error", "timeout", "blocked_by_classification", "blocked_by_cap", "blocked_by_g2"
]
Classification = Literal["public", "internal", "confidential", "secret"]

AuditOutcome = Literal["success", "denied", "failure"]
AUDIT_ACTION: Mapping[str, tuple[str, AuditOutcome]] = {
    "success": ("model.invoked", "success"),
    "error": ("model.invoked", "failure"),
    "timeout": ("model.invoked", "failure"),
    "blocked_by_classification": ("model.blocked_by_classification", "denied"),
    "blocked_by_cap": ("model.token_cap_reached", "denied"),
    "blocked_by_g2": ("model.blocked_by_g2", "denied"),
}
GUARDRAIL_REFUSED: tuple[str, AuditOutcome] = ("model.guardrail_refused", "denied")
# رموز حاجز المخرجات (``guardrails.output_violation``): صف ``error`` بها حدثه رفض حاجز.
OutputViolation = Literal["output_too_large", "output_pii_leak"]
OUTPUT_GUARDRAIL_CODES = frozenset(get_args(OutputViolation))


def audit_action(invocation: Invocation) -> tuple[str, AuditOutcome]:
    if invocation.status == "error" and invocation.error_code in OUTPUT_GUARDRAIL_CODES:
        return GUARDRAIL_REFUSED
    return AUDIT_ACTION[invocation.status]


def format_timestamp(moment: datetime) -> str:
    """UTC بلاحقة Z كطوابع التدقيق (``date-time`` في العقد)."""
    if moment.utcoffset() is None:
        raise ValueError("الطابع الزمني يجب أن يحمل منطقة زمنية")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def prompt_fingerprint(messages: Sequence[Mapping[str, str]]) -> tuple[str, int]:
    """بصمة الموجّه وعدد أحرف محتواه؛ النص نفسه لا يُخزن."""
    canonical = json.dumps(
        [dict(m) for m in messages], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return digest, sum(len(m.get("content", "")) for m in messages)


@dataclass(frozen=True)
class Invocation:
    id: UUID
    tenant_id: UUID
    task_type: str
    adapter_name: str
    adapter_class: AdapterClass
    model: str
    data_classification: Classification
    reasoning_effort: str
    max_tokens: int
    status: Status
    started_at: datetime
    department_id: UUID | None = None
    capability: str | None = None
    prompt_sha256: str | None = None
    prompt_chars: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: Decimal | None = None
    currency: str | None = None
    latency_ms: int | None = None
    error_code: str | None = None
    finished_at: datetime | None = None
    agent_id: UUID | None = None
    procedure_id: UUID | None = None

    def to_contract(self) -> dict[str, object]:
        """وثيقة ``model-invocation`` 1.1.0؛ التكلفة رقم JSON والدقيقة في عمود ``numeric``."""
        links = {"agent_id": self.agent_id, "procedure_id": self.procedure_id}
        known = load_schema("model-invocation")["properties"]
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "task_type": self.task_type,
            "adapter": self.adapter_class.value,
            "adapter_name": self.adapter_name,
            "model": self.model,
            "data_classification": self.data_classification,
            "prompt_sha256": self.prompt_sha256,
            "prompt_chars": self.prompt_chars,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "latency_ms": self.latency_ms,
            "status": self.status,
            "error_code": self.error_code,
            "started_at": format_timestamp(self.started_at),
            "finished_at": None if self.finished_at is None else format_timestamp(self.finished_at),
            "reasoning_effort": self.reasoning_effort,
            "max_tokens": self.max_tokens,
            "cost": None if self.cost is None else float(self.cost),
            "currency": self.currency,
            "department_id": None if self.department_id is None else str(self.department_id),
            "capability": self.capability,
            **{k: None if v is None else str(v) for k, v in links.items() if k in known},
        }

    def audit_details(self) -> dict[str, object]:
        links = {"agent_id": self.agent_id, "procedure_id": self.procedure_id}
        return {
            **{k: str(v) for k, v in links.items() if v is not None},
            "invocation_id": str(self.id),
            "task_type": self.task_type,
            "adapter": self.adapter_name,
            "adapter_class": self.adapter_class.value,
            "model": self.model,
            "data_classification": self.data_classification,
            "status": self.status,
            "error_code": self.error_code,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }


class InvocationLog(Protocol):
    def record(self, invocation: Invocation, actor: Actor) -> None: ...

    def used(self, tenant_id: UUID, scope: CapScope, scope_id: str, since: datetime) -> int: ...

    def refused(self, tenant_id: UUID, actor: Actor, code: str, now: datetime) -> None: ...


_INSERT = """
INSERT INTO model_gateway.invocations
    (tenant_id, id, task_type, adapter_name, adapter_class, model, data_classification,
     department_id, capability, reasoning_effort, prompt_sha256, prompt_chars, max_tokens,
     input_tokens, output_tokens, cost, currency, latency_ms, status, error_code, started_at,
     finished_at, agent_id, procedure_id)
VALUES (%s, %s,
        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
# التوكنز المعروفة؛ ورد ناجح بلا usage يُحسب بحده الأعلى max_tokens للمخرج.
_USED = """
SELECT COALESCE(SUM(COALESCE(input_tokens, 0)
           + COALESCE(output_tokens, CASE WHEN status = 'success' THEN max_tokens ELSE 0 END)), 0)
  FROM model_gateway.invocations
 WHERE tenant_id = %s AND started_at >= %s
"""
_SCOPE_FILTER: Mapping[str, str] = {
    "tenant": "",
    "department": " AND department_id = %s",
    "capability": " AND capability = %s",
}


class PgInvocationLog:
    def __init__(self, db: DbSettings) -> None:
        self._db = db

    def record(self, invocation: Invocation, actor: Actor) -> None:
        validate("model-invocation", invocation.to_contract())
        action, outcome = audit_action(invocation)
        i = invocation
        with self._db.connect() as conn, tenant_scope(conn, i.tenant_id):
            conn.execute(
                _INSERT,
                (
                    i.tenant_id, i.id, i.task_type, i.adapter_name, i.adapter_class.value,
                    i.model, i.data_classification,
                    None if i.department_id is None else str(i.department_id), i.capability,
                    i.reasoning_effort, i.prompt_sha256, i.prompt_chars, i.max_tokens,
                    i.input_tokens, i.output_tokens, i.cost, i.currency, i.latency_ms,
                    i.status, i.error_code, i.started_at, i.finished_at,
                    i.agent_id, i.procedure_id,
                ),
            )  # fmt: skip
            append(
                conn,
                tenant_id=i.tenant_id,
                actor=actor,
                action=action,
                resource_type="model_invocation",
                resource_id=str(i.id),
                outcome=outcome,
                details=i.audit_details(),
                now=i.finished_at or i.started_at,
            )

    def refused(self, tenant_id: UUID, actor: Actor, code: str, now: datetime) -> None:
        """رفض حاجز المدخلات: حدث تدقيق واحد بالرمز، بلا صف استدعاء ولا محتوى."""
        action, outcome = GUARDRAIL_REFUSED
        with self._db.connect() as conn, tenant_scope(conn, tenant_id):
            append(
                conn,
                tenant_id=tenant_id,
                actor=actor,
                action=action,
                resource_type="model_gateway",
                outcome=outcome,
                details={"code": code, "stage": "input"},
                now=now,
            )

    def used(self, tenant_id: UUID, scope: CapScope, scope_id: str, since: datetime) -> int:
        query = _USED + _SCOPE_FILTER[scope]
        params: tuple[object, ...] = (tenant_id, since)
        if scope != "tenant":
            params += (scope_id,)
        with self._db.connect() as conn, tenant_scope(conn, tenant_id):
            row = conn.execute(query, params).fetchone()
        return int(str(row[0])) if row else 0  # SUM يعيد numeric

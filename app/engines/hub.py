"""مركز المحركات: ``run(engine_id, inputs, triggered_by) -> DecisionRecord`` (C17، T-015c؛
DS-01.R007، DS-01.R008، DS-10.R004، DS-12.R005).

``run`` بالترتيب:
1. **الصلاحية والرخصة:** ``require(subject, "engine.run", ...)`` (فئة ``TASK_START``). الإجراء لفاعل
   النظام وحده: السياق المالك يصرّح للمستخدم بإجرائه هو ثم يشغّل المحرك بفاعل النظام لمستأجره، كما
   في البوابة (Q-80). في ``expired`` و ``clock_rollback`` و ``invalid`` لا قرار جديد؛ القراءة
   (``decision_record.read``) تبقى إلا في ``invalid``.
2. **المدخلات:** التحقق بنموذج المحرك، ثم حد الحجم على صيغتها الثابتة، ثم ``input_hash``.
3. **الحساب** بالبذرة (``seeded``: الممررة أو المولدة، وتُحفظ) ثم حد المدة، ثم التحقق من المخرجات
   و ``output_hash``.
4. **الحفظ** في معاملة المستدعي (``record.insert``)، مع حدث تدقيق إن وُجد إجراؤه في العقد (أدناه).

``replay`` يعيد حساب سجل محفوظ من لقطة مدخلاته وبذرته ويقارن البصمتين (A2)، دون كتابة. يرفض إن تغير
إصدار المحرك المسجل: القرار القديم يُعاد بإصداره لا بغيره.

**التدقيق (مقترح ``audit-event`` 1.10.0):** لا إجراء لسجل القرار في ``audit-event`` 1.9.0. الحدث
``engine.decision_recorded`` يُكتب فقط حين يضمه العقد (``decision_audit_wired``)؛ حتى ذلك السجل نفسه
إلحاقي ببصمتيه، ولا حدث تدقيق له. ولا حدث نطاق (C18): لا نوع له معرّف بعد (المقترح في وصف الـ PR).
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.engines.port import (
    MAX_SEED,
    Engine,
    EngineBudgetExceeded,
    EngineError,
    EngineSettings,
    TriggeredBy,
    UnknownEngine,
    canonical_json,
    check_engine,
    digest,
    validate_inputs,
    validate_output,
)
from app.engines.record import DecisionRecord, insert, load, scoped
from app.policy.api import Resource, Subject, require
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection

DECISION_AUDIT_ACTION = "engine.decision_recorded"
HUB_ACTOR = Actor(type="system", id="engines.hub")


def decision_audit_wired() -> bool:
    """هل يضم عقد ``audit-event`` إجراء سجل القرار؟ لا كتابة لإجراء خارج العقد."""
    actions = load_schema("audit-event")["properties"]["action"]["enum"]
    return DECISION_AUDIT_ACTION in actions


class EngineVersionMismatch(EngineError):  # noqa: N818 - اسم الحالة
    """السجل من إصدار محرك غير المسجل الآن؛ لا يُعاد بإصدار آخر."""


@dataclass(frozen=True)
class Replay:
    record: DecisionRecord
    input_hash: str
    output_hash: str

    @property
    def reproduced(self) -> bool:
        return (self.input_hash, self.output_hash) == (
            self.record.input_hash,
            self.record.output_hash,
        )


@dataclass(frozen=True)
class Simulation:
    """حساب بلا سجل: مدخله فرضي، فلا يُستشهد به ولا يُحفظ."""

    engine_id: str
    engine_version: str
    input_hash: str
    output_hash: str
    output: dict[str, Any]


@dataclass(frozen=True)
class _Computed:
    inputs: dict[str, Any]
    input_hash: str
    output: dict[str, Any]
    output_hash: str
    rationale_keys: tuple[str, ...]


class EngineHub:
    def __init__(
        self,
        settings: EngineSettings,
        *,
        clock: Callable[[], datetime] | None = None,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timer = timer
        self._engines: dict[str, Engine[Any, Any]] = {}

    def register(self, engine: Engine[Any, Any]) -> None:
        check_engine(engine)
        if engine.engine_id in self._engines:
            raise EngineError(f"المحرك مسجل مسبقاً: {engine.engine_id}")
        self._engines[engine.engine_id] = engine

    def engine(self, engine_id: str) -> Engine[Any, Any]:
        try:
            return self._engines[engine_id]
        except KeyError:
            raise UnknownEngine(f"محرك غير مسجل: {engine_id}") from None

    def catalog(self) -> list[dict[str, Any]]:
        return [self._engines[name].describe() for name in sorted(self._engines)]

    def run(
        self,
        conn: Connection,
        subject: Subject,
        engine_id: str,
        inputs: Mapping[str, Any],
        *,
        triggered_by: TriggeredBy,
        seed: int | None = None,
        supersedes: UUID | None = None,
    ) -> DecisionRecord:
        tenant_id = subject.tenant_id
        require(subject, "engine.run", Resource("decision_record", tenant_id))
        engine = self.engine(engine_id)
        if supersedes is not None and load(conn, tenant_id, supersedes).engine_id != engine_id:
            raise EngineError("السجل الجديد يحل محل سجل للمحرك نفسه فقط")
        seed = self._seed(engine, seed)
        computed = self._compute(engine, inputs, seed)
        record = DecisionRecord(
            id=uuid4(), tenant_id=tenant_id, engine_id=engine_id,
            engine_version=engine.version, determinism=engine.determinism, seed=seed,
            input_hash=computed.input_hash, output_hash=computed.output_hash,
            inputs=computed.inputs, output=computed.output,
            rationale_keys=computed.rationale_keys, computed_at=self._clock(),
            triggered_by=triggered_by, supersedes=supersedes,
        )  # fmt: skip
        insert(conn, record)
        if decision_audit_wired():
            self._audit(conn, record)
        return record

    def simulate(self, subject: Subject, engine_id: str, inputs: Mapping[str, Any]) -> Simulation:
        """المحرك نفسه بحدوده نفسها على مدخل فرضي (C30، T-211): بلا اتصال بقاعدة، فلا سجل قرار ولا
        تدقيق ولا كتابة. للمحرك الحتمي التام وحده."""
        require(subject, "engine.run", Resource("decision_record", subject.tenant_id))
        engine = self.engine(engine_id)
        if engine.determinism != "exact":
            raise EngineError(f"المحاكاة لمحرك حتمي تام، وليس {engine_id}")
        made = self._compute(engine, inputs, None)
        return Simulation(engine_id, engine.version, made.input_hash, made.output_hash, made.output)

    def get(self, conn: Connection, subject: Subject, record_id: UUID) -> DecisionRecord:
        require(subject, "decision_record.read",
                Resource("decision_record", subject.tenant_id, str(record_id)))  # fmt: skip
        return load(conn, subject.tenant_id, record_id)

    def replay(self, conn: Connection, subject: Subject, record_id: UUID) -> Replay:
        record = self.get(conn, subject, record_id)
        engine = self.engine(record.engine_id)
        if engine.version != record.engine_version:
            raise EngineVersionMismatch(
                f"السجل من {record.engine_id} {record.engine_version} والمسجل {engine.version}"
            )
        computed = self._compute(engine, record.inputs, record.seed)
        return Replay(record, computed.input_hash, computed.output_hash)

    @staticmethod
    def _seed(engine: Engine[Any, Any], seed: int | None) -> int | None:
        if engine.determinism == "exact":
            if seed is not None:
                raise EngineError(f"المحرك {engine.engine_id} حتمي تام لا يقبل بذرة")
            return None
        if seed is None:
            return secrets.randbelow(MAX_SEED + 1)
        if not 0 <= seed <= MAX_SEED:
            raise EngineError("البذرة خارج المدى [0, 2^63 - 1]")
        return seed

    def _compute(
        self, engine: Engine[Any, Any], inputs: Mapping[str, Any], seed: int | None
    ) -> _Computed:
        limits = self._settings.limits_for(engine.engine_id)
        model = validate_inputs(engine, inputs)
        data = model.model_dump(mode="json")
        if len(canonical_json(data)) > limits.max_input_bytes:
            raise EngineBudgetExceeded(
                f"مدخلات {engine.engine_id} أكبر من {limits.max_input_bytes} بايت؛ جزّئها"
            )
        started = self._timer()
        result = engine.compute(model, seed)
        if self._timer() - started > limits.max_seconds:
            raise EngineBudgetExceeded(
                f"تجاوز {engine.engine_id} مدته القصوى {limits.max_seconds} ثانية"
            )
        output = validate_output(engine, result.output)
        keys = tuple(result.rationale_keys)
        return _Computed(data, digest(data), output, digest(output), keys)

    @staticmethod
    def _audit(conn: Connection, record: DecisionRecord) -> None:
        with scoped(conn, record.tenant_id):
            append(
                conn,
                tenant_id=record.tenant_id,
                actor=HUB_ACTOR,
                action=DECISION_AUDIT_ACTION,
                resource_type="decision_record",
                resource_id=str(record.id),
                details={
                    "engine_id": record.engine_id,
                    "engine_version": record.engine_version,
                    "input_hash": record.input_hash,
                    "output_hash": record.output_hash,
                    "triggered_by": record.triggered_by,
                },
                now=record.computed_at,
            )

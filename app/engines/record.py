"""سجل القرار ``decision_record`` وحفظه تحت RLS (C17، T-015b؛ DS-01.R008، DS-10.R031).

``DecisionRecord.to_contract()`` وثيقة ``decision-record`` 1.0.0 بلا تحويل، يُتحقق منها قبل كل كتابة
وبعد كل قراءة. لقطة المدخلات (``inputs``) خارج العقد: العقد يحمل مرجعها ``inputs_ref`` فقط.

**الحفظ** (migrations/0023) على اتصال المستدعي وفي معاملته، تحت ``tenant_scope`` لمستأجر السجل:
يُثبَّت القرار مع أثره في السياق المالك أو يتراجع معه، كما في الـ Outbox. المدخلات والمخرجات مشفرة
بمفتاح بيانات المستأجر، والبيانات المرتبطة المستأجر والعمود ومعرّف السجل (``app/shared/keyring.py``):
نقل النص المشفر إلى سجل آخر يفشل فكّه.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.engines.port import Determinism, EngineError, TriggeredBy
from app.shared.contracts import validate
from app.shared.keyring import decrypt_json, encrypt_json
from app.shared.tenancy import Connection, tenant_scope

INPUTS_COLUMN = "engines.decision_records.inputs"
OUTPUT_COLUMN = "engines.decision_records.output"


class DecisionRecordNotFound(EngineError):  # noqa: N818 - اسم الحالة لا الخطأ
    """لا سجل بهذا المعرّف للمستأجر (أو هو لمستأجر آخر؛ RLS لا يفرّق بينهما)."""


def inputs_ref(record_id: UUID) -> str:
    """مرجع لقطة المدخلات: محفوظة مشفرة في صف السجل نفسه."""
    return f"{INPUTS_COLUMN}:{record_id}"


def format_timestamp(moment: datetime) -> str:
    if moment.utcoffset() is None:
        raise ValueError("الطابع الزمني يجب أن يحمل منطقة زمنية")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class DecisionRecord:
    id: UUID
    tenant_id: UUID
    engine_id: str
    engine_version: str
    determinism: Determinism
    seed: int | None
    input_hash: str
    output_hash: str
    inputs: Mapping[str, Any]
    output: Mapping[str, Any]
    rationale_keys: tuple[str, ...]
    computed_at: datetime
    triggered_by: TriggeredBy
    supersedes: UUID | None = None

    @property
    def inputs_ref(self) -> str:
        return inputs_ref(self.id)

    def to_contract(self) -> dict[str, object]:
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "engine_id": self.engine_id,
            "engine_version": self.engine_version,
            "determinism": self.determinism,
            "seed": self.seed,
            "input_hash": self.input_hash,
            "output_hash": self.output_hash,
            "inputs_ref": self.inputs_ref,
            "output": dict(self.output),
            "rationale_keys": list(self.rationale_keys),
            "computed_at": format_timestamp(self.computed_at),
            "triggered_by": self.triggered_by,
            "supersedes": None if self.supersedes is None else str(self.supersedes),
        }

    def explain(self) -> dict[str, object]:
        """أثر القرار الحتمي (DS-01.R008): المحرك وإصداره، والمدخلات، والعوامل الحاكمة، والمخرج."""
        return {
            "engine_id": self.engine_id,
            "engine_version": self.engine_version,
            "inputs": dict(self.inputs),
            "rationale_keys": list(self.rationale_keys),
            "output": dict(self.output),
            "input_hash": self.input_hash,
            "output_hash": self.output_hash,
        }


_INSERT = """
INSERT INTO engines.decision_records
    (tenant_id, id, engine_id, engine_version, determinism, seed, input_hash, output_hash,
     inputs_ref, inputs_enc, output_enc, rationale_keys, computed_at, triggered_by, supersedes)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
_SELECT = """
SELECT tenant_id, id, engine_id, engine_version, determinism, seed, input_hash, output_hash,
       inputs_enc, output_enc, rationale_keys, computed_at, triggered_by, supersedes
  FROM engines.decision_records
 WHERE id = %s
"""


@contextmanager
def scoped(conn: Connection, tenant_id: UUID) -> Iterator[Connection]:
    """``tenant_scope`` يرفض معاملة مستدعٍ في نطاق مستأجر آخر بدل أن يبدّله (كـ ``publish``)."""
    if conn.info.transaction_status:  # معاملة مفتوحة: لا تُبدَّل نطاقها
        row = conn.execute("SELECT current_setting('app.tenant_id', true)").fetchone()
        if row is not None and row[0] not in (None, "", str(tenant_id)):
            raise EngineError("سجل القرار لمستأجر غير مستأجر المعاملة")
    with tenant_scope(conn, tenant_id):
        yield conn


def insert(conn: Connection, record: DecisionRecord) -> None:
    validate("decision-record", record.to_contract())
    r = record
    with scoped(conn, r.tenant_id):
        inputs = encrypt_json(conn, r.tenant_id, INPUTS_COLUMN, r.id, r.inputs)
        output = encrypt_json(conn, r.tenant_id, OUTPUT_COLUMN, r.id, r.output)
        conn.execute(
            _INSERT,
            (r.tenant_id, r.id, r.engine_id, r.engine_version, r.determinism, r.seed,
             r.input_hash, r.output_hash, r.inputs_ref, inputs, output, list(r.rationale_keys),
             r.computed_at, r.triggered_by, r.supersedes),
        )  # fmt: skip


def load(conn: Connection, tenant_id: UUID, record_id: UUID) -> DecisionRecord:
    with scoped(conn, tenant_id):
        row = conn.execute(_SELECT, (record_id,)).fetchone()
        if row is None:
            raise DecisionRecordNotFound("لا سجل قرار بهذا المعرّف")
        inputs = decrypt_json(conn, tenant_id, INPUTS_COLUMN, record_id, row[8])
        output = decrypt_json(conn, tenant_id, OUTPUT_COLUMN, record_id, row[9])
    record = DecisionRecord(
        id=row[1], tenant_id=row[0], engine_id=row[2], engine_version=row[3],
        determinism=row[4], seed=row[5], input_hash=row[6], output_hash=row[7], inputs=inputs,
        output=output, rationale_keys=tuple(row[10]), computed_at=row[11], triggered_by=row[12],
        supersedes=row[13],
    )  # fmt: skip
    validate("decision-record", record.to_contract())
    return record

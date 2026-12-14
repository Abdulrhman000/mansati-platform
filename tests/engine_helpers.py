"""مساعدات اختبار محركات T-107: تشغيل محرك صافٍ بلا قاعدة، و A2 على الهب بمخزن مزيف."""

from __future__ import annotations

import random
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from app.commercial.api import LicenseState
from app.engines.api import Engine, EngineHub, EngineLimits, EngineSettings
from app.engines.port import digest, validate_inputs, validate_output
from app.policy.api import Subject

TENANT = uuid.UUID("22222222-2222-4222-8222-222222222222")
T0 = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
A2_RERUNS = 50  # mvp-acceptance A2: 50 إعادة تشغيل على لقطة بيانات ثابتة


def ids(n: int, seed: int = 0) -> list[str]:
    rng = random.Random(seed)  # noqa: S311 - معرّفات اختبار ثابتة لا أمن
    return [str(uuid.UUID(int=rng.getrandbits(128), version=4)) for _ in range(n)]


def compute(engine: Engine[Any, Any], inputs: Mapping[str, Any]) -> tuple[dict[str, Any], tuple]:
    """المخرج بصيغة JSON ومفاتيح التبرير، عبر تحقق المنفذ نفسه (بلا هب)."""
    model = validate_inputs(engine, inputs)
    result = engine.compute(model, None)
    return validate_output(engine, result.output), tuple(result.rationale_keys)


def hashes(engine: Engine[Any, Any], inputs: Mapping[str, Any]) -> tuple[str, str]:
    model = validate_inputs(engine, inputs)
    output = validate_output(engine, engine.compute(model, None).output)
    return digest(model.model_dump(mode="json")), digest(output)


def hub_with(*engines: Engine[Any, Any], max_bytes: int = 1 << 20) -> EngineHub:
    hub = EngineHub(EngineSettings(EngineLimits(max_bytes, 30)), clock=lambda: T0)
    for engine in engines:
        hub.register(engine)
    return hub


def system() -> Subject:
    return Subject.for_system(TENANT, LicenseState.ACTIVE)


def a2(monkeypatch: Any, engine: Engine[Any, Any], inputs: Mapping[str, Any]) -> set[str]:
    """A2 عبر الهب: 50 تشغيلاً بسجلات قرار، وإعادة إنتاج كل سجل؛ يعيد البصمات المختلفة للمخرج."""
    from tests.unit.test_engines import FakeStore

    FakeStore(monkeypatch)
    hub = hub_with(engine)
    records = [
        hub.run(None, system(), engine.engine_id, inputs, triggered_by="pipeline")
        for _ in range(A2_RERUNS)
    ]
    assert len({r.input_hash for r in records}) == 1
    assert all(hub.replay(None, system(), r.id).reproduced for r in records)
    return {r.output_hash for r in records}

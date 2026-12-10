"""T-015: منفذ المحركات S4 بلا قاعدة: البصمات، والتحقق، والحدود، والحتمية، والمحرك التجريبي."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal, getcontext, localcontext

import pytest
from pydantic import BaseModel

from app.commercial.api import LicenseState
from app.engines import hub as hub_module
from app.engines.api import (
    DecisionRecord,
    Engine,
    EngineBudgetExceeded,
    EngineError,
    EngineHub,
    EngineLimits,
    EngineResult,
    EngineSettings,
    EngineVersionMismatch,
    InvalidEngineInput,
    InvalidEngineOutput,
    UnknownEngine,
    WeightedSum,
)
from app.engines.port import canonical_json, check_engine, digest
from app.policy.api import Grant, PermissionDenied, Role, Subject
from app.shared.config import Setting
from app.shared.contracts import ContractError, validate

TENANT = uuid.UUID("11111111-1111-4111-8111-111111111111")
T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
SNAPSHOT = {
    "items": [
        {"key": "leadership", "value": "0.75", "weight": "3"},
        {"key": "strategy", "value": "0.4", "weight": "2"},
        {"key": "people", "value": "0.9", "weight": "1.5"},
    ]
}
SETTINGS = EngineSettings(EngineLimits(max_input_bytes=4096, max_seconds=5))


def system(state: LicenseState | None = LicenseState.ACTIVE) -> Subject:
    return Subject.for_system(TENANT, state)


class FakeStore:
    """يحل محل ``record.insert`` و ``record.load`` وكاتب التدقيق في الهب، بلا قاعدة."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.rows: dict[uuid.UUID, DecisionRecord] = {}
        self.audits: list[dict] = []
        monkeypatch.setattr(hub_module, "insert", self.insert)
        monkeypatch.setattr(hub_module, "load", self.load)
        monkeypatch.setattr(hub_module, "append", lambda conn, **kw: self.audits.append(kw))
        monkeypatch.setattr(hub_module, "scoped", _null_scope)

    def insert(self, conn, record: DecisionRecord) -> None:
        validate("decision-record", record.to_contract())
        self.rows[record.id] = record

    def load(self, conn, tenant_id, record_id) -> DecisionRecord:
        return self.rows[record_id]


@pytest.fixture
def hub(monkeypatch) -> EngineHub:
    FakeStore(monkeypatch)
    engines = EngineHub(SETTINGS, clock=lambda: T0)
    engines.register(WeightedSum())
    return engines


# --- الصيغة الثابتة والبصمة ---


def test_canonical_json_sorts_keys_without_spaces_and_keeps_arabic():
    assert canonical_json({"b": 1, "a": "قيادة"}) == '{"a":"قيادة","b":1}'.encode()
    assert digest({"a": 1, "b": 2}) == digest({"b": 2, "a": 1})


def test_non_finite_numbers_have_no_hash():
    with pytest.raises(EngineError):
        canonical_json({"x": float("nan")})


# --- المحرك التجريبي ---


def test_trial_engine_computes_with_decimal_and_ranks_contributions():
    engine = WeightedSum()
    inputs = WeightedSum.inputs_model.model_validate(SNAPSHOT)
    result = engine.compute(inputs, None)
    out = result.output.model_dump(mode="json")
    assert out["total"] == "4.40" and out["weight_sum"] == "6.5"
    assert out["weighted_mean"] == str(Decimal("4.40") / Decimal("6.5"))
    assert result.rationale_keys == ("leadership", "people", "strategy")
    assert [c["key"] for c in out["contributions"]] == list(result.rationale_keys)


def test_trial_engine_ignores_the_process_decimal_context():
    engine, inputs = WeightedSum(), WeightedSum.inputs_model.model_validate(SNAPSHOT)
    baseline = engine.compute(inputs, None).output
    with localcontext() as ctx:
        ctx.prec = 3
        assert getcontext().prec == 3
        assert engine.compute(inputs, None).output == baseline


@pytest.mark.parametrize(
    "items",
    [
        [],
        [{"key": "a", "value": "1", "weight": "-1"}],
        [{"key": "a", "value": "1", "weight": "0"}],
        [{"key": "a", "value": "1", "weight": "1"}, {"key": "a", "value": "2", "weight": "1"}],
        [{"key": "a", "value": "NaN", "weight": "1"}],
        [{"key": "مفتاح", "value": "1", "weight": "1"}],
        [{"key": "a", "value": "1", "weight": "1", "extra": True}],
    ],
)
def test_trial_engine_rejects_invalid_inputs(hub, items):
    with pytest.raises(InvalidEngineInput) as exc:
        hub.run(None, system(), "trial.weighted_sum", {"items": items}, triggered_by="user")
    assert "مدخلات trial.weighted_sum غير صالحة" in str(exc.value)


def test_catalog_describes_engine_and_its_schemas(hub):
    (entry,) = hub.catalog()
    assert entry["engine_id"] == "trial.weighted_sum" and entry["determinism"] == "exact"
    assert entry["inputs_schema"]["additionalProperties"] is False
    assert "contributions" in entry["outputs_schema"]["properties"]


# --- الهب: الحتمية والسجل ---


def test_same_input_gives_same_record_hashes_every_time(hub):
    records = [
        hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="pipeline")
        for _ in range(20)
    ]
    assert len({r.input_hash for r in records}) == 1
    assert len({r.output_hash for r in records}) == 1
    assert len({r.id for r in records}) == 20
    assert {r.inputs_ref for r in records} == {f"engines.decision_records.inputs:{r.id}"
                                              for r in records}  # fmt: skip
    first = records[0]
    assert first.input_hash == digest(SNAPSHOT) and first.output_hash == digest(first.output)
    assert first.computed_at == T0 and first.seed is None and first.determinism == "exact"


def test_key_order_of_input_does_not_change_the_hash(hub):
    reordered = {"items": [dict(reversed(list(i.items()))) for i in SNAPSHOT["items"]]}
    a = hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    b = hub.run(None, system(), "trial.weighted_sum", reordered, triggered_by="user")
    assert (a.input_hash, a.output_hash) == (b.input_hash, b.output_hash)


def test_record_matches_contract_and_explains_itself(hub):
    record = hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="event")
    validate("decision-record", record.to_contract())
    explained = record.explain()
    assert explained["rationale_keys"] == ["leadership", "people", "strategy"]
    assert explained["inputs"] == SNAPSHOT and "inputs" not in record.to_contract()
    with pytest.raises(ContractError):
        validate("decision-record", {**record.to_contract(), "output_hash": "x"})


def test_replay_reproduces_and_refuses_another_engine_version(hub, monkeypatch):
    record = hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    replay = hub.replay(None, system(), record.id)
    assert replay.reproduced and replay.output_hash == record.output_hash
    monkeypatch.setattr(WeightedSum, "version", "1.1.0")
    with pytest.raises(EngineVersionMismatch):
        hub.replay(None, system(), record.id)


def test_supersedes_only_a_record_of_the_same_engine(hub):
    first = hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    second = hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user",
                     supersedes=first.id)  # fmt: skip
    assert second.supersedes == first.id
    hub.register(Echo())
    with pytest.raises(EngineError):
        hub.run(None, system(), "trial.echo", {"n": 1}, triggered_by="user", supersedes=first.id)


# --- الصلاحية والرخصة ---


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK,
                                   LicenseState.INVALID, None])  # fmt: skip
def test_no_new_decision_outside_a_valid_licence(hub, state):
    with pytest.raises(PermissionDenied) as exc:
        hub.run(None, system(state), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    assert exc.value.decision.license_state == (state.value if state else "unknown")


def test_grace_licence_still_runs(hub):
    hub.run(None, system(LicenseState.GRACE), "trial.weighted_sum", SNAPSHOT, triggered_by="user")


def test_reading_survives_expiry_but_not_invalid(hub):
    record = hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    assert hub.get(None, system(LicenseState.EXPIRED), record.id) == record
    with pytest.raises(PermissionDenied):
        hub.get(None, system(LicenseState.INVALID), record.id)


def test_users_do_not_run_engines_directly(hub):
    admin = Subject(uuid.uuid4(), TENANT, frozenset(Grant(r) for r in Role), LicenseState.ACTIVE)
    with pytest.raises(PermissionDenied):
        hub.run(None, admin, "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    with pytest.raises(PermissionDenied):
        hub.get(None, admin, uuid.uuid4())


# --- الحدود (02 C17 §ميزانية الأداء) ---


def test_input_larger_than_the_limit_is_rejected_before_compute(monkeypatch):
    FakeStore(monkeypatch)
    tight = EngineHub(EngineSettings(EngineLimits(4096, 5), {"trial.weighted_sum":
                                                             {"max_input_bytes": 50}}))  # fmt: skip
    tight.register(WeightedSum())
    with pytest.raises(EngineBudgetExceeded):
        tight.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")


def test_compute_longer_than_the_limit_leaves_no_record(monkeypatch):
    store = FakeStore(monkeypatch)
    ticks = iter([0.0, 6.0])
    slow = EngineHub(SETTINGS, timer=lambda: next(ticks))
    slow.register(WeightedSum())
    with pytest.raises(EngineBudgetExceeded):
        slow.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    assert store.rows == {}


def test_settings_from_defaults_with_per_engine_override():
    base = {
        "engines.default.max_input_bytes": Setting("x", 100, "bytes", "تقدير", "s"),
        "engines.default.max_seconds": Setting("x", 2, "seconds", "تقدير", "s"),
    }
    own = {"engines.trial.weighted_sum.max_seconds": Setting("x", 1, "seconds", "تقدير", "s")}
    settings = EngineSettings.from_defaults({**base, **own})
    assert settings.limits_for("trial.weighted_sum") == EngineLimits(100, 1.0)
    assert settings.limits_for("other.engine") == EngineLimits(100, 2.0)
    bad = {"engines.trial.weighted_sum.max_rows": Setting("x", 1, "rows", "تقدير", "s")}
    with pytest.raises(ValueError, match="مفتاح حد محرك"):
        EngineSettings.from_defaults({**base, **bad})
    with pytest.raises(ValueError):
        EngineLimits(0, 1)
    assert EngineSettings.from_defaults().default.max_input_bytes > 0


# --- تعريف المحرك ---


class EchoIn(BaseModel):
    n: int


class EchoOut(BaseModel):
    n: int


class Echo(Engine[EchoIn, EchoOut]):
    engine_id = "trial.echo"
    version = "1.0.0"
    inputs_model = EchoIn
    outputs_model = EchoOut

    def compute(self, inputs: EchoIn, seed: int | None) -> EngineResult[EchoOut]:
        return EngineResult(EchoOut(n=inputs.n if seed is None else seed))


class Seeded(Echo):
    engine_id = "trial.seeded"
    determinism = "seeded"


class Liar(Echo):
    engine_id = "trial.liar"

    def compute(self, inputs, seed):
        return EngineResult(EchoIn(n=1))


class Broken(Echo):
    engine_id = "trial.broken"

    def compute(self, inputs, seed):
        return EngineResult(EchoOut.model_construct(n="not a number"))


def test_registration_rejects_bad_definitions_and_duplicates(hub):
    with pytest.raises(EngineError, match="مسجل مسبقاً"):
        hub.register(WeightedSum())
    for attrs in ({"engine_id": "X"}, {"version": "1.0"}, {"determinism": "random"}):
        with pytest.raises(EngineError):
            check_engine(type("Bad", (Echo,), attrs)())
    incomplete = type("Incomplete", (Echo,), {})
    del Echo.engine_id
    try:
        with pytest.raises(EngineError, match="لا يعلن engine_id"):
            check_engine(incomplete())
    finally:
        Echo.engine_id = "trial.echo"
    with pytest.raises(UnknownEngine):
        hub.run(None, system(), "trial.missing", {}, triggered_by="user")


def test_seeded_engine_keeps_given_or_generated_seed(hub):
    hub.register(Seeded())
    given = hub.run(None, system(), "trial.seeded", {"n": 0}, triggered_by="schedule", seed=7)
    assert given.seed == 7 and given.output == {"n": 7}
    drawn = hub.run(None, system(), "trial.seeded", {"n": 0}, triggered_by="schedule")
    assert drawn.seed is not None and hub.replay(None, system(), drawn.id).reproduced
    with pytest.raises(EngineError, match="البذرة"):
        hub.run(None, system(), "trial.seeded", {"n": 0}, triggered_by="user", seed=-1)
    with pytest.raises(EngineError, match="لا يقبل بذرة"):
        hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user", seed=1)


@pytest.mark.filterwarnings("ignore:Pydantic serializer warnings")
def test_engine_output_must_match_its_own_model(hub):
    hub.register(Liar())
    hub.register(Broken())
    for engine_id in ("trial.liar", "trial.broken"):
        with pytest.raises(InvalidEngineOutput):
            hub.run(None, system(), engine_id, {"n": 1}, triggered_by="user")


# --- التدقيق خلف مقترح audit-event ---


def test_decision_audit_follows_the_contract(hub, monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(hub_module, "append", lambda conn, **kw: calls.append(kw))
    monkeypatch.setattr(hub_module, "scoped", _null_scope)
    monkeypatch.setattr(hub_module, "decision_audit_wired", lambda: False)
    hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    assert calls == []
    monkeypatch.setattr(hub_module, "decision_audit_wired", lambda: True)
    record = hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    (call,) = calls
    assert call["action"] == "engine.decision_recorded" and call["resource_id"] == str(record.id)
    assert call["details"]["output_hash"] == record.output_hash
    assert "inputs" not in call["details"] and "output" not in call["details"]


def test_decision_audit_wired_reads_the_audit_contract():
    from app.shared.contracts import load_schema

    actions = load_schema("audit-event")["properties"]["action"]["enum"]
    assert hub_module.decision_audit_wired() is ("engine.decision_recorded" in actions)


class _null_scope:  # noqa: N801 - بديل مدير سياق
    def __init__(self, conn, tenant_id) -> None:
        pass

    def __enter__(self):
        return None

    def __exit__(self, *exc) -> None:
        return None


def test_record_timestamps_need_a_timezone(hub):
    record = hub.run(None, system(), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    naive = DecisionRecord(**{**record.__dict__, "computed_at": datetime(2026, 1, 1)})
    with pytest.raises(ValueError):
        naive.to_contract()

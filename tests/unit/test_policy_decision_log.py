"""T-018f: سجل قرارات السياسة (C21، Q-179؛ DS-11.R010): كل قرار يُسجَّل بمعرّفاته ورمزه وبصمة مدخله
لا بمحتواه، وحتمي، والامتلاء فشل مغلق، والعينة حتمية، وكل شيء خلف عقد ``policy-decision``."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from app.commercial.api import LicenseState
from app.policy import authorize as az
from app.policy import decision_log as dl
from app.policy.authorize import (
    FAILURE_REASONS,
    Decision,
    Grant,
    Resource,
    Role,
    Subject,
    authorize,
)
from app.policy.bundle import BUNDLE_REVISION
from app.policy.capability.entitlement import capability_decision, quota_decision
from app.policy.opa import PolicyFailure
from tests.capability_parity import CATALOG, entitlements

TENANT, USER, SUBMITTER = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
ADMIN = Subject(USER, TENANT, frozenset({Grant(Role.SYSTEM_ADMIN)}), LicenseState.ACTIVE)
REVIEWER = Subject(USER, TENANT, frozenset({Grant(Role.REVIEWER)}), LicenseState.EXPIRED)
CONTRACTS = Path(__file__).parents[2] / "docs" / "architecture" / "03-data-contracts"
SCHEMA = json.loads((CONTRACTS / "policy-decision.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
T0 = datetime(2027, 1, 1, tzinfo=UTC)


def _core() -> Any:
    wanted = "core/base/active/default"
    return next(e for label, e in entitlements(settings=False) if label == wanted)


class Down:
    def decide(self, document: Any, query: str = "authz") -> Any:
        raise PolicyFailure("policy_unavailable")


@pytest.fixture
def use():
    saved = az._engine
    yield az.configure_engine
    az.configure_engine(saved)


def test_every_decision_is_recorded_with_ids_codes_and_input_hash(decision_log):
    authorize(ADMIN, "user.read", Resource("user", TENANT, str(SUBMITTER)))
    authorize(REVIEWER, "evidence.approve", Resource("evidence", TENANT, "e1"),
              {"submitted_by": SUBMITTER})  # fmt: skip
    first, second = decision_log.drain(10)
    assert (first.subject_type, first.subject_id, first.action) == ("user", str(USER), "user.read")
    assert (first.resource_type, first.resource_id, first.allowed) == ("user", str(SUBMITTER), True)
    assert (first.reason_code, first.bundle_revision) == ("granted", BUNDLE_REVISION)
    assert (second.allowed, second.reason_code) == (False, "license_expired")
    document = az._input(ADMIN, "user.read", Resource("user", TENANT, str(SUBMITTER)), {})
    assert first.input_hash == dl.input_hash(document)
    for entry in (first, second):
        assert entry.tenant_id == TENANT
        VALIDATOR.validate(entry.document())


def test_no_content_reaches_the_log(decision_log):
    authorize(REVIEWER, "evidence.approve", Resource("evidence", TENANT, "e1", "zz-marker"),
              {"submitted_by": SUBMITTER})  # fmt: skip
    (entry,) = decision_log.drain(10)
    text = json.dumps(entry.document())
    # علامة معيار لا تظهر صدفة في طابع زمني أو تجزئة سداسية (كانت "4.7" فتطابق "14:39:14.708").
    for secret in (str(SUBMITTER), "reviewer", "expired", "zz-marker", "criterion"):
        assert secret not in text.replace("license_expired", "")
    assert set(entry.document()) == set(SCHEMA["properties"])


def test_the_input_hash_is_deterministic_and_order_independent():
    a = {"b": [1, {"y": 2, "x": "ع"}], "a": None}
    b = {"a": None, "b": [1, {"x": "ع", "y": 2}]}
    assert dl.input_hash(a) == dl.input_hash(b)
    assert dl.input_hash(a) != dl.input_hash({**a, "a": 1})


def test_the_same_decision_logs_the_same_entry(decision_log):
    for _ in range(2):
        authorize(ADMIN, "settings.read", Resource("settings", TENANT))
    first, second = decision_log.drain(10)
    assert first == dl.Entry(**{**second.__dict__, "decided_at": first.decided_at})


def test_a_failed_decision_is_recorded_with_its_code_and_no_revision(use, decision_log):
    use(Down())
    assert authorize(ADMIN, "user.read", Resource("user", TENANT)) == Decision(
        False, FAILURE_REASONS["policy_unavailable"]
    )
    (entry,) = decision_log.drain(10)
    assert (entry.allowed, entry.reason_code, entry.bundle_revision) == (
        False, "policy_unavailable", None)  # fmt: skip
    VALIDATOR.validate(entry.document())


def test_capability_and_quota_decisions_are_recorded(decision_log):
    ent = next(
        e for label, e in entitlements(settings=False) if label == "core/base/active/default"
    )
    capability_decision(ent, CATALOG, "connector.erp")
    quota_decision(ent, CATALOG, "active_agents", 1, 0)
    cap, quota = decision_log.drain(10)
    assert (cap.action, cap.resource_type, cap.resource_id, cap.reason_code) == (
        "capability.check", "capability", "connector.erp", "outside_tier")  # fmt: skip
    assert (quota.action, quota.resource_id, quota.allowed) == (
        "quota.check",
        "active_agents",
        True,
    )
    assert cap.subject_type == quota.subject_type == "system"
    for entry in (cap, quota):
        VALIDATOR.validate(entry.document())


def test_capability_and_quota_record_the_human_actor_when_given(decision_log):
    """Q-189: ``subject`` اختياري بلا كسر الواجهة؛ الفاعل البشري يُسجَّل، والنظامي يبقى نظاماً."""
    ent = _core()
    capability_decision(ent, CATALOG, "connector.erp", subject=ADMIN)
    quota_decision(ent, CATALOG, "active_agents", 1, 0, subject=ADMIN)
    quota_decision(ent, CATALOG, "active_agents", 1, 0,
                   subject=Subject.for_system(TENANT, LicenseState.ACTIVE))  # fmt: skip
    cap, quota, system = decision_log.drain(10)
    assert (cap.subject_type, cap.subject_id) == ("user", str(USER))
    assert (quota.subject_type, quota.subject_id) == ("user", str(USER))
    assert system.subject_type == "system"
    for entry in (cap, quota):
        VALIDATOR.validate(entry.document())


def test_capability_failure_fails_closed_with_its_code(use, decision_log):
    use(Down())
    ent = next(
        e for label, e in entitlements(settings=False) if label == "core/base/active/default"
    )
    assert capability_decision(ent, CATALOG, "connector.files").reason == "policy_unavailable"
    assert quota_decision(ent, CATALOG, "users", 1, 0).allowed is False


@pytest.mark.parametrize(
    "result",
    [{}, {"allowed": True, "reason": "denied"}, {"allowed": False, "reason": "allowed"},
     {"allowed": True, "reason": "allowed", "limit": "9"},
     {"allowed": True, "reason": "allowed", "upgrade_tier": 3},
     {"allowed": True, "reason": "allowed", "limit": True}],
)  # fmt: skip
def test_unexpected_capability_results_never_allow(use, result):
    class Odd:
        def decide(self, document: Any, query: str = "authz") -> Any:
            return result

    use(Odd())
    ent = next(
        e for label, e in entitlements(settings=False) if label == "core/base/active/default"
    )
    assert capability_decision(ent, CATALOG, "connector.files").reason == "policy_error"


def test_a_full_log_fails_closed_and_counts(caplog):
    log = dl.DecisionLog(capacity=1)
    dl.configure(log)
    assert authorize(ADMIN, "user.read", Resource("user", TENANT)).allowed
    with caplog.at_level(logging.ERROR, "mansati.policy"):
        refused = authorize(ADMIN, "user.read", Resource("user", TENANT))
        denied = authorize(REVIEWER, "user.read", Resource("user", TENANT))
    assert refused == denied == Decision(False, FAILURE_REASONS["policy_log_full"])
    assert (len(log), log.dropped) == (1, 2)
    assert "policy_log_full" in caplog.text


def test_allows_are_sampled_deterministically_and_denials_always_kept():
    log = dl.DecisionLog(capacity=100, allow_sample_rate=0.0)
    dl.configure(log)
    authorize(ADMIN, "user.read", Resource("user", TENANT))
    authorize(REVIEWER, "user.read", Resource("user", TENANT))
    assert [e.allowed for e in log.drain(10)] == [False]
    half = dl.DecisionLog(capacity=100, allow_sample_rate=0.5)
    entry = dl.Entry.build(tenant_id=TENANT, subject=("user", "u"), action="user.read",
                           resource=("user", None), allowed=True, reason_code="granted",
                           revision="1.1.0", document={"n": 1}, now=T0)  # fmt: skip
    assert half.sampled(entry) == half.sampled(entry) == (int(entry.input_hash[:8], 16) < 2**31)


def test_free_text_is_never_stored():
    entry = dl.Entry.build(tenant_id=TENANT, subject=("user", "x" * 300), action="Not An Action!",
                           resource=("Bad Type", "y" * 101), allowed=False, reason_code="no_grant",
                           revision=7, document={}, now=T0)  # fmt: skip
    assert entry.action == entry.resource_type == "invalid"
    assert entry.subject_id.startswith("sha256:") and entry.resource_id.startswith("sha256:")  # type: ignore[union-attr]
    assert entry.bundle_revision is None
    VALIDATOR.validate(entry.document())


def test_requeue_keeps_order_and_counts_overflow():
    log = dl.DecisionLog(capacity=3)
    entries = [
        dl.Entry.build(
            tenant_id=TENANT,
            subject=("user", "u"),
            action="user.read",
            resource=("user", str(i)),
            allowed=True,
            reason_code="granted",
            revision="1.1.0",
            document={"i": i},
            now=T0,
        )  # fmt: skip
        for i in range(4)
    ]
    for entry in entries[:3]:
        assert log.record(entry)
    taken = log.drain(2)
    assert log.record(entries[3])
    log.requeue(taken)
    assert log.dropped == 1
    assert [e.resource_id for e in log.drain(10)] == ["1", "2", "3"]


def test_invalid_settings_are_refused():
    with pytest.raises(ValueError):
        dl.DecisionLog(capacity=0)
    with pytest.raises(ValueError):
        dl.DecisionLog(capacity=1, allow_sample_rate=1.5)


def test_defaults_come_from_config():
    log = dl.DecisionLog.from_defaults()
    settings = dl.WriterSettings.from_defaults()
    assert log.capacity > 0 and 0 <= log.allow_sample_rate <= 1
    assert settings.batch_size > 0 and settings.retention_days >= 1


def test_nothing_is_recorded_before_the_contract_is_merged(monkeypatch):
    assert dl.wired() is (
        "policy-decision" in __import__("app.shared.contracts").shared.contracts.list_contracts()
    )
    monkeypatch.setattr(dl, "wired", lambda: False)
    dl.configure(None)
    assert isinstance(dl.current(), dl.NullLog)
    assert authorize(ADMIN, "user.read", Resource("user", TENANT)).allowed
    assert dl.flush_step(dl.WriterSettings.from_defaults())(None, T0) == 0  # type: ignore[arg-type]
    monkeypatch.setattr(dl, "wired", lambda: True)
    dl.configure(None)
    assert isinstance(dl.current(), dl.DecisionLog)


def test_flush_step_survives_a_failing_write_and_keeps_the_rows(decision_log, caplog):
    authorize(ADMIN, "user.read", Resource("user", TENANT))

    class Broken:
        def transaction(self) -> Any:
            raise OSError("down")

    step = dl.flush_step(dl.WriterSettings.from_defaults(), lambda: decision_log)
    with caplog.at_level(logging.ERROR, "mansati.policy.decision_log"):
        assert step(Broken(), T0) == 0  # type: ignore[arg-type]
    assert len(decision_log) == 1 and decision_log.dropped == 0


def test_purge_step_is_rate_limited_and_waits_for_the_contract():
    calls: list[int] = []

    class Conn:
        def execute(self, sql: str, params: Any) -> Any:
            calls.append(params[0])
            return self

        def fetchone(self) -> Any:
            return (3,)

    clock = [0.0]
    settings = dl.WriterSettings(1.0, 10, 365, 100.0)
    off = dl.purge_step(settings, enabled=lambda: False, monotonic=lambda: clock[0])
    assert off(Conn(), T0) == 0 and calls == []  # type: ignore[arg-type]
    step = dl.purge_step(settings, enabled=lambda: True, monotonic=lambda: clock[0])
    assert step(Conn(), T0) == 3  # type: ignore[arg-type]
    clock[0] = 50.0
    assert step(Conn(), T0) == 0  # type: ignore[arg-type]
    clock[0] = 100.0
    assert step(Conn(), T0) == 3  # type: ignore[arg-type]
    assert calls == [365, 365]


def test_writer_logs_a_failing_flush_and_stops(decision_log, caplog):
    authorize(ADMIN, "user.read", Resource("user", TENANT))

    def connect() -> Any:
        raise OSError("db down")

    writer = dl.Writer(decision_log, connect, dl.WriterSettings(0.01, 10, 365, 1.0))
    with caplog.at_level(logging.ERROR, "mansati.policy.decision_log"):
        writer.start()
        writer.stop()
    assert not writer.is_alive() and len(decision_log) == 1
    assert "سجل قرارات السياسة" in caplog.text

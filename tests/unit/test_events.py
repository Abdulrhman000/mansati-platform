"""T-013a دون قاعدة: سجل الأنواع والمشتركين، والغلاف، وحراسة النشر (C18، DS-10.R003)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from pydantic import BaseModel, ConfigDict

from app.audit.api import Actor
from app.audit.events import (
    Aggregate,
    EventContext,
    EventError,
    EventRegistry,
    InvalidEventPayload,
    UnknownEventType,
    publish,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int


def noop(ctx, event) -> None:
    return None


def test_define_validates_names_duplicates_and_versions():
    events = EventRegistry()
    defined = events.define("ctx.thing_changed", Payload)
    assert defined.schema_version == 1
    with pytest.raises(ValueError):
        events.define("ctx.thing_changed", Payload)
    for bad in ("nodot", "Ctx.x", "ctx.", "ctx..x"):
        with pytest.raises(ValueError):
            events.define(bad, Payload)
    with pytest.raises(ValueError):
        events.define("ctx.v0", Payload, schema_version=0)
    with pytest.raises(UnknownEventType):
        events.get("ctx.missing")


def test_subscribe_requires_known_types_and_unique_names():
    events = EventRegistry()
    events.define("ctx.a", Payload)
    events.define("ctx.b", Payload)
    subscriber = events.subscribe("cockpit.feed", ["ctx.b", "ctx.a", "ctx.a"], noop)
    assert subscriber.event_types == ("ctx.a", "ctx.b")
    assert events.subscribers() == [subscriber]
    assert events.subscriber("cockpit.feed") is subscriber
    with pytest.raises(ValueError):
        events.subscribe("cockpit.feed", ["ctx.a"], noop)
    with pytest.raises(ValueError):
        events.subscribe("cockpit.empty", [], noop)
    with pytest.raises(ValueError):
        events.subscribe("bad", ["ctx.a"], noop)
    with pytest.raises(ValueError):
        events.subscribe("ctx." + "a" * 100, ["ctx.a"], noop)
    with pytest.raises(UnknownEventType):
        events.subscribe("cockpit.other", ["ctx.missing"], noop)
    with pytest.raises(EventError):
        events.subscriber("cockpit.missing")


def test_payload_validation_accepts_models_and_rejects_unknown_fields():
    events = EventRegistry()
    event_type = events.define("ctx.a", Payload)
    assert event_type.validate(Payload(value=3)) == Payload(value=3)
    assert event_type.validate({"value": 4}).value == 4  # type: ignore[attr-defined]
    with pytest.raises(InvalidEventPayload, match="body"):
        event_type.validate({"value": 1, "body": "نص"})


@pytest.mark.parametrize(
    ("agg_type", "agg_id"),
    [("Thing", "1"), ("thing", ""), ("thing", "has space"), ("thing", "x" * 101), ("", "1")],
)
def test_aggregate_accepts_identifiers_only(agg_type, agg_id):
    with pytest.raises(EventError):
        Aggregate(agg_type, agg_id)


def test_aggregate_accepts_uuid_and_dotted_ids():
    assert Aggregate("evidence_item", str(uuid.uuid4())).type == "evidence_item"
    assert Aggregate("criterion", "1.2.3:a_b-c").id == "1.2.3:a_b-c"


def test_event_context_extends_the_job_lease():
    ctx = EventContext(None, uuid.uuid4(), "cockpit.feed", 1, NOW, _extend=lambda: NOW)  # type: ignore[arg-type]
    assert ctx.extend_lease() == NOW


class FakeConn:
    def __init__(self, status: int, scope: str | None = None) -> None:
        self.info = SimpleNamespace(transaction_status=status)
        self.scope = scope

    def execute(self, query, params=None):
        return SimpleNamespace(fetchone=lambda: (self.scope,))


def test_publish_refuses_without_a_transaction_or_for_another_tenant():
    events = EventRegistry()
    events.define("ctx.a", Payload)
    tenant = uuid.uuid4()
    kwargs = {"aggregate": Aggregate("thing", "1"), "actor": Actor("system", "t"), "now": NOW}
    with pytest.raises(EventError, match="معاملة"):
        publish(FakeConn(0), events, tenant, "ctx.a", {"value": 1}, **kwargs)  # type: ignore[arg-type]
    with pytest.raises(EventError, match="مستأجر"):
        publish(FakeConn(2, str(uuid.uuid4())), events, tenant, "ctx.a", {"value": 1}, **kwargs)  # type: ignore[arg-type]
    with pytest.raises(InvalidEventPayload):
        publish(FakeConn(2), events, tenant, "ctx.a", {"value": "x"}, **kwargs)  # type: ignore[arg-type]

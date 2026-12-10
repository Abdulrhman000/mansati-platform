"""T-027a دون قاعدة: الغلاف بعقد ``domain-event`` (C18، DS-10.R003، Q-121)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from app.audit.events import InvalidEnvelope, check_envelope, envelope_document
from app.shared.contracts import load_schema

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def document(**overrides):
    values = {
        "event_id": uuid.uuid4(), "tenant_id": uuid.uuid4(), "seq": 1,
        "event_type": "ctx.thing_changed", "schema_version": 1, "aggregate": ("thing", "a-1"),
        "actor": ("user", str(uuid.uuid4())), "occurred_at": NOW, "causation_id": None,
        "payload": {"value": 1},
    } | overrides  # fmt: skip
    return envelope_document(**values)


def test_the_built_document_matches_the_contract_fields_exactly():
    doc = document(causation_id=uuid.uuid4())
    check_envelope(doc)
    assert set(doc) == set(load_schema("domain-event")["properties"])


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"event_type": "ctx." + "x" * 100}, "/type"),
        ({"occurred_at": datetime(2026, 1, 1)}, "/occurred_at"),  # بلا منطقة عمداً
        ({"actor": ("robot", "r1")}, "/actor/type"),
        ({"actor": ("user", "u" * 201)}, "/actor/id"),
        ({"seq": 0}, "/seq"),
        ({"schema_version": 0}, "/schema_version"),
        ({"aggregate": ("Thing", "a-1")}, "/aggregate/type"),
    ],
)
def test_violations_name_the_field_paths_without_values(overrides, field):
    with pytest.raises(InvalidEnvelope) as exc:
        check_envelope(document(**overrides))
    assert exc.value.fields == [field]
    assert "x" * 50 not in str(exc.value) and "u" * 50 not in str(exc.value)


def test_missing_and_extra_fields_are_refused():
    doc = document()
    del doc["payload"]
    with pytest.raises(InvalidEnvelope):
        check_envelope(doc)
    with pytest.raises(InvalidEnvelope):
        check_envelope(document() | {"note": "x"})

"""T-005: canonical JSON وسلسلة التجزئة (حتمية، بلا قاعدة بيانات)."""

import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.audit.chain import (
    GENESIS_HASH,
    HASHED_FIELDS,
    CanonicalJsonError,
    canonical_json,
    event_hash,
    format_timestamp,
)
from app.audit.log import Actor, VerifyResult
from app.shared.contracts import validate

# متجه معروف (known-answer): أي تغيير في صيغة canonical JSON أو التجزئة يكسره عمداً.
VECTOR_EVENT = {
    "seq": 1,
    "id": "00000000-0000-4000-8000-000000000001",
    "tenant_id": "00000000-0000-4000-8000-0000000000aa",
    "occurred_at": "2026-12-09T10:00:00.000000Z",
    "actor": {"type": "user", "id": "u-1"},
    "action": "evidence.submitted",
    "resource": {"type": "evidence_item", "id": None},
    "outcome": "success",
    "details": {"ملاحظة": "نص"},
    "prev_hash": GENESIS_HASH,
}
VECTOR_CANONICAL = (
    '{"action":"evidence.submitted","actor":{"id":"u-1","type":"user"},'
    '"details":{"ملاحظة":"نص"},"id":"00000000-0000-4000-8000-000000000001",'
    '"occurred_at":"2026-12-09T10:00:00.000000Z","outcome":"success",'
    '"prev_hash":"' + "0" * 64 + '","resource":{"id":null,"type":"evidence_item"},'
    '"seq":1,"tenant_id":"00000000-0000-4000-8000-0000000000aa"}'
)
VECTOR_HASH = "e52ebadef28ad5391ba25361e5a7758b31817d110ce9f8262593b8659320c21f"


def test_known_answer_vector():
    assert canonical_json(VECTOR_EVENT).decode("utf-8") == VECTOR_CANONICAL
    assert event_hash(VECTOR_EVENT) == VECTOR_HASH
    validate("audit-event", {**VECTOR_EVENT, "hash": VECTOR_HASH})


def test_canonical_json_sorts_keys_by_code_point_without_whitespace():
    assert canonical_json({"b": 1, "a": [True, None], "B": {}, "ب": "", "é": 0}) == (
        '{"B":{},"a":[true,null],"b":1,"é":0,"ب":""}'.encode()
    )


def test_canonical_json_is_utf8_and_escapes_only_json_specials():
    encoded = canonical_json({"t": 'عربي "q" \\ \n\t\u0001'})
    assert encoded == '{"t":"عربي \\"q\\" \\\\ \\n\\t\\u0001"}'.encode()


@pytest.mark.parametrize("value", [1.5, float("nan"), {"a": [1.0]}, {1: "x"}, {"a": object()}])
def test_canonical_json_rejects_non_canonical_values(value):
    with pytest.raises(CanonicalJsonError):
        canonical_json(value)


def test_canonical_json_accepts_tuples_as_arrays():
    assert canonical_json({"a": (1, 2)}) == b'{"a":[1,2]}'


def test_timestamps_are_utc_microseconds_with_z():
    riyadh = timezone(timedelta(hours=3))
    assert format_timestamp(datetime(2026, 1, 2, 3, 4, 5, tzinfo=riyadh)) == (
        "2026-01-02T00:04:05.000000Z"
    )
    assert format_timestamp(datetime(2026, 1, 2, 3, 4, 5, 7, tzinfo=UTC)).endswith(".000007Z")
    with pytest.raises(ValueError):
        format_timestamp(datetime(2026, 1, 2))


def test_hash_covers_every_field_and_prev_hash():
    for field in HASHED_FIELDS - {"prev_hash", "seq"}:
        changed = {
            **VECTOR_EVENT,
            field: {"x": "y"} if isinstance(VECTOR_EVENT[field], dict) else "x",
        }
        assert event_hash(changed) != VECTOR_HASH, field
    assert event_hash({**VECTOR_EVENT, "seq": 2}) != VECTOR_HASH
    assert event_hash({**VECTOR_EVENT, "prev_hash": "f" * 64}) != VECTOR_HASH
    assert event_hash({**VECTOR_EVENT, "hash": "ignored"}) == VECTOR_HASH


def test_hash_rejects_missing_or_extra_fields():
    missing = {k: v for k, v in VECTOR_EVENT.items() if k != "details"}
    with pytest.raises(ValueError, match="details"):
        event_hash(missing)
    with pytest.raises(ValueError, match="extra"):
        event_hash({**VECTOR_EVENT, "extra": 1})
    with pytest.raises(ValueError, match="prev_hash"):
        event_hash({**VECTOR_EVENT, "prev_hash": None})


def test_actor_serialises_only_present_optional_fields():
    agent = uuid.uuid4()
    assert Actor(type="system", id="c10").as_dict() == {"type": "system", "id": "c10"}
    assert Actor(type="agent", id="drafting", ip="10.0.0.1", agent_id=agent).as_dict() == {
        "type": "agent",
        "id": "drafting",
        "ip": "10.0.0.1",
        "agent_id": str(agent),
    }


def test_verify_result_intact_flag():
    tenant = uuid.uuid4()
    assert VerifyResult(tenant, 3, None).intact
    assert not VerifyResult(tenant, 1, 2).intact

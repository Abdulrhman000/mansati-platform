"""T-009d و T-025c: سجل ``model_invocation`` يطابق عقده 1.1.0 بلا تحويل، وبلا نص الموجّه (C9
§التسجيل؛ Q-81، Q-82)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.model_gateway.invocations import (
    AUDIT_ACTION,
    Invocation,
    format_timestamp,
    prompt_fingerprint,
)
from app.model_gateway.routing import AdapterClass
from app.shared.contracts import ContractError, load_schema, validate
from tests.proposed_contracts import link_fields, without_link_fields  # noqa: F401

T0 = datetime(2026, 6, 1, tzinfo=UTC)


def invocation(**overrides) -> Invocation:
    base = {
        "id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "task_type": "draft_subcriterion",
        "adapter_name": "local",
        "adapter_class": AdapterClass.LOCAL,
        "model": "m1",
        "data_classification": "internal",
        "reasoning_effort": "medium",
        "max_tokens": 100,
        "status": "success",
        "started_at": T0,
        "prompt_sha256": "a" * 64,
        "prompt_chars": 10,
        "input_tokens": 5,
        "output_tokens": 7,
        "cost": Decimal("0.01"),
        "currency": "USD",
        "latency_ms": 12,
        "finished_at": T0 + timedelta(milliseconds=12),
    }
    return Invocation(**(base | overrides))


def test_fingerprint_is_sha256_of_canonical_json_and_counts_chars():
    messages = [{"role": "user", "content": "مرحبا"}, {"content": "ب", "role": "system"}]
    digest, chars = prompt_fingerprint(messages)
    canonical = '[{"content":"مرحبا","role":"user"},{"content":"ب","role":"system"}]'
    assert digest == hashlib.sha256(canonical.encode()).hexdigest()
    assert chars == 6
    assert prompt_fingerprint(list(reversed(messages)))[0] != digest


@pytest.mark.parametrize("adapter_class", list(AdapterClass))
@pytest.mark.parametrize("status", list(AUDIT_ACTION))
def test_every_class_and_status_validates_against_the_contract(adapter_class, status):
    validate(
        "model-invocation", invocation(adapter_class=adapter_class, status=status).to_contract()
    )


def test_blocked_record_without_call_fields_validates():
    record = invocation(
        status="blocked_by_cap",
        prompt_sha256=None,
        input_tokens=None,
        output_tokens=None,
        latency_ms=None,
        finished_at=None,
        error_code="tenant",
    )
    validate("model-invocation", record.to_contract())


def test_contract_rejects_confidential_success_on_hosted():
    record = invocation(
        adapter_class=AdapterClass.HOSTED_PUBLIC, data_classification="confidential"
    )
    with pytest.raises(ContractError):
        validate("model-invocation", record.to_contract())
    blocked = invocation(
        adapter_class=AdapterClass.HOSTED_PUBLIC,
        data_classification="secret",
        status="blocked_by_classification",
    )
    validate("model-invocation", blocked.to_contract())


def test_contract_document_has_no_prompt_text_and_only_contract_fields():
    doc = invocation().to_contract()
    allowed = set(load_schema("model-invocation")["properties"])
    assert set(doc) <= allowed
    assert not {"prompt", "messages", "text", "content"} & set(doc)


@pytest.mark.parametrize("adapter_class", list(AdapterClass))
def test_contract_carries_the_real_adapter_class_and_1_1_fields(adapter_class):
    department = uuid.uuid4()
    doc = invocation(
        adapter_class=adapter_class,
        adapter_name="pub",
        department_id=department,
        capability="drafting",
    ).to_contract()
    assert doc["adapter"] == adapter_class.value
    assert doc["adapter"] not in {"local_openai_compatible", "hosted"}
    assert (doc["adapter_name"], doc["reasoning_effort"], doc["max_tokens"]) == (
        "pub",
        "medium",
        100,
    )
    assert (doc["cost"], doc["currency"]) == (0.01, "USD")
    assert (doc["department_id"], doc["capability"]) == (str(department), "drafting")
    validate("model-invocation", doc)


def test_contract_schema_is_1_x_from_1_1_0():
    """1.1.0 (T-009) فما بعده بإضافات MINOR، ومنها 1.2.0 (``framework_extraction``، T-104-cont)."""
    version = tuple(int(x) for x in load_schema("model-invocation")["x-version"].split("."))
    assert (1, 1, 0) <= version < (2, 0, 0)
    audit = tuple(int(x) for x in load_schema("audit-event")["x-version"].split("."))
    assert (1, 6, 0) <= audit < (2, 0, 0)  # model.blocked_by_g2 منذ 1.6.0؛ الإضافات MINOR


def test_record_without_cost_or_department_validates():
    doc = invocation(cost=None, currency=None, department_id=None).to_contract()
    assert (doc["cost"], doc["department_id"]) == (None, None)
    validate("model-invocation", doc)


def test_blocked_by_g2_maps_to_its_audit_action():
    assert AUDIT_ACTION["blocked_by_g2"] == ("model.blocked_by_g2", "denied")
    record = invocation(
        status="blocked_by_g2",
        error_code="blocked_by_g2",
        input_tokens=None,
        output_tokens=None,
        cost=None,
        currency=None,
        latency_ms=None,
        finished_at=None,
    )
    validate("model-invocation", record.to_contract())


def test_contract_rejects_confidential_success_on_mock():
    record = invocation(adapter_class=AdapterClass.MOCK, data_classification="secret")
    with pytest.raises(ContractError):
        validate("model-invocation", record.to_contract())


def test_audit_actions_exist_in_audit_contract():
    actions = set(load_schema("audit-event")["properties"]["action"]["enum"])
    assert {action for action, _ in AUDIT_ACTION.values()} <= actions


def test_audit_details_carry_metadata_only():
    details = invocation().audit_details()
    assert details["adapter"] == "local" and details["status"] == "success"
    assert not {"prompt", "messages", "text", "content"} & set(details)


def test_timestamps_are_utc_and_naive_is_refused():
    assert format_timestamp(T0) == "2026-06-01T00:00:00.000000Z"
    with pytest.raises(ValueError):
        format_timestamp(datetime(2026, 1, 1))


LINKS = {"agent_id": uuid.uuid4(), "procedure_id": uuid.uuid4()}


def test_links_travel_with_the_record_when_the_contract_knows_them(link_fields):  # noqa: F811
    record = invocation(**LINKS).to_contract()
    validate("model-invocation", record)
    assert {k: record[k] for k in LINKS} == {k: str(v) for k, v in LINKS.items()}
    unlinked = invocation().to_contract()  # السابق: بلا صلة، لا صلة مخمّنة
    validate("model-invocation", unlinked)
    assert [unlinked[k] for k in LINKS] == [None, None]


def test_links_stay_out_of_the_document_before_the_contract(without_link_fields):  # noqa: F811
    record = invocation(**LINKS).to_contract()
    validate("model-invocation", record)
    assert not set(LINKS) & set(record)

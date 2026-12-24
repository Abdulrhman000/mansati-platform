"""T-207-cont: مقترح عقد ``roi-entry`` بأمثلته، وما يفرضه من قواعد الدفتر القائمة (C31، Q-331)."""

from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator

from app.shared.contracts import ContractError, load_schema, validate
from tests.proposed_contracts import roi_entry_contract, roi_entry_examples  # noqa: F401

REASONS = {
    "amount-without-currency": ("type", "currency"),
    "figure-without-evidence": ("minItems", "evidence_item_ids"),
    "estimate-shown-as-measured": ("const", "basis"),
    "avoidance-without-range": ("type", "low"),
    "pending-that-counts": ("const", "status"),
    "lapsed-that-counts": ("maxItems", "lapsed"),
    "zero-in-place-of-unknown": ("pattern", "amount"),
    "cascade-without-source": ("type", "source_entry_id"),
    "proof-without-net": ("dependentRequired", "net"),
    "summed-kinds": ("additionalProperties", "total"),
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def proposed(roi_entry_contract):  # noqa: F811
    return roi_entry_contract


def test_the_proposal_follows_the_contract_conventions():
    schema = load_schema("roi-entry")
    Draft202012Validator.check_schema(schema)
    assert schema["$id"] == "urn:mansati:contracts:roi-entry:v1"
    assert schema["x-version"].startswith("1.") and schema["additionalProperties"] is False
    assert all("x-sensitivity" in spec for spec in schema["properties"].values())


@pytest.mark.parametrize("path", roi_entry_examples("valid"), ids=lambda p: p.stem)
def test_valid_examples_pass(path):
    validate("roi-entry", read(path))


def test_every_invalid_example_has_its_reason():
    assert {p.stem for p in roi_entry_examples("invalid")} == set(REASONS)


@pytest.mark.parametrize("path", roi_entry_examples("invalid"), ids=lambda p: p.stem)
def test_invalid_examples_fail_for_their_reason(path):
    keyword, mention = REASONS[path.stem]
    with pytest.raises(ContractError) as found:
        validate("roi-entry", read(path))
    assert any(v.keyword == keyword and (mention in v.path or mention in v.message)
               for v in found.value.violations), found.value.violations  # fmt: skip

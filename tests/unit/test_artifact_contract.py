"""T-426: عقد ``artifact`` المقترح بأمثلته."""

import json

import pytest

from app.shared.contracts import ContractError, validate
from tests.proposed_contracts import (  # noqa: F401
    ROOT,
    artifact_contracts,
    control_contracts,
    run_contracts,
    work_contracts,
)

FIXTURES = ROOT / "tests" / "fixtures" / "proposed_contracts" / "artifact"
INVALID = {
    "unknown-block-type": ("enum", "type"),
    "finding-without-source-or-mark": ("minItems", "sources"),
    "finding-without-basis": ("required", "basis"),
    "assumption-with-sources": ("maxItems", "sources"),
    "approved-trial": ("enum", "status"),
    "number-without-source": ("required", "source"),
}


def load(kind, name):
    return json.loads((FIXTURES / kind / f"{name}.json").read_text(encoding="utf-8"))


def test_the_valid_example_passes(artifact_contracts):  # noqa: F811
    validate("artifact", load("valid", "second-version"))


@pytest.mark.parametrize("name", INVALID)
def test_an_invalid_example_fails_for_its_reason(artifact_contracts, name):  # noqa: F811
    keyword, mention = INVALID[name]
    with pytest.raises(ContractError) as found:
        validate("artifact", load("invalid", name))
    assert any(v.keyword == keyword and (mention in v.path or mention in v.message)
               for v in found.value.violations), found.value.violations  # fmt: skip


def test_every_invalid_example_has_a_reason():
    assert {p.stem for p in (FIXTURES / "invalid").glob("*.json")} == set(INVALID)

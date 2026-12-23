"""T-206: نصوص بطاقة التبرير (C26؛ DS-05.R004): لكل مسار وسبب، بلا رقم ولا وعد، وتجتاز البوابة."""

from __future__ import annotations

import re
import uuid
from decimal import Decimal

import pytest

from app.advisor.texts import TEXTS, title
from app.drafting.api import find_numbers, run_gates
from app.engines.api import PATHS
from app.register.api import load_matrix
from app.register.cards import MISSING, _plain
from app.register.texts import load_texts
from tests.unit.test_text_gate_tenant_market import Ledger, Markets
from tests.zb_triage_samples import rules

TEXT = load_texts()
INTERNAL = {"top_leadership", "department_head", "executive_staff"}


def said():
    for path in TEXT["paths"].values():
        yield path["label_ar"]
        yield from path["serves"].values()
    for serves in TEXT["proposals"].values():
        yield from serves.values()
    yield from (*TEXT["reasons"].values(), *TEXT["numbers"].values(), *MISSING.values())


def test_every_path_and_proposal_speaks_to_the_three_internal_registers():
    assert set(TEXT["paths"]) == set(PATHS)
    assert set(TEXT["proposals"]) == {"gap", "early_warning", "skill"}
    every = [p["serves"] for p in TEXT["paths"].values()] + list(TEXT["proposals"].values())
    assert all(set(serves) == INTERNAL and len(set(serves.values())) == 3 for serves in every)
    kind = load_matrix().document_types["justification_card"]
    assert kind.internal and kind.audience is None


def test_every_pattern_of_the_rules_has_its_reason():
    codes = set(re.findall(r"WP-\d{2}", str(rules())))
    assert codes and codes <= set(TEXT["reasons"])


@pytest.mark.parametrize("market", ["ae", "sa"])
def test_no_text_carries_a_number_or_an_unproved_promise(market):
    titles = [title("gap_new", code) for code in TEXTS]
    for text in (*said(), *titles):
        assert find_numbers(text) == [], text
        outcome = run_gates(uuid.uuid4(), text, Ledger(), Markets(market))
        assert outcome.next_state == "awaiting_review", (text, outcome.gate_findings())


@pytest.mark.parametrize(
    ("value", "shown"),
    [(90, "90"), (2.5, "2.5"), ("1000", "1000"), (Decimal("10.50"), "10.5"), (0, "0")],
)
def test_a_value_is_shown_as_recorded(value, shown):
    assert _plain(value) == shown

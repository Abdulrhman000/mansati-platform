"""بطاقة مقترح غيّرت نسخة إطار أحدث بنده تقول ذلك (T-209-cont، Q-347)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.register.cards import MISSING, CardService

VALID = Path(__file__).parents[1] / "fixtures" / "contracts" / "proposal" / "valid"


@pytest.mark.parametrize("state", ["removed", "changed", None])
def test_the_card_names_what_a_newer_version_did_to_its_node(state):
    doc = json.loads((VALID / "closed-node-removed.json").read_text(encoding="utf-8"))
    doc["framework_change"] = state and {**doc["framework_change"], "state": state}
    service = CardService.__new__(CardService)
    service._advisor = SimpleNamespace(proposal=lambda *_: doc)
    said = {m["code"]: m["message_ar"] for m in service._proposal(None, None, None).missing}
    expected = {f"node_{state}"} if state else set()
    assert {c for c in said if c.startswith("node_")} == expected
    assert all(said[c] == MISSING[c] for c in expected)

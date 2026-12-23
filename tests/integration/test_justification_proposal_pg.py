# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-206 على PostgreSQL حقيقي: بطاقة تبرير مقترح الاستشاري بأدلته المعتمدة وسجل قراره، لمن يقرأ
المقترح نفسه (C26؛ DS-05.R004، G-08)."""

from __future__ import annotations

import itertools
import uuid

import pytest

from app.evidence.api import LedgerLookup
from app.identity.api import TenantMarkets
from app.policy.api import Role
from app.register.cards import CardService
from app.shared.contracts import validate
from tests.evidence_helpers import KEY, OTHER_KEY, person
from tests.integration.test_advisor_pg import (  # noqa: F401
    FALLING,
    READERS,
    ROLES,
    _as,
    adv,
    box,
    deliver,
    detect,
    http,
    series,
    spine,
    world,
)
from tests.proposed_contracts import premium_contracts, proposed_advisor  # noqa: F401


@pytest.fixture
def warned(database, adv, http, proposed_advisor):
    """مؤشر هابط فوق مستهدفه في S1.D1، وإنذاره المبكر في الصندوق."""
    http.app.state.cards = CardService(
        LedgerLookup(database.app_conn), TenantMarkets(database.app), adv.service
    )
    made = series(database, adv, FALLING, code="1.1.1", target="80", unit="S1.D1")
    detect(database, adv.world)
    deliver(database, adv)
    [found] = box(database, adv, kind="early_warning")
    return found, made


def get(http, who, proposal, **params):
    _as(http, who)
    return http.get(f"/justification-cards/advisor-proposal/{proposal}", params=params)


def test_a_warning_card_cites_the_approved_series(adv, http, warned):
    found, made = warned
    response = get(http, adv.owner, found["id"])
    assert response.status_code == 200, response.json()
    card = response.json()
    assert card["register"] == found["suggested_register"]
    assert card["situation"] == found["situation"] == "early_warning"
    assert card["numbers"] and {n["value"] for n in card["numbers"]} <= {
        f["value"] for f in found["facts"]}  # fmt: skip
    for number in card["numbers"]:
        assert made["evidence_id"] in number["evidence_item_ids"] and number["checked"] is True
        assert f"[[EV:{made['evidence_id']}]]" in card["why_ar"]
    assert card["sources"]["decision_record_id"] == found["decision_record_id"]
    assert set(found["evidence_item_ids"]) <= set(card["sources"]["evidence_item_ids"])
    assert found["title_ar"] in card["why_ar"] and card["proposal_ar"] == found["action_ar"]
    chosen = get(http, adv.owner, found["id"], audience_level="top_leadership").json()
    assert chosen["register"] == "top_leadership"
    assert chosen["serves_you_ar"] != card["serves_you_ar"]
    assert get(http, adv.owner, found["id"], audience_level="customer").status_code == 422


def test_a_number_whose_evidence_is_disputed_leaves_the_card(database, adv, http, warned):
    found, made = warned
    with database.owner_conn() as conn:
        conn.execute("ALTER TABLE evidence.items DISABLE TRIGGER USER")
        conn.execute(
            "UPDATE evidence.items SET status = 'rejected', rejection_reason_ar = 'سبب'"
            " WHERE id = %s",
            (made["evidence_id"],),
        )
        conn.execute("ALTER TABLE evidence.items ENABLE TRIGGER USER")
    card = get(http, adv.owner, found["id"]).json()
    assert card["numbers"] == [] and "[[EV:" not in card["why_ar"]
    assert "not_provable" in {m["code"] for m in card["missing"]}


def test_every_raised_proposal_has_a_card(database, adv, http, warned, premium_contracts):
    for found in box(database, adv):
        response = get(http, adv.owner, found["id"])
        assert response.status_code == 200, (found["title_ar"], response.json())
        card = response.json()
        assert card["numbers"] or {m["code"] for m in card["missing"]}
        validate("justification-card", card)


@pytest.mark.parametrize(
    ("role", "scope"),
    list(itertools.product(ROLES, ["tenant", "criterion", "other_criterion", "department"])),
)
def test_permission_matrix(adv, http, warned, role, scope):
    scopes = {"tenant": "tenant", "criterion": KEY, "other_criterion": OTHER_KEY,
              "department": f"unit:{adv.units['S1.D1']}"}  # fmt: skip
    who = person(adv.org, role, scopes[scope], user=adv.user)
    allowed = role in READERS and scope != "other_criterion"
    assert get(http, who, warned[0]["id"]).status_code == (200 if allowed else 403)


def test_another_tenant_sees_nothing(adv, http, warned):
    stranger = person(adv.other, Role.CRITERION_OWNER)
    assert get(http, stranger, warned[0]["id"]).status_code == 404
    assert get(http, adv.owner, uuid.uuid4()).status_code == 404

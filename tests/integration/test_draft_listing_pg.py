# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-117 على PostgreSQL حقيقي (C6؛ Q-318؛ DS-05.R008): قائمة المسودات في نطاق القارئ وحده، وما حول
المسودة في الرد: مكانها، ومن كتبها، ولماذا لا يقرر القارئ."""

from __future__ import annotations

import itertools
import json
import uuid

import pytest

from app.cockpit.api import CockpitService, Ports
from app.policy.api import Role
from tests.evidence_helpers import KEY, OTHER_KEY, person
from tests.integration.test_drafting_pg import (  # noqa: F401
    SCOPES,
    _as,
    body,
    decide,
    draft_id,
    drafted,
    http,
    owner,
    reviewer,
    world,
)
from tests.integration.test_evidence_pg import approved, run
from tests.proposed_contracts import proposed_drafting  # noqa: F401


@pytest.fixture
def three(database, world, proposed_drafting):
    """مسودتان في معيار وواحدة في آخر، والأولى معتمدة."""
    approved(database, world)
    approved(database, world, code="1.2.1", name="b.png")
    service, first, _ = drafted(database, world)
    decide(database, service, reviewer(world), first)
    _, second, _ = drafted(database, world)
    _, third, _ = drafted(database, world, code="1.2.1")
    return [draft_id(v) for v in (first, second, third)]


def listed(http, **params):
    response = http.get("/drafts", params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(("role", "scope"), list(itertools.product([None, *Role], SCOPES)))
def test_a_reader_sees_and_counts_only_the_scope(world, http, three, role, scope):
    _as(http, person(world["org"], role, SCOPES[scope]))
    keys = {"tenant": [KEY, KEY, OTHER_KEY], "criterion": [KEY, KEY],
            "other_criterion": [OTHER_KEY], "department": []}[scope]  # fmt: skip
    if role not in (Role.CRITERION_OWNER, Role.REVIEWER):
        keys = []
    page = listed(http)
    assert sorted(i["criterion_key"] for i in page["items"]) == keys
    assert page["total"] == len(keys)
    assert listed(http, status="approved")["total"] == (KEY in keys)
    assert listed(http, framework_id=str(world["framework_id"]))["total"] == len(keys)


def test_filter_and_pages(world, http, three):
    _as(http, owner(world))
    waiting = listed(http, status="awaiting_review")
    assert {i["id"] for i in waiting["items"]} == {str(i) for i in three[1:]}
    assert listed(http, status="generating")["items"] == []
    pages = [listed(http, limit=2, offset=n) for n in (0, 2, 4)]
    assert [len(p["items"]) for p in pages] == [2, 1, 0]
    assert {p["total"] for p in pages} == {3}
    ids = [i["id"] for p in pages for i in p["items"]]
    assert sorted(ids) == sorted(str(i) for i in three)
    mine = listed(http, framework_id=str(world["framework_id"]), status="approved")
    assert [i["id"] for i in mine["items"]] == [str(three[0])]
    unknown = listed(http, framework_id=str(uuid.uuid4()))
    assert (unknown["total"], unknown["items"]) == (0, [])
    for bad in ({"status": "lost"}, {"limit": 0}, {"limit": 101}, {"offset": -1},
                {"framework_id": "x"}):  # fmt: skip
        assert http.get("/drafts", params=bad).status_code == 422, bad


def test_an_entry_names_its_place_and_no_text(world, http, three):
    _as(http, owner(world, KEY))
    entry = next(i for i in listed(http)["items"] if i["id"] == str(three[0]))
    node = world["nodes"]["1.1.1"]
    assert (entry["framework_code"], entry["node_code"], entry["node_title_ar"]) == (
        node.framework_code, "1.1.1", node.title_ar)  # fmt: skip
    assert entry["framework_name_ar"] and entry["reviewed_at"]
    assert (entry["status"], entry["invalidated"], entry["authored_by_me"]) == (
        "approved", False, False)  # fmt: skip
    assert "text_ar" not in json.dumps(entry)


def test_another_tenant_lists_nothing(world, http, three):
    _as(http, person(world["other"], Role.CRITERION_OWNER))
    assert listed(http) == {"total": 0, "limit": 20, "offset": 0, "items": []}


def _named(database, org, name):
    user = uuid.uuid4()
    with database.owner_conn() as conn:
        conn.execute("INSERT INTO identity.users (id, tenant_id, email, display_name) VALUES"
                     " (%s, %s, %s, %s)", (user, org.id, f"{user.hex}@x.test", name))  # fmt: skip
    return user


def test_the_reply_says_who_wrote_and_why_the_editor_cannot_decide(
    database, world, proposed_drafting
):
    approved(database, world)
    org = world["org"]
    writer = person(org, Role.CRITERION_OWNER, user=_named(database, org, "سالم"))
    editor = person(org, Role.CRITERION_OWNER, user=_named(database, org, "مريم"))
    service, view, _ = drafted(database, world, who=writer)
    did = draft_id(view)
    edited = run(database, service.edit, editor, did,
                 {"text_ar": view["draft"]["text_ar"], "revision": 1})  # fmt: skip
    assert edited["authors"] == [
        {"user_id": str(writer.user_id), "name": "سالم", "requested": True, "edited": False},
        {"user_id": str(editor.user_id), "name": "مريم", "requested": False, "edited": True},
    ]
    assert edited["place"]["criterion_key"] == KEY
    assert edited["place"]["framework_id"] == str(world["framework_id"])
    for who, decision in (
        (writer, {"can_decide": False, "reason": "author"}),
        (editor, {"can_decide": False, "reason": "author"}),
        (owner(world), {"can_decide": True, "reason": None}),
        (reviewer(world, KEY), {"can_decide": True, "reason": None}),
    ):
        assert run(database, service.get, who, did)["decision"] == decision


def test_a_reader_whose_grant_only_reads_is_told_so(
    database, world, proposed_drafting, monkeypatch
):
    approved(database, world)
    service, view, _ = drafted(database, world)
    monkeypatch.setattr("app.drafting.listing.DECIDERS", ("draft.request",))
    seen = run(database, service.get, reviewer(world), draft_id(view))
    assert seen["decision"] == {"can_decide": False, "reason": "no_grant"}
    assert seen["authors"][0]["name"] is None  # معرّف بلا مستخدم في الجدول


# --- صندوق الاعتماد (T-211) ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product([None, *Role], SCOPES)))
def test_the_inbox_offers_the_waiting_drafts_of_the_scope(
    database, world, http, three, role, scope
):
    cockpit = CockpitService(Ports(drafting=http.app.state.drafting))
    groups = run(database, cockpit.inbox, person(world["org"], role, SCOPES[scope]))["groups"]
    found = next(g for g in groups if g["kind"] == "draft")
    expected = {"tenant": three[1:], "criterion": three[1:2], "other_criterion": three[2:],
                "department": []}[scope]  # fmt: skip
    if role not in (Role.CRITERION_OWNER, Role.REVIEWER):
        expected = []
    assert {i["id"] for i in found["items"]} == {str(i) for i in expected}

# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-119 على PostgreSQL حقيقي: وكيل يطلب مرجعاً خارج قائمته يُرفض، والقائمة من خطته المختومة، ومتخصصو
الاستشاري بمراجع مهاراتهم وحدها، والمهارة لا تستشهد خارج المشترك بينها وبين وكيلها (C22، C23؛
DS-03.R007، DS-09.R001؛ Q-302)."""

from __future__ import annotations

import re
import uuid
from types import SimpleNamespace

import pytest

from app.policy.api import Grant, Role
from app.shared.contracts import validate
from app.studio.api import BuildNotFound
from app.studio.record import framework_of
from tests.evidence_helpers import person
from tests.integration.test_advisor_pg import FALLING, adv, deployed, play, series, spine  # noqa: F401
from tests.integration.test_auth_pg import _member, _org
from tests.integration.test_evidence_pg import run
from tests.integration.test_gap_engine_pg import detect, world  # noqa: F401
from tests.integration.test_studio_pg import (  # noqa: F401
    accepted,
    cast,
    drafted,
    http,
    make,
    rejected,
    subject,
    submitted,
)
from tests.proposed_contracts import (  # noqa: F401
    reference_contracts,
    without_reference_contracts,
)

FABRIC = {"reference_id": "kpi-fabric", "purposes": ["benchmarking"]}


def shipped(database, c, **member):
    """وكيل نشره المصنع بكل موافقاته؛ ``member`` تعديل بشري قبل الختم."""
    build = drafted(database, c)
    if member:
        run(database, c.studio.update, c.designer, build,
            members=[{"key": "specialist", **member}])  # fmt: skip
    accepted(database, c, build)
    view = run(database, c.studio.deploy, c.admin, build)
    return view, uuid.UUID(view["members"][0]["agent_id"])


def ask(http, who, agent, reference_id, purpose, **params):
    query = "&".join(f"{k}={v}" for k, v in {"purpose": purpose, **params}.items())
    return http(who, "GET", f"/agents/{agent}/references/{reference_id}?{query}")


def test_an_agent_gets_its_own_references_and_nothing_else(
    database, cast, http, reference_contracts
):
    c = cast
    view, agent = shipped(database, c)
    validate("agent-team-plan", view)
    listed = http(c.designer, "GET", f"/agents/{agent}/references").json()["references"]
    assert {r["reference_id"] for r in listed} == {
        r["reference_id"] for r in view["members"][0]["references"]}  # fmt: skip
    got = ask(http, c.designer, agent, "kpi-fabric", "benchmarking", page=22).json()
    assert (got["edition"], got["page"], got["warnings"]) == ("2001", 22, [])
    assert got["source_url"].startswith("https://www.nao.org.uk/")
    old = ask(http, c.designer, agent, "kpi-racer", "kpi_quality", edition="2017").json()
    assert old["warnings"][0]["code"] == "edition_superseded"
    for reference_id, purpose, code in (
        ("gem-2.1", "award_assessment", "reference_not_allowed"),
        ("gem-2.1", "internal_award_design", "reference_not_allowed"),
        ("kpi-fabric", "award_assessment", "purpose_not_allowed"),
        ("kpi-fabric", "x", "purpose_unknown"),
        ("nope", "context", "reference_unknown"),
    ):
        refused = ask(http, c.designer, agent, reference_id, purpose)
        detail = refused.json()["detail"]
        assert (refused.status_code, detail["code"]) == (403, code)
        assert re.search("[\u0600-\u06ff]", detail["message"])


def test_a_human_narrows_the_sealed_list_and_cannot_widen_it(
    database, cast, http, reference_contracts
):
    c = cast
    build = drafted(database, c)
    gem = {"reference_id": "gem-2.1", "purposes": ["award_assessment"]}
    path, member = f"/builds/{build}", {"key": "specialist", "references": [gem]}
    wide = http(c.designer, "PATCH", path, {"members": [member]})
    assert wide.status_code == 422
    assert wide.json()["detail"]["code"] == "reference_not_offered"
    _, agent = shipped(database, c, references=[FABRIC])
    listed = http(c.designer, "GET", f"/agents/{agent}/references").json()["references"]
    assert [(r["reference_id"], r["purpose"]) for r in listed] == [("kpi-fabric", "benchmarking")]
    assert ask(http, c.designer, agent, "kpi-racer", "benchmarking").status_code == 403


def test_the_list_holds_before_the_contract_and_is_not_shown(
    database, cast, http, without_reference_contracts
):
    view, agent = shipped(database, cast, references=[FABRIC])
    validate("agent-team-plan", view)
    assert "references" not in view["members"][0]
    assert ask(http, cast.designer, agent, "kpi-fabric", "benchmarking").status_code == 200
    assert ask(http, cast.designer, agent, "kpi-racer", "benchmarking").status_code == 403


def test_permission_matrix_and_isolation(database, cast, http, tmp_path, reference_contracts):
    c = cast
    _, agent = shipped(database, c)
    readers = {Role.SYSTEM_ADMIN, Role.CRITERION_OWNER, Role.REVIEWER}
    scopes = ["tenant", "FW:1.1", f"unit:{uuid.uuid4()}"]
    for role in [None, *Role]:
        for scope in scopes:
            who = person(c.org, role, scope)
            want = 200 if role in readers and scope == "tenant" else 403
            assert http(who, "GET", f"/agents/{agent}/references").status_code == want
            assert ask(http, who, agent, "kpi-fabric", "benchmarking").status_code == want
    other = _org(database, "refs-x")
    stranger, elsewhere = person(other, Role.CRITERION_OWNER), make(database, other, tmp_path)
    with pytest.raises(BuildNotFound):
        run(database, elsewhere.agent_references, stranger, agent)
    with pytest.raises(BuildNotFound):
        run(database, elsewhere.agent_reference, stranger, agent, "kpi-fabric", "benchmarking")
    assert http(c.designer, "GET", f"/agents/{uuid.uuid4()}/references").status_code == 404


@pytest.fixture
def team(database, adv, tmp_path):
    """مصمم ومشرف على إطار له تشغيل فجوات، بمصنع حقيقي."""
    org = adv.org
    designer, _ = _member(database, org, Grant(Role.CRITERION_OWNER))
    supervisor, _ = _member(database, org, Grant(Role.REVIEWER))
    detect(database, adv.world)
    return SimpleNamespace(
        org=org, designer=subject(org, designer, Role.CRITERION_OWNER),
        supervisor=subject(org, supervisor, Role.REVIEWER), admin=org.admin(),
        studio=make(database, org, tmp_path, "sovereign", gaps=adv.gaps),
        framework_id=adv.framework_id,
    )  # fmt: skip


def test_the_advisory_specialists_join_as_templates_and_cite_within_their_lists(
    database, adv, team, reference_contracts
):
    c = team
    want = ["benchmarking", "value_chain"]
    build_team = lambda keys: run(  # noqa: E731
        database, c.studio.create_advisor, c.designer, c.framework_id, c.supervisor.user_id,
        specialists=keys)  # fmt: skip
    for keys, code in ((["ghost"], "unknown_specialist"), (["benchmarking"] * 2,
                       "unknown_specialist")):  # fmt: skip
        assert rejected(lambda keys=keys: build_team(keys)).code == code
    view = build_team(want)
    validate("agent-team-plan", view)
    assert len(view["members"]) <= c.studio.settings.max_members
    joined = {m["key"]: m for m in view["members"]
              if m["invocation_reason"]["code"] == "advisory_specialist"}  # fmt: skip
    assert list(joined) == want
    assert [r["reference_id"] for r in joined["benchmarking"]["references"]] == [
        "kpi-fabric", "kpi-racer"]  # fmt: skip
    build = uuid.UUID(view["id"])
    run(database, c.studio.update, c.designer, build,
        members=[{"key": "value_chain", "references": []}])  # fmt: skip
    submitted(database, c, build)
    run(database, c.studio.supervise, c.supervisor, build, "approved")
    run(database, c.studio.approve, c.admin, build, "approved", "بيانات أول تشغيل ناقصة")
    done = run(database, c.studio.deploy, c.admin, build)
    agents = {m["key"]: uuid.UUID(m["agent_id"]) for m in done["members"]}
    chain = run(database, c.studio.agent_references, c.designer, agents["value_chain"])
    assert chain["references"] == []


def test_a_deployed_team_reads_gem_influence_for_understanding_only(
    database, team, reference_contracts
):
    """القبول (T-119-cont): إطار غير GEM 2.1: الشرح يُعطى، والتقييم والوزن والاقتراح تُرفض."""
    c = team
    view = run(database, c.studio.create_advisor, c.designer, c.framework_id,
               c.supervisor.user_id)  # fmt: skip
    validate("agent-team-plan", view)
    build = uuid.UUID(view["id"])
    submitted(database, c, build)
    run(database, c.studio.supervise, c.supervisor, build, "approved")
    run(database, c.studio.approve, c.admin, build, "approved", "بيانات أول تشغيل ناقصة")
    done = run(database, c.studio.deploy, c.admin, build)
    agent = uuid.UUID(done["members"][0]["agent_id"])
    with database.app_scope(c.org.id) as conn:  # إطار الخطة لعناوين معاييره (T-120-cont)
        assert framework_of(conn, agent) == c.framework_id
        assert framework_of(conn, uuid.uuid4()) is None
    ask_ = lambda purpose: run(  # noqa: E731
        database, c.studio.agent_reference, c.designer, agent, "gem-2.1", purpose, page=13
    )
    told = ask_("influence_explanation")
    assert "ولا يُنسب إلى إطار آخر" in told["note_ar"]
    assert not {"weight", "weights", "percentage", "suggestion"} & set(told)
    for purpose in ("award_assessment", "internal_award_design"):
        assert rejected(lambda purpose=purpose: ask_(purpose)).code == "purpose_not_allowed"


def test_a_skill_cites_only_what_it_shares_with_its_agent(database, adv, reference_contracts):
    series(database, adv, FALLING, target="80", unit="S1.D1")
    free = play(database, adv, "benchmarking")
    [cited] = free["citations"]
    assert (cited["status"], cited["reference_id"], cited["page"]) == ("cited", "kpi-fabric", 22)
    assert cited["edition"] == "2001" and cited["source_url"]
    unlisted = deployed(database, adv, code="ADV-009", lens="macro",
                        skills=["excellence.benchmarking"])  # fmt: skip
    held = play(database, adv, "benchmarking", agent_id=unlisted)
    [refused] = held["citations"]
    assert (refused["status"], refused["code"]) == ("refused", "reference_not_allowed")
    assert "source_url" not in refused
    assert [s["status"] for s in held["steps"]] == [s["status"] for s in free["steps"]]


def test_specialists_wait_for_the_contract(database, team, without_reference_contracts):
    c = team
    err = rejected(None, database, c.studio.create_advisor, c.designer, c.framework_id,
                   c.supervisor.user_id, specialists=["benchmarking"])  # fmt: skip
    assert err.code == "contract_pending"
    view = run(database, c.studio.create_advisor, c.designer, c.framework_id,
               c.supervisor.user_id)  # fmt: skip
    validate("agent-team-plan", view)

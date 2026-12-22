# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-120 على PostgreSQL حقيقي: وكيل يبحث في مراجع خطته المختومة وحدها، ومهارة الصياغة والإنسان لا
يفتحان المنفذ (C22؛ CR-005 البندان 4 و 5، DS-03.R007، CLAUDE.md §3.5)."""

from __future__ import annotations

import uuid

import pytest

from app.agents.api import AgentRejected
from app.policy.api import PermissionDenied, Subject
from app.shared.library_text import carries
from app.studio.api import BuildNotFound, StudioRejected, open_library
from tests.evidence_helpers import ACTIVE
from tests.integration.test_agent_references_pg import FABRIC, shipped
from tests.integration.test_auth_pg import _org
from tests.integration.test_framework_pg import audits
from tests.integration.test_library_search_pg import OPEN, installed, pack  # noqa: F401
from tests.integration.test_studio_pg import cast, drafted, http  # noqa: F401
from tests.proposed_contracts import library_contracts  # noqa: F401

GAPS, DRAFT = "excellence.gap_detection", "excellence.subcriterion_draft"
RACER = {"reference_id": "kpi-racer", "purposes": ["kpi_quality"]}


def searches(database, org):
    return [details for _, details in audits(database, org, "library.searched")]


def system(org):
    return Subject.for_system(org.id, ACTIVE)


def opened(database, c, agent, skill_id=GAPS, who=None, ask=None):
    with database.app_conn() as conn:
        port = open_library(c.studio.registry, OPEN, conn, who or system(c.org), agent, skill_id)
        return port.search(*(ask or ("kites", "kpi_quality")))


def test_an_agent_finds_what_its_sealed_plan_grants(database, cast, installed, library_contracts):
    _, agent = shipped(database, cast, references=[RACER, FABRIC])
    answer = opened(database, cast, agent)
    [passage] = answer.passages
    assert (passage.reference_id, passage.edition, passage.page) == ("kpi-racer", "2025", 1)
    assert passage.kind == "guidance" and carries(passage.text) and answer.message_ar is None
    [details] = searches(database, cast.org)
    assert details["skill_id"] == GAPS and details["results"] == 1
    with database.app_scope(cast.org.id) as conn:
        actor = conn.execute("SELECT actor->>'type', actor->>'agent_id' FROM audit.events"
                             " WHERE action = 'library.searched'").fetchone()  # fmt: skip
    assert actor == ("agent", str(agent))


def test_without_a_grant_the_agent_sees_neither_result_nor_count(
    database, cast, installed, library_contracts
):
    _, agent = shipped(database, cast, references=[FABRIC])
    refused = opened(database, cast, agent)
    assert (refused.message_ar, refused.passages) == ("لم أجد", ())
    for ask in (("تنظيف العدسة", "service_improvement"), ("kites", "benchmarking"),
                ("beehives", "quality_management")):  # fmt: skip
        assert opened(database, cast, agent, ask=ask) == refused
    for details in searches(database, cast.org):
        assert details["results"] == 0
        assert set(details["searched_reference_ids"]) <= {"kpi-fabric"}


def test_the_port_is_closed_to_drafting_strangers_and_people(
    database, cast, installed, library_contracts
):
    view, agent = shipped(database, cast)
    team = view["members"][0]["skills"]
    assert GAPS in team
    with pytest.raises(StudioRejected) as caught:
        opened(database, cast, agent, "excellence.benchmarking")
    assert caught.value.code == "skill_not_in_team"
    without_tool = [s for s in team if s != GAPS]
    assert without_tool
    for skill_id in without_tool:
        with pytest.raises(StudioRejected) as caught:
            opened(database, cast, agent, skill_id)
        assert caught.value.code == "tool_not_allowed"
    for who in (cast.admin, cast.designer):
        with pytest.raises(PermissionDenied):
            opened(database, cast, agent, who=who)
    with pytest.raises(BuildNotFound):
        opened(database, cast, uuid.uuid4())
    other = _org(database, "library-x")
    with pytest.raises(BuildNotFound):
        opened(database, cast, agent, who=system(other))
    assert searches(database, cast.org) == []


def test_a_stopped_agent_loses_an_open_port(database, cast, installed, library_contracts):
    _, agent = shipped(database, cast, references=[RACER])
    with database.app_conn() as conn:
        port = open_library(cast.studio.registry, OPEN, conn, system(cast.org), agent, GAPS)
        assert port.search("kites", "kpi_quality").passages
        cast.studio.registry.suspend(conn, cast.admin, agent)
        with pytest.raises(AgentRejected):
            port.search("kites", "kpi_quality")

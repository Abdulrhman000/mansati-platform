# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-205-link على PostgreSQL حقيقي: وكيل نُشر من مسار إجراء، يُستدعى نموذجه بمعرّفه ومعرّف إجرائه
معاً، ولا يرى مستأجر آخر صلته (C9، C22؛ DS-07.R003)."""

from __future__ import annotations

import uuid

import pytest

from app.model_gateway.api import InvalidRequest
from app.model_gateway.invocations import PgInvocationLog
from app.policy.api import Grant, Role, Subject
from app.studio.api import AgentProcedures, procedure_of
from tests.integration.test_agent_spec_pg import (  # noqa: F401
    checked,
    http,
    link_contracts,
    org_http,
    orgs,
    ready_draft,
    spec_contracts,
    step,
    world,
    zb_contracts,
    zb_http,
)
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_zb_baseline_pg import audits
from tests.unit.test_model_gateway import Harness


@pytest.fixture
def agent(http, database, world):
    """وكيل منشور من مسار إجراء، ومعرّف إجرائه."""
    a = world[0]
    build, (supervisor, _), _, doc = ready_draft(http, database, world)
    checked(http, world, build)
    step(http, build, "submit")
    _as(http, Subject(supervisor, a.id, frozenset({Grant(Role.REVIEWER)})))
    step(http, build, "supervisor-decision", decision="approved")
    _as(http, a.admin())
    step(http, build, "management-decision", decision="approved")
    step(http, build, "deploy")
    with database.app_scope(a.id) as conn:
        [made] = conn.execute("SELECT id FROM agents.agent_definitions").fetchall()
    return made[0], uuid.UUID(doc["id"])


@pytest.fixture
def gateway(database):
    h = Harness()
    h.log = h.gateway._log = PgInvocationLog(database.app)
    h.gateway._links = AgentProcedures(database.app.connect)
    return h


def test_a_run_of_an_agent_on_a_procedure_carries_the_procedure(database, world, agent, gateway):
    a, (made, procedure) = world[0], agent
    with database.app_scope(a.id) as conn:
        assert procedure_of(conn, made) == procedure
        assert procedure_of(conn, uuid.uuid4()) is None
    with pytest.raises(InvalidRequest, match="procedure_link_missing"):
        gateway.generate(tenant_id=a.id, agent_id=made)
    gateway.generate(tenant_id=a.id, agent_id=made, procedure_id=procedure)
    with database.app_scope(a.id) as conn:
        rows = conn.execute("SELECT agent_id, procedure_id FROM model_gateway.invocations")
        assert rows.fetchall() == [(made, procedure)]
    [event] = audits(database, a, "model.invoked")
    assert (event["details"]["agent_id"], event["details"]["procedure_id"]) == (
        str(made), str(procedure))  # fmt: skip


def test_the_link_belongs_to_its_tenant(database, orgs, agent, gateway):
    made, _ = agent
    links = AgentProcedures(database.app.connect)
    assert links.procedure_of(orgs[1].id, made) is None
    assert links.procedure_of(orgs[0].id, made) == agent[1]

"""T-205-link: كل استدعاء نموذج يذكر وكيله وإجراءه صراحة، والبوابة ترفض وكيلاً على مسار إجراء بلا
معرّف إجرائه قبل أي تكلفة، ولا تكمل صلة ناقصة (C9؛ DS-07.R003، Q-332، Q-337)."""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

import pytest

from app.model_gateway.api import InvalidRequest
from tests.unit.test_model_gateway import Harness, Links
from tests.unit.test_model_gateway_routing import TENANT

APP = Path(__file__).resolve().parents[2] / "app"
AGENT, PROCEDURE = uuid.uuid4(), uuid.uuid4()


def linked(links):
    h = Harness()
    h.gateway._links = links
    return h


def test_every_call_site_states_both_links():
    sites = {}
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "CallContext":
                sites[path.relative_to(APP).as_posix()] = {k.arg for k in node.keywords}
    assert set(sites) == {
        "drafting/critic.py", "drafting/generate.py", "framework/extract.py",
        "model_gateway/g2/run.py", "studio/proposal.py"}  # fmt: skip  # موضع جديد يُراجع هنا
    assert all({"agent_id", "procedure_id"} <= given for given in sites.values()), sites


def test_an_agent_on_a_procedure_path_is_called_with_both():
    h = linked(Links(PROCEDURE))
    h.generate(agent_id=AGENT, procedure_id=PROCEDURE)
    [made] = h.log.records
    assert (made.agent_id, made.procedure_id) == (AGENT, PROCEDURE)
    details = made.audit_details()
    assert (details["agent_id"], details["procedure_id"]) == (str(AGENT), str(PROCEDURE))
    assert h.gateway._links.asked == [(TENANT, AGENT)]


@pytest.mark.parametrize(
    ("given", "code"),
    [(None, "procedure_link_missing"), (uuid.uuid4(), "procedure_link_mismatch")],
)
def test_a_missing_or_other_procedure_is_refused_before_any_cost(given, code):
    h = linked(Links(PROCEDURE))
    with pytest.raises(InvalidRequest) as refusal:
        h.generate(agent_id=AGENT, procedure_id=given)
    assert refusal.value.code == code
    assert h.log.records == [] and h.calls("pub") == h.calls("local") == 0


def test_an_agent_without_a_procedure_path_stays_without_one():
    h = linked(Links(None))
    h.generate(agent_id=AGENT)
    assert (h.log.records[0].agent_id, h.log.records[0].procedure_id) == (AGENT, None)


def test_an_agent_call_without_the_check_is_refused():
    h = Harness()
    with pytest.raises(InvalidRequest) as refusal:
        h.generate(agent_id=AGENT, procedure_id=PROCEDURE)
    assert refusal.value.code == "links_unavailable"


def test_a_call_with_no_known_link_is_not_checked_nor_guessed():
    h = linked(Links(PROCEDURE))
    h.generate()
    h.generate(procedure_id=PROCEDURE)
    assert [(r.agent_id, r.procedure_id) for r in h.log.records] == [(None, None),
                                                                     (None, PROCEDURE)]  # fmt: skip
    assert h.gateway._links.asked == []
    assert "agent_id" not in h.log.records[0].audit_details()

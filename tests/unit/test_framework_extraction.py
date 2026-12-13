"""T-104-cont: نوع المهمة ``framework_extraction`` في التوجيه وعبر بوابة النماذج الفعلية بمحولات
محقونة بلا شبكة (C9، C3؛ Q-263؛ DS-10.R002، DS-10.R009، DS-11.R009؛ CLAUDE.md §3.6 و §3.7)."""

from __future__ import annotations

import copy
import uuid

import pytest
import yaml

from app.framework.extract import TASK_TYPE, GatewayExtractor, gateway_ready
from app.framework.jobs import ExtractPayload, handle
from app.model_gateway.routing import (
    PROPOSED_TASK_TYPES,
    ROUTING_PATH,
    RoutingConfigError,
    load_routing,
    parse_routing,
)
from tests.proposed_contracts import framework_cont  # noqa: F401
from tests.unit.test_model_gateway import Harness
from tests.unit.test_model_gateway_routing import TENANT, document

ROUTE = {
    "timeout_seconds": 60,
    "reasoning_effort": "medium",
    "arabic_drafting": False,
    "fallback_chain": [{"adapter": "pub", "model": "p1"}, {"adapter": "local", "model": "m1"}],
}


def with_extraction(chain=None):
    doc = document()
    route = copy.deepcopy(ROUTE)
    if chain is not None:
        route["fallback_chain"] = chain
    doc["task_types"][TASK_TYPE] = route
    return doc


def test_proposed_task_type_is_validated_but_inactive_until_the_contract_has_it():
    assert TASK_TYPE in PROPOSED_TASK_TYPES and not gateway_ready()
    config = parse_routing(with_extraction(), "development")
    assert TASK_TYPE not in config.task_types  # لا يُفعَّل قبل model-invocation 1.2.0
    broken = with_extraction([{"adapter": "nope", "model": "x"}])
    with pytest.raises(RoutingConfigError):  # ومدخله المعيب فشل مغلق ولو كان معطلاً
        parse_routing(broken, "development")
    unknown = document()
    unknown["task_types"]["made_up"] = copy.deepcopy(ROUTE)
    with pytest.raises(RoutingConfigError, match="made_up"):
        parse_routing(unknown, "development")
    assert TASK_TYPE not in load_routing("development").task_types


def test_repository_routing_keeps_extraction_local_and_non_drafting(framework_cont):  # noqa: F811
    assert gateway_ready()
    raw = yaml.safe_load(ROUTING_PATH.read_text(encoding="utf-8"))
    assert raw["task_types"][TASK_TYPE]["fallback_chain"] == [
        {"adapter": "local", "model": "local-instruct"}
    ]
    route = load_routing("development").route(TASK_TYPE)
    assert route.arabic_drafting is False and route.reasoning_effort == "medium"


def test_confidential_document_never_reaches_a_hosted_adapter(framework_cont):  # noqa: F811
    """CLAUDE.md §3.7: السلسلة تبدأ بمحول مستضاف، والوثيقة confidential تذهب إلى المحلي وحده."""
    h = Harness(parse_routing(with_extraction(), "development"))
    beats = []
    proposal = GatewayExtractor(h.gateway, 200).propose(
        "نص سري", "award", "confidential", TENANT, heartbeat=lambda: beats.append(1)
    )
    assert proposal.status == "generated" and proposal.text == "من local"
    assert h.calls("pub") == 0 and h.calls("local") == 1 and beats == [1]
    statuses = [(r.adapter_name, r.status, r.task_type) for r in h.log.records]
    assert statuses == [("pub", "blocked_by_classification", TASK_TYPE),
                        ("local", "success", TASK_TYPE)]  # fmt: skip


@pytest.mark.parametrize("classification", ["confidential", "secret"])
def test_hosted_only_chain_refuses_without_a_call(framework_cont, classification):  # noqa: F811
    h = Harness(parse_routing(with_extraction([{"adapter": "pub", "model": "p1"}]), "development"))
    proposal = GatewayExtractor(h.gateway, 200).propose("نص", "award", classification, TENANT)
    assert (proposal.status, proposal.code, proposal.text) == ("refused", "no_eligible_adapter",
                                                               None)  # fmt: skip
    assert h.calls("pub") == 0


def test_internal_document_may_use_the_chain_in_order(framework_cont):  # noqa: F811
    h = Harness(parse_routing(with_extraction(), "development"))
    proposal = GatewayExtractor(h.gateway, 200).propose("نص", "award", "internal", TENANT)
    assert proposal.status == "generated" and h.calls("pub") == 1 and h.calls("local") == 0


def test_token_cap_and_unknown_task_are_refusals(framework_cont):  # noqa: F811
    from datetime import timedelta

    from app.model_gateway.caps import ConfigCapSource

    capped = Harness(parse_routing(with_extraction(), "development"),
                     caps=ConfigCapSource(timedelta(hours=24), 10, 10, 10))  # fmt: skip
    proposal = GatewayExtractor(capped.gateway, 200).propose("نص", "award", "internal", TENANT)
    assert (proposal.status, proposal.code) == ("refused", "token_cap_reached")
    plain = Harness()  # توجيه بلا نوع الاستخراج
    proposal = GatewayExtractor(plain.gateway, 200).propose("نص", "award", "internal", TENANT)
    assert (proposal.status, proposal.code) == ("refused", "unknown_task_type")


def test_job_payload_and_unconfigured_handler():
    ids = {"framework_id": uuid.uuid4(), "file_id": uuid.uuid4(), "requested_by": uuid.uuid4()}
    payload = ExtractPayload(classification="secret", text="نص", **ids)
    assert payload.model_dump(mode="json")["classification"] == "secret"
    with pytest.raises(ValueError):
        ExtractPayload.model_validate({**payload.model_dump(), "classification": "top"})
    with pytest.raises(RuntimeError, match="غير مهيأة"):
        handle(object(), payload)

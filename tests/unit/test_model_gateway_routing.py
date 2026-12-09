"""T-009a: ملف التوجيه يُتحقق منه كاملاً، والفشل مغلق (C9، DS-10.R002، DS-10.R014، DS-05.R007)."""

from __future__ import annotations

import copy
import uuid
from decimal import Decimal

import pytest
import yaml

from app.model_gateway.routing import (
    ROUTING_PATH,
    AdapterClass,
    ChainEntry,
    RoutingConfigError,
    contract_task_types,
    load_routing,
    parse_routing,
)

TENANT = uuid.uuid4()


def document() -> dict:
    return {
        "version": 1,
        "currency": "USD",
        "adapters": {
            "local": {
                "class": "local",
                "endpoint": "http://model-local:8000/v1/",
                "allow_insecure_http": True,
                "models": {"m1": {"g2_certified": True, "supports_reasoning_effort": True}},
            },
            "sov": {
                "class": "sovereign_private",
                "endpoint": "https://sovereign.example.sa/v1",
                "api_key_env": "MANSATI_MODEL_SOV_KEY",
                "approved_tenants": [str(TENANT)],
                "models": {"s1": {"g2_certified": False, "input_cost_per_1k": 0.5}},
            },
            "pub": {
                "class": "hosted_public",
                "endpoint": "https://api.example.com/v1",
                "api_key_file": "/run/secrets/model_pub_key",
                "models": {"p1": {"g2_certified": True, "output_cost_per_1k": 2}},
            },
            "mock": {"class": "mock", "models": {"echo": {"g2_certified": False}}},
        },
        "task_types": {
            "draft_subcriterion": {
                "timeout_seconds": 30,
                "reasoning_effort": "high",
                "arabic_drafting": True,
                "fallback_chain": [
                    {"adapter": "pub", "model": "p1"},
                    {"adapter": "local", "model": "m1"},
                ],
            }
        },
    }


def test_valid_document_is_parsed():
    config = parse_routing(document(), "development")
    local = config.adapters["local"]
    assert local.adapter_class is AdapterClass.LOCAL
    assert local.endpoint == "http://model-local:8000/v1"
    assert config.adapters["sov"].approved_tenants == frozenset({TENANT})
    assert config.adapters["sov"].models["s1"].input_cost_per_1k == Decimal("0.5")
    assert config.adapters["pub"].api_key_file == "/run/secrets/model_pub_key"
    route = config.route("draft_subcriterion")
    assert route.reasoning_effort == "high"
    assert route.fallback_chain[0] == ChainEntry("pub", "p1")
    assert config.model(route.fallback_chain[1]).g2_certified is True
    assert ChainEntry("mock", "echo") in config.candidates()
    assert len(config.candidates()) == 4


def test_repository_file_loads_in_production_without_mock():
    config = load_routing("production")
    assert all(a.adapter_class is not AdapterClass.MOCK for a in config.adapters.values())
    assert set(config.task_types) <= contract_task_types()
    # لا نموذج معتمد في G2 قبل أداة T-010 والمراجعة البشرية (P-09).
    assert not any(config.model(e).g2_certified for e in config.candidates())


def test_unknown_task_type_route_fails_closed():
    with pytest.raises(RoutingConfigError):
        parse_routing(document(), "test").route("summarize")


def mutate(path: str, value: object) -> dict:
    doc = copy.deepcopy(document())
    *parents, last = path.split(".")
    node = doc
    for part in parents:
        node = node[int(part)] if isinstance(node, list) else node[part]
    if value is DELETE:
        del node[last]
    elif isinstance(node, list):
        node[int(last)] = value
    else:
        node[last] = value
    return doc


DELETE = object()
T = "task_types.draft_subcriterion"


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("extra", 1),
        ("version", 2),
        ("currency", "usd"),
        ("adapters", {}),
        ("task_types", []),
        ("adapters.local.unknown", True),
        ("adapters.local.class", "cloud"),
        ("adapters.Local", {"class": "mock", "models": {"x": {"g2_certified": False}}}),
        ("adapters.local.allow_insecure_http", "yes"),
        ("adapters.local.endpoint", DELETE),
        ("adapters.mock.endpoint", "https://x.example/v1"),
        ("adapters.pub.endpoint", "http://api.example.com/v1"),
        ("adapters.sov.endpoint", "http://sovereign.example.sa/v1"),
        ("adapters.pub.endpoint", "ftp://api.example.com/v1"),
        ("adapters.pub.endpoint", "https:///v1"),
        ("adapters.pub.endpoint", "https://user:pw@api.example.com/v1"),
        ("adapters.pub.endpoint", "https://api.example.com/v1?key=abc"),
        ("adapters.pub.endpoint", 5),
        ("adapters.pub.api_key_env", "OPENAI_API_KEY"),
        ("adapters.pub.api_key_env", "MANSATI_MODEL_PUB"),
        ("adapters.pub.api_key_file", "secrets/key"),
        ("adapters.mock.api_key_env", "MANSATI_MODEL_X"),
        ("adapters.pub.approved_tenants", [str(TENANT)]),
        ("adapters.sov.approved_tenants", "all"),
        ("adapters.sov.approved_tenants", ["not-a-uuid"]),
        ("adapters.local.models", {}),
        ("adapters.local.models.m1.g2_certified", DELETE),
        ("adapters.local.models.m1.g2_certified", "true"),
        ("adapters.local.models.m1.colour", "red"),
        ("adapters.local.models.m1.input_cost_per_1k", -1),
        ("adapters.local.models.m1.input_cost_per_1k", True),
        ("adapters.local.models.m1.input_cost_per_1k", float("inf")),
        ("adapters.local.models", {"bad name": {"g2_certified": True}}),
        (f"{T}.timeout_seconds", 0),
        (f"{T}.timeout_seconds", "30"),
        (f"{T}.reasoning_effort", "max"),
        (f"{T}.reasoning_effort", DELETE),
        (f"{T}.arabic_drafting", 1),
        (f"{T}.fallback_chain", []),
        (f"{T}.fallback_chain.0", {"adapter": "nope", "model": "p1"}),
        (f"{T}.fallback_chain.0", {"adapter": "pub", "model": "m1"}),
        (f"{T}.fallback_chain.1", {"adapter": "pub", "model": "p1"}),
        (f"{T}.fallback_chain.0", {"adapter": "pub", "model": "p1", "weight": 1}),
        ("task_types.summarize", copy.deepcopy(document()["task_types"]["draft_subcriterion"])),
    ],
)
def test_invalid_documents_fail_closed(path, value):
    with pytest.raises(RoutingConfigError):
        parse_routing(mutate(path, value), "development")


def test_key_from_env_and_file_together_is_rejected():
    doc = mutate("adapters.pub.api_key_env", "MANSATI_MODEL_PUB_KEY")
    with pytest.raises(RoutingConfigError):
        parse_routing(doc, "development")


def test_mock_is_refused_in_production():
    with pytest.raises(RoutingConfigError, match="mock"):
        parse_routing(document(), "production")


def test_root_must_be_a_mapping():
    with pytest.raises(RoutingConfigError):
        parse_routing(["adapters"], "test")


def test_duplicate_keys_and_bad_yaml_fail_closed(tmp_path):
    path = tmp_path / "routing.yaml"
    path.write_text("version: 1\nversion: 1\n", encoding="utf-8")
    with pytest.raises(RoutingConfigError, match="مكرر"):
        load_routing("test", path)
    path.write_text("version: [1\n", encoding="utf-8")
    with pytest.raises(RoutingConfigError, match="YAML"):
        load_routing("test", path)
    path.write_text("!!python/object:os.system {}\n", encoding="utf-8")
    with pytest.raises(RoutingConfigError):
        load_routing("test", path)


def test_round_trip_through_yaml(tmp_path):
    path = tmp_path / "routing.yaml"
    path.write_text(yaml.safe_dump(document(), allow_unicode=True), encoding="utf-8")
    assert load_routing("test", path).currency == "USD"


def test_routing_file_is_in_config_dir():
    assert ROUTING_PATH.parent.name == "config"

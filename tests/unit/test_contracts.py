"""T-004: التحقق من عقود البيانات بـ JSON Schema 2020-12 (DS-10)."""

import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing.exceptions import NoSuchResource

from app.shared import contracts
from app.shared.contracts import (
    ContractError,
    UnknownContractError,
    list_contracts,
    load_schema,
    validate,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "contracts"
NAMES = list_contracts()
ID_PATTERN = re.compile(r"^urn:mansati:contracts:(?P<name>[a-z][a-z0-9-]*):v(?P<major>\d+)$")
SEMVER = re.compile(r"^(?P<major>0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")

# سبب الرفض المتوقع لكل مثال غير صالح: (الكلمة المفتاحية، نص يظهر في المسار أو الرسالة).
INVALID_EXPECTED = {
    "artifact/unknown-block-type": ("enum", "type"),
    "artifact/finding-without-source-or-mark": ("minItems", "sources"),
    "artifact/finding-without-basis": ("required", "basis"),
    "artifact/assumption-with-sources": ("maxItems", "sources"),
    "artifact/approved-trial": ("enum", "status"),
    "artifact/number-without-source": ("required", "source"),
    "project/unknown-role": ("enum", "my_role"),
    "task/run-status": ("enum", "status"),
    "run/above-l2": ("enum", "effective"),
    "run/stop-without-person": ("required", "by"),
    "run-step/output-text": ("additionalProperties", "0"),
    "proposal/change-without-version": ("required", "version_no"),
    "roi-entry/amount-without-currency": ("type", "currency"),
    "roi-entry/figure-without-evidence": ("minItems", "evidence_item_ids"),
    "roi-entry/estimate-shown-as-measured": ("const", "basis"),
    "roi-entry/avoidance-without-range": ("type", "low"),
    "roi-entry/pending-that-counts": ("const", "status"),
    "roi-entry/lapsed-that-counts": ("maxItems", "lapsed"),
    "roi-entry/zero-in-place-of-unknown": ("pattern", "amount"),
    "roi-entry/cascade-without-source": ("type", "source_entry_id"),
    "roi-entry/proof-without-net": ("dependentRequired", "net"),
    "roi-entry/summed-kinds": ("additionalProperties", "total"),
    "justification-card/figure-without-evidence": ("minItems", "evidence_item_ids"),
    "justification-card/customer-reader": ("enum", "register"),
    "justification-card/written-by-model": ("const", "llm_assisted"),
    "zb-ruleset/value-without-source": ("minLength", "source_ar"),
    "zb-ruleset/silent-loss": ("oneOf", "items"),
    "zb-ruleset/unknown-status": ("enum", "status"),
    "agent-spec-draft/recorded-without-source": ("minItems", "sources"),
    "agent-spec-draft/entered-without-writer": ("type", "entered_by"),
    "agent-spec-draft/model-written-field": ("enum", "outputs"),
    "organization-position/missing-unit": ("required", "unit_id"),
    "person-profile/bad-leadership-level": ("enum", "leadership_level"),
    "organization-sop/extra-field": ("additionalProperties", "name_en"),
    "organization-sop/no-accountable": ("contains", "raci"),
    "organization-sop/rename-is-not-a-reason": ("enum", "review_reason"),
    "organization-sop/two-responsible": ("maxContains", "raci"),
    "organization-sop/unknown-task-class": ("enum", "task_class"),
    "procedure/estimate-with-high-confidence": ("enum", "confidence"),
    "procedure/frozen-without-date": ("type", "frozen_at"),
    "procedure/missing-figure-with-value": ("type", "value"),
    "policy-decision/bad-input-hash": ("pattern", "input_hash"),
    "license-claims/bad-environment": ("enum", "environment"),
    "domain-event/zero-seq": ("minimum", "seq"),
    "agent-definition/missing-supervisor": ("required", "supervisor_user_id"),
    "agent-definition/l3-without-mandate": ("required", "autonomy_mandate_ref"),
    "agent-definition/l4-null-mandate": ("type", "autonomy_mandate_ref"),
    "agent-definition/l3-empty-mandate": ("minLength", "autonomy_mandate_ref"),
    "agent-definition/bad-uuid": ("format", "uuid"),
    "agent-definition/bad-date-time": ("format", "date-time"),
    "agent-definition/unknown-field": ("additionalProperties", "allowed_tools"),
    "framework-criterion/star-rating-without-scale": ("required", "star_scale"),
    "framework-criterion/star-rating-null-scale": ("type", "star_scale"),
    "framework-criterion/subcriterion-without-parent": ("required", "parent_id"),
    "evidence-item/media-type-not-allowed": ("enum", "media_type"),
    "evidence-item/file-kind-without-file": ("required", "file"),
    "evidence-item/approved-without-decider": ("required", "decided_by"),
    "evidence-item/bad-date": ("format", "date"),
    "maturity-scorecard/missing-dimension": ("required", "stability"),
    "maturity-scorecard/dimension-out-of-range": ("pattern", "100.01"),
    "maturity-scorecard/unmeasured-without-reason": ("oneOf", "impact"),
    "model-invocation/hosted-confidential-success": ("const", "blocked_by_classification"),
    "draft-section/approved-without-review": ("required", "review"),
    "draft-section/kind-not-llm-assisted": ("const", "kind"),
    "skill-manifest/llm-assisted-without-human-approval": ("const", "requires_human_approval"),
}

# أسماء الحقول المتداخلة التي تحمل بيانات شخصية؛ يجب أن تُوسم personal صراحة (README العقود).
PERSONAL_FIELD_NAMES = {"from", "to", "cc", "bcc", "ip", "email", "phone", "national_id"}


def _fixtures(group):
    return sorted(FIXTURES.glob(f"*/{group}/*.json"))


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _key(path):
    return f"{path.parent.parent.name}/{path.stem}"


# --- المخططات نفسها ---


def test_every_contract_is_discovered():
    assert len(NAMES) == 39


@pytest.mark.parametrize("name", NAMES)
def test_schema_is_valid_against_2020_12_metaschema(name):
    schema = load_schema(name)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(schema)


@pytest.mark.parametrize("name", NAMES)
def test_id_and_version_metadata(name):
    schema = load_schema(name)
    id_match = ID_PATTERN.match(schema["$id"])
    assert id_match, schema["$id"]
    assert id_match["name"] == name
    version = SEMVER.match(schema["x-version"])
    assert version, schema["x-version"]
    assert version["major"] == id_match["major"]


def test_ids_are_unique():
    ids = [load_schema(n)["$id"] for n in NAMES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("name", NAMES)
def test_entities_forbid_undocumented_fields(name):
    assert load_schema(name)["additionalProperties"] is False


def test_readme_index_lists_exactly_the_schema_files():
    readme = (contracts.CONTRACTS_DIR / "README.md").read_text(encoding="utf-8")
    index = readme.split("## الفهرس", 1)[1].split("\n## ", 1)[0]
    listed = re.findall(r"\[([a-z0-9-]+\.schema\.json)\]\(\1\)", index)
    on_disk = {p.name for p in contracts.CONTRACTS_DIR.glob("*.schema.json")}
    assert len(listed) == len(set(listed))
    assert set(listed) == on_disk


def test_every_top_level_property_has_sensitivity():
    missing = {
        (name, prop)
        for name in NAMES
        for prop, spec in load_schema(name)["properties"].items()
        if "x-sensitivity" not in spec
    }
    assert missing == set()


def _nested_properties(node, path=""):
    """كل الخصائص المتداخلة تحت المستوى الأعلى، بمساراتها."""
    if isinstance(node, dict):
        for key, sub in node.get("properties", {}).items():
            yield f"{path}.{key}", key, sub
            yield from _nested_properties(sub, f"{path}.{key}")
        for keyword in ("items", "oneOf", "anyOf", "allOf"):
            child = node.get(keyword)
            for item in child if isinstance(child, list) else [child] if child else []:
                yield from _nested_properties(item, path)


@pytest.mark.parametrize("name", NAMES)
def test_nested_personal_fields_are_labelled_personal(name):
    wrong = [
        path
        for top, spec in load_schema(name)["properties"].items()
        for path, key, sub in _nested_properties(spec, top)
        if key in PERSONAL_FIELD_NAMES and sub.get("x-sensitivity") != "personal"
    ]
    assert wrong == []


# --- الأمثلة ---


@pytest.mark.parametrize("name", NAMES)
def test_every_contract_has_a_valid_example(name):
    assert list((FIXTURES / name / "valid").glob("*.json")), name


def test_fixture_folders_match_contract_names():
    assert {p.name for p in FIXTURES.iterdir() if p.is_dir()} == set(NAMES)


@pytest.mark.parametrize("path", _fixtures("valid"), ids=_key)
def test_valid_examples_pass(path):
    validate(path.parent.parent.name, _load(path))


def test_every_invalid_example_has_an_expected_reason():
    assert {_key(p) for p in _fixtures("invalid")} == set(INVALID_EXPECTED)


@pytest.mark.parametrize("path", _fixtures("invalid"), ids=_key)
def test_invalid_examples_fail_for_the_expected_reason(path):
    keyword, mention = INVALID_EXPECTED[_key(path)]
    with pytest.raises(ContractError) as excinfo:
        validate(path.parent.parent.name, _load(path))
    assert any(
        v.keyword == keyword and (mention in v.path or mention in v.message)
        for v in excinfo.value.violations
    ), excinfo.value.violations


@pytest.mark.parametrize(
    "media_type",
    ["message/rfc822", "application/vnd.ms-outlook", "image/png", "image/jpeg", "image/webp"],
)
def test_new_evidence_media_types_are_accepted(media_type):
    accepted = {
        _load(p)["file"]["media_type"]
        for p in (FIXTURES / "evidence-item" / "valid").glob("*.json")
    }
    assert media_type in accepted


# --- الصيغ والسلوك ---


@pytest.mark.parametrize(
    ("field", "bad"),
    [("id", "1234"), ("created_at", "2026-12-09"), ("created_at", "not-a-time")],
)
def test_formats_are_enforced_not_annotations(field, bad):
    instance = _load(FIXTURES / "agent-definition" / "valid" / "minimal.json")
    instance[field] = bad
    with pytest.raises(ContractError) as excinfo:
        validate("agent-definition", instance)
    assert [v.keyword for v in excinfo.value.violations] == ["format"]


def test_required_formats_have_checkers():
    assert contracts.REQUIRED_FORMATS <= set(contracts._FORMAT_CHECKER.checkers)


def test_error_message_is_arabic_and_names_contract_and_field():
    instance = _load(FIXTURES / "agent-definition" / "invalid" / "missing-supervisor.json")
    with pytest.raises(ContractError) as excinfo:
        validate("agent-definition", instance)
    message = str(excinfo.value)
    assert message.startswith("الكيان لا يطابق العقد agent-definition")
    assert "الحقل /" in message
    assert "supervisor_user_id" in message
    assert excinfo.value.contract == "agent-definition"


@pytest.mark.parametrize("name", ["no-such-contract", "../secrets", "Agent-Definition", ""])
def test_unknown_or_unsafe_contract_name_is_rejected(name):
    with pytest.raises(UnknownContractError):
        validate(name, {})


def test_schema_is_cached():
    assert load_schema("evidence-item") is load_schema("evidence-item")
    assert contracts._validator("evidence-item") is contracts._validator("evidence-item")


def test_remote_refs_are_never_fetched():
    with pytest.raises(NoSuchResource):
        contracts._no_remote("https://example.org/schema.json")
    resolver = contracts._registry().resolver()
    with pytest.raises(Exception, match="example.org"):
        resolver.lookup("https://example.org/schema.json")


def test_local_registry_resolves_every_contract_id():
    resolver = contracts._registry().resolver()
    for name in NAMES:
        assert resolver.lookup(load_schema(name)["$id"]).contents == load_schema(name)

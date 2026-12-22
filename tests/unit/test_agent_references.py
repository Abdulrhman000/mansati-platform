"""T-119 بلا قاعدة: مراجع كل قالب وكيل وكل مهارة استشارية من سجل المراجع، ولا يجتمع دليلا إطارين
في عضو، والمتخصصون الخمسة قوالب بلا أداة ولا صلاحية (C22، C23؛ DS-03.R007، DS-03.R013؛ Q-302)."""

from __future__ import annotations

import json
import uuid

import pytest

from app.advisor.skills import SKILLS
from app.agents.api import SkillCatalog, check_team
from app.agents.loader import LoaderSettings
from app.framework import registry as reg
from app.framework.api import Grant, NodeRef, common, default_registry, skill_grants
from app.framework.registry import RegistryInvalid
from app.gap_engine.sources import criteria_facts, obligation_of
from app.studio import plan
from app.studio.api import StudioRejected
from app.studio.blueprints import BlueprintInvalid, ExplorerLimits, load
from app.studio.service import _merge
from tests.agent_helpers import agent_template, allow_all
from tests.studio_helpers import GOAL, UNIT_A, gap, snapshot
from tests.unit.test_studio import edited

EXCELLENCE = load()["excellence"]
TEAM = EXCELLENCE.domain.team
ROWS = default_registry().rows


def ids(member):
    return [r["reference_id"] for r in member["references"]]


def test_every_advisory_skill_has_its_own_list_and_nothing_else_does():
    assert set(reg._default_skills()) == set(SKILLS)
    assert all(skill_grants(s) for s in SKILLS)
    assert skill_grants("excellence.draft_subcriterion") == ()


def test_a_bad_skill_list_loads_nothing(tmp_path):
    path = tmp_path / "skills.json"
    outside = {"reference_id": "kpi-fabric", "purposes": ["award_assessment"]}
    for doc in ({"skills": {"s": [outside]}}, {"skills": {"s": [{}]}}, {"skills": []}, []):
        path.write_text(json.dumps(doc), encoding="utf-8")
        with pytest.raises(RegistryInvalid):
            reg.read_skills(path, default_registry())


def test_the_five_specialists_are_templates_the_loader_accepts():
    assert [s.skill for s in TEAM.specialists] == list(SKILLS)
    for s in TEAM.specialists:
        member = plan.specialist_member(TEAM, s)
        assert member["skills"] == [s.skill] and member["lens"] == "macro"
        assert member["autonomy"]["level"] == "L0"
        assert member["references"] == plan.reference_docs(skill_grants(s.skill))
        doc = agent_template(uuid.uuid4(), skills=member["skills"], lens="macro")
        team = check_team(doc, SkillCatalog.load(), settings=LoaderSettings.from_defaults(),
                          entitled=allow_all)  # fmt: skip
        assert set(team.autonomy.values()) == {"L0"}
        template = plan.template({**member, "supervisor_user_id": "x"}, code="EXC-001",
                                 framework_refs=[])  # fmt: skip
        assert template["execution_mode"] == "dry_run" and "tools" not in template


def test_a_goal_member_gets_general_references_only():
    [member] = plan.goal_team(EXCELLENCE, GOAL)
    assert ids(member) and {ROWS[i].scope for i in ids(member)} == {"general"}
    assert ids(member) == sorted(ids(member))
    assert plan.goal_team(EXCELLENCE, GOAL) == [member]  # حتمي


@pytest.mark.parametrize("guide", ["adaep-model-2026-v2", "gem-2.1", "dgep-2025-ed2"])
def test_a_team_on_a_framework_gets_that_guide_and_no_other(guide):
    snap = snapshot([gap("1.1")], c1_1=[("sop:A", UNIT_A)])
    members, _ = plan.advisor_team(EXCELLENCE, snap, 7, {guide})
    for member in members:
        assert [i for i in ids(member) if ROWS[i].scope == "specialised"] == [guide]


def test_a_member_list_narrows_and_never_widens():
    [member] = plan.goal_team(EXCELLENCE, GOAL)
    offers = {"specialist": member["references"]}

    def edit(*references):
        return _merge([member], [{"key": "specialist", "references": list(references)}], offers)

    fabric = {"reference_id": "kpi-fabric", "purposes": ["benchmarking"]}
    [changed] = edit(fabric)
    assert changed["references"] == [fabric]
    [back] = _merge([changed], [{"key": "specialist", "references": member["references"]}], offers)
    assert back["references"] == member["references"]  # العودة إلى قائمة القالب ليست توسيعاً
    assert edit()[0]["references"] == []
    for bad in (
        [{"reference_id": "gem-2.1", "purposes": ["award_assessment"]}],
        [{"reference_id": "kpi-fabric", "purposes": ["award_assessment"]}],
        [{"reference_id": "kpi-fabric", "purposes": []}],
        [fabric, fabric],
    ):
        with pytest.raises(StudioRejected) as info:
            edit(*bad)
        assert info.value.code == "reference_not_offered"
    with pytest.raises(StudioRejected):  # مسودة سابقة بلا قائمة قالب
        _merge([member], [{"key": "specialist", "references": [fabric]}], {})


@pytest.mark.parametrize("change", [
    lambda d: d["references"].append({"reference_id": "nope", "purposes": ["context"]}),
    lambda d: d["references"].append({"reference_id": "ae-data-policies-2026",
                                      "purposes": ["data_governance"]}),
    lambda d: d["references"][0].update(purposes=["award_assessment"]),
    lambda d: d["references"].append(d["references"][0]),
    lambda d: d.update(references=[]),
    lambda d: d["team"]["specialists"].append(d["team"]["specialists"][0]),
    lambda d: d["team"]["specialists"][0].update(skill="excellence.gap_detection"),
])  # fmt: skip
def test_a_blueprint_outside_the_registry_does_not_load(tmp_path, change):
    with pytest.raises(BlueprintInvalid):
        load(edited(tmp_path, change), ExplorerLimits(3, 5))


def test_the_shared_list_is_the_narrower_one():
    a = [Grant("kpi-fabric", frozenset({"benchmarking", "kpi_quality"})),
         Grant("kpi-racer", frozenset({"benchmarking"}))]  # fmt: skip
    b = [Grant("kpi-fabric", frozenset({"benchmarking"})), Grant("gem-2.1", frozenset({"x"}))]
    assert common(a, b) == (Grant("kpi-fabric", frozenset({"benchmarking"})),)
    assert common(a, []) == ()


@pytest.mark.parametrize("code,entity,want", [
    ("GEM-2.1", None, "advisory"),
    ("GEM-2.1", "abu_dhabi", "advisory"),
    ("GEM-2.1", "uae_federal", "mandatory"),
    ("ADAEP-2026-V2", None, "mandatory"),
    ("OWN-FRAMEWORK", None, "mandatory"),
])  # fmt: skip
def test_a_federal_guide_makes_no_violation_for_an_undetermined_entity(code, entity, want):
    node = NodeRef(uuid.uuid4(), uuid.uuid4(), code, uuid.uuid4(), 1, "1.1", "criterion", "معيار",
                   f"{code}:1.1", (), (), obligation="mandatory")  # fmt: skip
    assert obligation_of(node, entity) == want
    if entity is None:
        [fact] = criteria_facts([node])
        assert fact["obligation"] == want

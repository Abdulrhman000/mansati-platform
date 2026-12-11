"""T-017b: كتالوج المهارات والمحمّل بقواعد R1–R3 والنضج والاستحقاق والنطاق، بلا قاعدة."""

from __future__ import annotations

import dataclasses
import json

import pytest

from app.agents.loader import LoaderSettings, Team, check_team
from app.agents.manifest import (
    SKILLS_DIR,
    LoadRejected,
    SkillCatalog,
    SkillManifest,
    boundary_contract,
    read_manifest,
    type_key,
)
from app.policy.capability.entitlement import Decision
from tests.agent_helpers import (
    BENCH,
    DRAFT,
    EVIDENCE,
    ISSUES,
    TEAM,
    allow_all,
    manifest_doc,
    skill,
    team_catalog,
    team_docs,
    write_catalog,
)

SETTINGS = LoaderSettings(max_skills_per_agent=7)


def agent(skills=TEAM, **over):
    base = {"skills": list(skills), "lens": "micro", "perimeter": "core",
            "maturity_level": "L0", "autonomy_level": "L0"}  # fmt: skip
    return base | over


def load(catalog, skills=TEAM, entitled=allow_all, **over) -> Team:
    return check_team(agent(skills, **over), catalog, settings=SETTINGS, entitled=entitled)


def rejected(catalog, skills=TEAM, **over) -> LoadRejected:
    with pytest.raises(LoadRejected) as info:
        load(catalog, skills, **over)
    return info.value


# --- الفريق الصالح ---


def test_connected_team_loads_in_cycle_order_and_activates_one_skill_per_stage():
    team = load(team_catalog())
    assert [s.id for s in team.skills] == TEAM
    assert [s.id for s in team.resolve_stage("review")] == ["excellence.benchmark"]
    assert team.resolve_stage("improve") == ()
    assert team.activate("excellence.core_issues", "think").stage == "think"


def test_single_platform_skill_needs_no_intermediate_types():
    catalog = SkillCatalog([skill("iso.draft")])
    assert load(catalog, ["iso.draft"]).skills[0].id == "iso.draft"


def test_platform_contract_refinement_is_not_a_cycle():
    catalog = SkillCatalog([skill("iso.review", inputs_schema=DRAFT)])
    assert load(catalog, ["iso.review"]).skills[0].id == "iso.review"


# --- R1: رسم مترابط لا تكديس (DS-03.R015) ---


def test_r1_rejects_an_orphan_input():
    catalog = team_catalog()
    error = rejected(catalog, ["excellence.benchmark", "excellence.draft_section"])
    assert (error.rule, error.code, error.skill) == ("R1", "orphan_input", "excellence.benchmark")


def test_r1_rejects_an_output_nobody_consumes():
    error = rejected(team_catalog(), ["excellence.core_issues", "excellence.benchmark"])
    assert (error.rule, error.code, error.skill) == ("R1", "dangling_output",
                                                     "excellence.benchmark")  # fmt: skip


def test_r1_rejects_a_cycle():
    docs = [
        manifest_doc("bpr.a", inputs_schema="t.x", outputs_schema="t.y"),
        manifest_doc("bpr.b", stage="review", inputs_schema="t.y", outputs_schema="t.x"),
    ]
    catalog = SkillCatalog([SkillManifest.from_document(d) for d in docs])
    error = rejected(catalog, ["bpr.a", "bpr.b"])
    assert (error.rule, error.code) == ("R1", "cycle")


def test_r1_rejects_a_skill_feeding_its_own_intermediate_input():
    catalog = SkillCatalog([skill("bpr.loop", inputs_schema="t.x", outputs_schema="t.x")])
    assert rejected(catalog, ["bpr.loop"]).code == "cycle"


def test_r1_rejects_isolated_skills():
    catalog = SkillCatalog([
        skill("iso.draft"),
        skill("iso.coverage", inputs_schema="urn:mansati:contracts:kpi-series:v1",
              outputs_schema="urn:mansati:contracts:coverage-result:v1"),
    ])  # fmt: skip
    error = rejected(catalog, ["iso.draft", "iso.coverage"])
    assert (error.rule, error.code) == ("R1", "disconnected")


def test_r1_rejects_skill_bloat_above_the_configured_bound():
    catalog = team_catalog()
    with pytest.raises(LoadRejected) as info:
        check_team(agent(), catalog, settings=LoaderSettings(2), entitled=allow_all)
    assert (info.value.rule, info.value.code) == ("R1", "skill_bloat")


def test_r1_rejects_untyped_input_or_output():
    catalog = SkillCatalog([skill("iso.blank", inputs_schema="  ")])
    assert rejected(catalog, ["iso.blank"]).code == "untyped_io"


def test_loader_bound_comes_from_defaults():
    assert LoaderSettings.from_defaults() == LoaderSettings(7)


# --- R2: الحاجة وعدم التكرار (DS-03.R016) ---


def test_r2_rejects_two_skills_with_the_same_role():
    twin = skill("excellence.benchmark_v2", stage="review", inputs_schema=ISSUES,
                 outputs_schema=BENCH)  # fmt: skip
    base = [SkillManifest.from_document(d) for d in team_docs()]
    with pytest.raises(LoadRejected) as info:  # الكتالوج نفسه يرفض فلا إقلاع
        SkillCatalog([*base, twin])
    assert (info.value.rule, info.value.code) == ("R2", "duplicate_role")
    loose = {s.id: s for s in [*base, twin]}  # والمحمّل يرفض لو مُرر الفريق مباشرة
    error = rejected(loose, [*TEAM, twin.id])
    assert (error.rule, error.code) == ("R2", "duplicate_role")


def test_r2_rejects_a_deterministic_skill_without_engine():
    with pytest.raises(LoadRejected) as info:  # العقد يرفضها أولاً
        skill("iso.draft", engine_ref=None)
    assert info.value.code == "contract"
    loose = dataclasses.replace(skill("iso.draft"), engine_ref=None)  # والمحمّل دفاعاً ثانياً
    error = rejected({"iso.draft": loose}, ["iso.draft"])
    assert (error.rule, error.code) == ("R2", "no_engine")


def test_r2_rejects_a_drafting_skill_with_tools():
    catalog = SkillCatalog([skill("iso.draft", kind="llm_assisted", allowed_tools=["web"])])
    assert (rejected(catalog, ["iso.draft"]).rule, rejected(catalog, ["iso.draft"]).code) == (
        "R2", "llm_tools")  # fmt: skip


def test_r2_rejects_a_drafting_skill_without_human_approval():
    unsafe = dataclasses.replace(skill("iso.draft", kind="llm_assisted"),
                                 requires_human_approval=False)  # fmt: skip
    error = rejected({"iso.draft": unsafe}, ["iso.draft"])
    assert (error.rule, error.code) == ("R2", "no_human_approval")


def test_unlisted_tool_is_rejected():
    catalog = SkillCatalog([skill("iso.draft", allowed_tools=["erp.read"])])
    assert rejected(catalog, ["iso.draft"]).code == "tool_not_listed"
    ok = check_team(agent(["iso.draft"]), catalog, settings=SETTINGS, entitled=allow_all,
                    tools=frozenset({"erp.read"}))  # fmt: skip
    assert ok.skills[0].allowed_tools == ("erp.read",)


# --- R3: التفعيل المرحلي (DS-03.R017) ---


def test_r3_rejects_consuming_an_output_of_a_later_stage():
    docs = team_docs()
    docs[0]["stage"] = "improve"  # القضايا في "حسّن" والمقارنة في "راجع" تستهلكها
    catalog = SkillCatalog([SkillManifest.from_document(d) for d in docs])
    error = rejected(catalog)
    assert (error.rule, error.code, error.skill) == ("R3", "stage_order", "excellence.benchmark")


def test_r3_rejects_activation_outside_the_stage():
    team = load(team_catalog())
    for skill_id, stage in [("excellence.core_issues", "execute"), ("iso.other", "think")]:
        with pytest.raises(LoadRejected) as info:
            team.activate(skill_id, stage)
        assert (info.value.rule, info.value.code) == ("R3", "out_of_stage")
    with pytest.raises(LoadRejected) as info:
        team.resolve_stage("dream")
    assert info.value.code == "unknown_stage"


# --- النضج والاستحقاق والنطاق ---


def test_agent_autonomy_above_its_maturity_is_rejected():
    error = rejected(team_catalog(), autonomy_level="L1")
    assert (error.rule, error.code) == ("maturity", "autonomy_above_maturity")


def test_skill_autonomy_is_capped_by_agent_maturity_not_rejected():
    """Q-161: سقف المهارة ونضج الوكيل كلاهما حد أعلى؛ لا رفض."""
    catalog = SkillCatalog([skill("iso.draft", autonomy_max="L2")])
    assert load(catalog, ["iso.draft"]).effective_autonomy("iso.draft") == "L0"
    at = lambda m, a: load(catalog, ["iso.draft"], maturity_level=m, autonomy_level=a).autonomy  # noqa: E731
    assert at("L1", "L1") == {"iso.draft": "L1"}
    assert at("L3", "L3") == {"iso.draft": "L2"}


@pytest.mark.parametrize(
    ("autonomy_max", "maturity", "autonomy", "effective"),
    [("L4", "L4", "L1", "L1"), ("L2", "L4", "L3", "L2"), ("L4", "L1", "L1", "L1"),
     ("L3", "L3", "L0", "L0"), ("L1", "L2", "L2", "L1"), ("L4", "L4", "L4", "L4")],
)  # fmt: skip
def test_effective_autonomy_is_the_minimum_of_the_three(
    autonomy_max, maturity, autonomy, effective
):
    """Q-211: الفعلية = min(autonomy_max، النضج، autonomy_level): الوكيل لا يعمل فوق استقلاليته
    المعلنة وإن سمح نضجه وسقف المهارة."""
    catalog = SkillCatalog([skill("iso.draft", autonomy_max=autonomy_max)])
    team = load(catalog, ["iso.draft"], maturity_level=maturity, autonomy_level=autonomy)
    assert team.effective_autonomy("iso.draft") == effective


def test_unentitled_capability_is_rejected_with_the_upgrade_tier():
    def entitled(name):
        return Decision(False, "outside_tier", "gov") if name == "excellence.draft" else \
            Decision(True, "allowed")  # fmt: skip

    error = rejected(team_catalog(), entitled=entitled)
    assert (error.rule, error.code, error.upgrade_tier) == ("entitlement", "outside_tier", "gov")


@pytest.mark.parametrize("over", [{"lens": "front_office"}, {"perimeter": "dmz"}])
def test_front_office_agent_is_a_later_release(over):
    assert rejected(team_catalog(), **over).code == "later_release"


def test_front_office_skill_is_a_later_release():
    catalog = SkillCatalog([skill("iso.draft", lens="front_office")])
    assert (rejected(catalog, ["iso.draft"]).rule, rejected(catalog, ["iso.draft"]).code) == (
        "scope", "later_release")  # fmt: skip


def test_unknown_skill_is_rejected():
    assert rejected(team_catalog(), ["excellence.ghost"]).code == "unknown_skill"


# --- الكتالوج والـ Manifest ---


def test_manifest_must_match_its_contract():
    with pytest.raises(LoadRejected) as info:
        SkillManifest.from_document(manifest_doc("iso.draft", stage="dream"))
    assert (info.value.rule, info.value.code, info.value.skill) == ("manifest", "contract",
                                                                    "iso.draft")  # fmt: skip
    with pytest.raises(LoadRejected):
        SkillManifest.from_document(["not", "a", "mapping"])  # type: ignore[arg-type]


def test_drafting_skill_without_approval_fails_the_contract_first():
    with pytest.raises(LoadRejected) as info:
        skill("iso.draft", kind="llm_assisted", requires_human_approval=False)
    assert info.value.code == "contract"


def test_manifest_pack_must_prefix_its_id():
    with pytest.raises(LoadRejected) as info:
        skill("iso.draft", pack="bpr")
    assert info.value.code == "pack_mismatch"


def test_catalog_loads_from_a_directory(tmp_path):
    catalog = SkillCatalog.load(write_catalog(tmp_path / "skills", team_docs()))
    assert list(catalog) == sorted(TEAM) and len(catalog) == 3
    assert catalog["excellence.benchmark"].stage == "review"


def test_shipped_skills_directory_loads():
    assert isinstance(SkillCatalog.load(SKILLS_DIR), SkillCatalog)


def test_catalog_rejects_duplicate_ids_keys_and_unreadable_files(tmp_path):
    with pytest.raises(LoadRejected) as info:
        SkillCatalog([skill("iso.draft"), skill("iso.draft")])
    assert info.value.code == "duplicate_skill"
    dup = tmp_path / "dup.json"
    dup.write_text('{"id": "iso.a", "id": "iso.b"}', encoding="utf-8")
    with pytest.raises(LoadRejected) as info:
        read_manifest(dup)
    assert info.value.code == "duplicate_key"
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff{")
    with pytest.raises(LoadRejected) as info:
        read_manifest(bad)
    assert info.value.code == "unreadable"
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(manifest_doc("iso.x"))[:-1], encoding="utf-8")
    with pytest.raises(LoadRejected):
        read_manifest(broken)


def test_boundary_types_are_platform_contracts_by_urn_or_path():
    assert boundary_contract(EVIDENCE) == "evidence-item"
    path = "docs\\architecture\\03-data-contracts\\draft-section.schema.json"
    assert boundary_contract(path) == "draft-section"
    assert type_key(path) == type_key(DRAFT) == "contract:draft-section"
    assert boundary_contract("urn:mansati:contracts:nothing-here:v1") is None
    assert boundary_contract(ISSUES) is None and type_key(f" {ISSUES} ") == ISSUES


def test_rejection_message_names_the_rule_and_skill():
    error = LoadRejected("R1", "orphan_input", "مدخل يتيم", skill="iso.x")
    assert str(error) == "[R1:orphan_input] مدخل يتيم (iso.x)"
    assert str(LoadRejected("R3", "unknown_stage", "مرحلة")) == "[R3:unknown_stage] مرحلة"

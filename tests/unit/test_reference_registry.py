"""T-119: سجل المراجع مطابق للخريطة، وكل مرجع لغرضه وإطاره وحدهما، والطبعة الملغاة بتحذير، والاختصاص
غير المحدد بلا مخالفة (C3؛ DS-06.R002، DS-06.R004، DS-03.R007؛ Q-302)."""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal

import pytest

from app.framework import registry as reg
from app.framework.model import Draft, EvidenceRequirement, Node, WeightSource
from app.framework.registry import Grant, ReferenceRefused, RegistryInvalid, Verified
from app.framework.registry_rules import map_issues, rule_issue, weight_issues
from app.identity.tenant_settings import JURISDICTIONS
from scripts.ci import framework_packs as ci
from tests.proposed_map import proposed
from tests.unit.test_framework_packs import INITIATIVES, codes, edit, tree  # noqa: F401

R = reg.default_registry()
DOC = json.loads(reg.REGISTRY_FILE.read_text(encoding="utf-8"))
COLLAB = WeightSource("adaep-collab-2026", "2026-09-21", 12)
GEM = WeightSource("gem-2.1", "Third edition", 1)
KPI = [Grant("kpi-fabric", frozenset({"benchmarking"}))]


def refused(code, fn, *args, **kwargs):
    with pytest.raises(ReferenceRefused) as info:
        fn(*args, **kwargs)
    assert info.value.code == code and re.search("[\u0600-\u06ff]", info.value.message)


def changed(target, /, **fields):
    rows = [r | (fields if r["reference_id"] == target else {}) for r in DOC["references"]]
    return reg.parse(DOC | {"references": rows})


def weighed(source, weight="100"):
    return Draft("إطار", (Node("1", "بند", "criterion", weight=Decimal(weight),
                               weight_source=source),))  # fmt: skip


# --- السجل والخريطة ---


def test_registry_and_map_list_the_same_references():
    text = proposed((ci.ROOT / ci.REFERENCE_MAP).read_text(encoding="utf-8"))
    assert proposed(text) == text  # بلا أثر بعد الضم
    assert map_issues(R, text) == []
    assert R.rows["mbr-2026"].publishability == "restricted"
    for row in R.rows.values():
        doc = row.document(date(2026, 12, 22))
        assert doc["publisher_ar"] and doc["jurisdiction"] and doc["not_for_ar"]
        assert "source_url" in doc and "next_review_on" in doc


@pytest.mark.parametrize(
    ("old", "new", "code"),
    [
        ("| `kpi-racer` |", "| `kpi-other` |", {"registry_missing", "registry_extra"}),
        ("**مقيدة النشر**", "منشورة", {"publishability"}),
    ],
)
def test_a_mismatch_fails_the_ci_check(tree, capsys, old, new, code):  # noqa: F811
    path = tree / ci.REFERENCE_MAP
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    assert codes(ci.run(tree)[1]) == code
    assert ci.main(["--check"], root=tree) == 1


def test_a_reference_may_appear_in_several_map_tables(tree):  # noqa: F811
    path = tree / ci.REFERENCE_MAP
    path.write_text(path.read_text(encoding="utf-8") + "\n| `gem-2.1` | مسطرة | x |\n",
                    encoding="utf-8")  # fmt: skip
    assert ci.run(tree)[1] == []


def test_packs_must_cite_registered_references_editions_and_status(tree):  # noqa: F811
    edit(tree, "star-rating-template", "manifest.json",
         lambda d: d["references"][0].update(edition="Third edition, 2030"))  # fmt: skip
    edit(tree, "iso-9001", "manifest.json", lambda d: d.pop("edition_status"))
    edit(tree, "iso-9001-2026", "manifest.json",
         lambda d: d["references"].append({"reference_id": "nope", "edition": "1"}))  # fmt: skip
    found = codes(ci.run(tree)[1])
    assert {"edition_unregistered", "superseded_undeclared", "reference_unregistered"} <= found


def test_an_old_edition_in_a_pack_must_say_so(tree):  # noqa: F811
    path = tree / ci.REGISTRY_NAME
    doc = json.loads(path.read_text(encoding="utf-8"))
    row = next(r for r in doc["references"] if r["reference_id"] == "gsr-2022-ed2")
    row["superseded_editions"], row["edition"] = [row["edition"]], "Third edition, 2030"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert codes(ci.run(tree)[1]) == {"superseded_undeclared"}


@pytest.mark.parametrize(
    ("reference_id", "fields"),
    [
        ("kpi-racer", {"status": "superseded"}),
        ("kpi-racer", {"superseded_editions": ["2025"]}),
        ("kpi-racer", {"source_url": None}),
        ("kpi-racer", {"source_url": "http://example.org"}),
        ("kpi-racer", {"unknown": 1}),
        ("kpi-racer", {"provides": ["weight"]}),
        ("kpi-racer", {"reference_id": "kpi-fabric"}),
        ("iso-9001-2026", {"provides": ["weight"]}),
        ("iso-9001-2015", {"superseded_by": "nope"}),
        ("gem-2.1", {"frameworks": ["ADAEP-2026-V2"]}),
    ],
)
def test_a_bad_registry_loads_nothing(reference_id, fields):
    with pytest.raises(RegistryInvalid):
        changed(reference_id, **fields)


def test_an_unreadable_registry_loads_nothing(tmp_path):
    (tmp_path / "r.json").write_text("{", encoding="utf-8")
    for path in (tmp_path / "r.json", tmp_path / "missing.json"):
        with pytest.raises(RegistryInvalid):
            reg.read(path)
    for doc in ([], DOC | {"format_version": 2}, DOC | {"references": 3}):
        with pytest.raises(RegistryInvalid):
            reg.parse(doc)


# --- الاستشهاد والطبعات والمراجعة ---


def test_a_citation_names_the_guide_edition_page_and_link():
    got = reg.cite("kpi-racer", "368-369")
    assert (got["reference_id"], got["edition"], got["page"]) == ("kpi-racer", "2025", "368-369")
    assert got["source_url"].startswith("https://commission.europa.eu/") and got["warnings"] == []
    assert got == reg.cite("kpi-racer", "368-369")  # حتمي


def test_a_superseded_edition_or_reference_always_warns():
    assert reg.cite("kpi-racer")["edition"] == "2025"
    old = reg.cite("kpi-racer", 40, "2017")
    assert old["edition"] == "2017" and old["page"] == 40
    assert [w["code"] for w in old["warnings"]] == ["edition_superseded"]
    iso = reg.cite("iso-9001-2015")
    assert [w["code"] for w in iso["warnings"]] == ["reference_transitional"]
    assert "iso-9001-2026" in iso["warnings"][0]["message_ar"]


def test_unsupported_citations_are_refused():
    refused("reference_unknown", reg.cite, "nope")
    refused("edition_unknown", reg.cite, "kpi-racer", 1, "2030")
    refused("edition_not_established", reg.cite, "internal-award", 5)
    assert reg.cite("internal-award")["edition"] is None
    for page in (0, True, "x", "9-2", "1-2-3", "", -1):
        refused("page_invalid", reg.cite, "kpi-racer", page)


def test_review_falls_due_six_months_after_the_last_verification():
    row = R.rows["kpi-racer"]
    assert row.next_review_on == date(2027, 6, 22)
    assert not row.review_due(date(2027, 6, 21)) and row.review_due(date(2027, 6, 22))
    assert R.rows["mbr-2026"].review_due(date(2026, 12, 22))  # لم يُسجل تحقق
    assert reg.add_months(date(2026, 8, 31)) == date(2027, 2, 28)


def test_an_approved_edition_replaces_the_old_one_which_stays_with_a_warning():
    link = "https://example.org/racer-2027.pdf"
    later = R.with_verified([Verified("kpi-racer", date(2027, 6, 1), "2025", "2027", link),
                             Verified("kpi-fabric", date(2027, 6, 2), "2001"),
                             Verified("gone", date(2027, 6, 2))])  # fmt: skip
    now = reg.cite("kpi-racer", registry=later)
    assert (now["edition"], now["source_url"], now["warnings"]) == ("2027", link, [])
    old = reg.cite("kpi-racer", 368, "2025", registry=later)
    assert old["warnings"][0]["code"] == "edition_superseded"
    assert later.rows["kpi-fabric"].edition == "2001"
    assert later.rows["kpi-fabric"].last_verified_on == date(2027, 6, 2)
    assert R.rows["kpi-racer"].edition == "2025"  # السجل المنشور لا يتغير


def test_an_older_approval_never_moves_a_newer_registry_back():
    shipped = changed("kpi-racer", edition="2028", superseded_editions=["2017", "2025"])
    later = shipped.with_verified([Verified("kpi-racer", date(2027, 6, 1), "2025", "2027")])
    row = later.rows["kpi-racer"]
    assert (row.edition, row.last_verified_on) == ("2028", date(2026, 12, 22))
    assert reg.cite("kpi-racer", 1, "2027", registry=later)["warnings"]
    same = shipped.with_verified([Verified("kpi-racer", date(2027, 6, 1), "2017", "2025")])
    assert same.rows["kpi-racer"] == shipped.rows["kpi-racer"]


# --- مرجع لغرض ---


def test_only_a_granted_reference_for_a_granted_purpose_is_given():
    got = reg.resolve(KPI, "kpi-fabric", "benchmarking", page=22)
    assert (got["purpose"], got["page"], got["edition"]) == ("benchmarking", 22, "2001")
    refused("reference_not_allowed", reg.resolve, KPI, "gem-2.1", "award_assessment")
    refused("purpose_not_allowed", reg.resolve, KPI, "kpi-fabric", "kpi_quality")
    refused("purpose_unknown", reg.resolve, KPI, "kpi-fabric", "x")
    refused("reference_unknown", reg.resolve, KPI, "nope", "benchmarking")
    for nothing in (None, []):
        refused("reference_not_allowed", reg.resolve, nothing, "kpi-fabric", "benchmarking")
    wide = [Grant("kpi-fabric", frozenset(reg.PURPOSES))]  # منحة أوسع من السجل لا توسعه
    refused("purpose_not_allowed", reg.resolve, wide, "kpi-fabric", "award_assessment")


def test_grants_outside_the_registry_are_reported():
    assert reg.grant_issues(KPI) == []
    bad = [Grant("nope", frozenset({"context"})), Grant("kpi-fabric", frozenset({"context"})),
           Grant("kpi-fabric", frozenset())]  # fmt: skip
    assert len(reg.grant_issues(bad)) == 4


def test_award_design_needs_a_source_page_and_a_rationale_and_stays_a_draft():
    grants = [Grant("gem-2.1", frozenset({"internal_award_design"}))]
    why = "التعليل المكتوب لاختيار هذا الوزن لجائزة الجهة"
    made = reg.design_draft(grants, "gem-2.1", 12, why)
    assert made.status == "draft" and made.citation["page"] == 12
    refused("source_page_required", reg.design_draft, grants, "gem-2.1", None, why)
    refused("rationale_required", reg.design_draft, grants, "gem-2.1", 12, "لأنه")
    explain = [Grant("gem-2.1", frozenset({"influence_explanation"}))]
    refused("purpose_not_allowed", reg.design_draft, explain, "gem-2.1", 12, why)


# --- لا خلط ---


def test_a_weight_is_accepted_only_in_its_own_framework():
    assert weight_issues("ADGCI-2026-SI", "award", weighed(COLLAB)) == []
    assert weight_issues("GEM-2.1", "award", weighed(GEM)) == []
    for code, kind, source, want in (
        ("ADAEP-2026-V2", "award", COLLAB, "reference_mixed"),
        ("ADGCI-2026-SI", "award", GEM, "reference_mixed"),
        ("MY-AWARD", "internal_award", GEM, "reference_mixed"),
        ("ADAEP-2026-V2", "award", WeightSource("adaep-model-2026-v2", "Version 2, 2026", 25),
         "rule_not_published"),
        ("ISO-9001-2026", "iso_standard", WeightSource("iso-9001-2026", "ISO 9001:2026", 1),
         "rule_not_published"),
        ("ADGCI-2026-SI", "award", WeightSource("adaep-collab-2026", "2030", 1),
         "edition_unregistered"),
        ("ADGCI-2026-SI", "award", WeightSource("nope", "1", 1), "reference_unregistered"),
    ):  # fmt: skip
        [issue] = weight_issues(code, kind, weighed(source))
        assert issue.code == want, (code, source)


def test_an_unpublished_weight_stays_empty_and_a_tenant_weight_is_allowed_elsewhere():
    [issue] = weight_issues("ADAEP-2026-V2", "award", weighed(None))
    assert issue.code == "weight_unpublished"
    evidence = (EvidenceRequirement("وثيقة", Decimal(100)),)
    hidden = Draft("إطار", (Node("1", "بند", "criterion", weight=None, evidence=evidence),))
    assert [i.code for i in weight_issues("ADAEP-2026-V2", "award", hidden)] == [issue.code]
    assert weight_issues("ADAEP-2026-V2", "custom", weighed(None)) != []  # تغيير النوع لا يفلت
    assert weight_issues("MY-AWARD", "internal_award", weighed(None)) == []
    mine = WeightSource("internal-award", "دليلنا 2026", 3)
    assert weight_issues("MY-AWARD", "internal_award", weighed(mine)) == []


@pytest.mark.parametrize("rule", ["caps", "bands", "stars", "levels", "formula"])
def test_a_scale_or_cap_from_another_guide_is_refused(rule):
    code, _ = rule_issue(rule, "gsr-2022-ed2", "Second edition, 2022", "ADAEP-2026-V2", "award")
    assert code == "reference_mixed"


def test_a_pack_that_borrows_another_guides_ruler_fails_ci(tree):  # noqa: F811
    def borrow(doc):
        doc["references"].append({"reference_id": "adaep-model-2026-v2",
                                  "edition": "Version 2, 2026"})  # fmt: skip
        doc["rule_sources"][0].update(reference_id="adaep-model-2026-v2",
                                      edition="Version 2, 2026", page=25)  # fmt: skip

    edit(tree, INITIATIVES, "manifest.json", borrow)
    assert "reference_mixed" in codes(ci.run(tree)[1])


# --- الاختصاص ---


@pytest.mark.parametrize(
    ("reference_id", "entity", "status", "violation"),
    [
        ("ae-data-sharing-policy-2026", "uae_federal", "applies", True),
        ("ae-data-sharing-policy-2026", "abu_dhabi", "practice_only", False),
        ("ae-data-sharing-policy-2026", None, "not_determined", False),
        ("gem-2.1", "dubai", "practice_only", False),
        ("gem-2.1", None, "not_determined", False),
        ("adaep-model-2026-v2", "abu_dhabi", "applies", True),
        ("adaep-model-2026-v2", "uae_federal", "practice_only", False),
        ("adaep-model-2026-v2", None, "not_determined", True),
        ("dgep-2025-ed2", "abu_dhabi", "practice_only", False),
        ("internal-award", "dubai", "applies", True),
        ("iso-9001-2026", None, "applies", True),
        ("kpi-racer", None, "practice_only", False),
        ("ae-services-design", "uae_federal", "practice_only", False),
    ],
)
def test_no_violation_outside_the_jurisdiction_or_from_guidance(
    reference_id, entity, status, violation
):
    got = reg.applicability(R.rows[reference_id], entity)
    assert (got.status, got.violation) == (status, violation)
    if status == "not_determined":
        assert "غير محدد" in got.message_ar
        assert ("لا تُسجل مخالفة" in got.message_ar) != violation


def test_the_tenant_setting_and_the_registry_name_the_same_jurisdictions():
    assert set(JURISDICTIONS) == set(reg.JURISDICTION_AR)
    assert reg.entity_document(None) == {"code": None, "label_ar": "غير محدد"}


def test_an_unknown_jurisdiction_is_an_error_not_a_guess():
    with pytest.raises(ValueError, match="اختصاص"):
        reg.applicability(R.rows["gem-2.1"], "mars")


# --- T-120: وثيقة لكل صف، وما يبحث فيه إنسان ---

UNDATED = "غير مؤرخة، نسخة 2026-12"


def test_each_row_is_one_document_and_the_undated_say_so():
    gone = {"ae-digital-policies-2021", "ae-data-policies-2026"}
    assert not gone & set(R.rows)
    undated = {i for i, r in R.rows.items() if r.edition == UNDATED}
    assert undated == {"ae-services-code", "zgb-platform-guide", "gsr-impact-uae",
                       "gsr-application-uae", "zgb-messages"}  # fmt: skip
    assert {i for i, r in R.rows.items() if r.edition is None} == {"internal-award"}
    for i in ("gsr-impact-uae", "gsr-application-uae", "zgb-messages"):
        assert R.rows[i].purposes == ("context",) and R.rows[i].publishability == "copyright"
    assert reg.cite("ae-services-code", 5)["edition"] == UNDATED


def readable(governing=frozenset(), code=None, named=None):
    return {g.reference_id: g.purposes for g in reg.readable(R, governing, code, named)}


def test_a_person_reads_unlinked_guides_for_their_purposes_and_award_guides_with_their_framework():
    alone = readable()
    for i, row in R.rows.items():
        if row.scope == "general" or (
            not row.frameworks and i not in ("mbr-2026", "internal-award")
        ):
            assert alone[i] == set(row.purposes), i
        else:
            assert i not in alone, i
    gem = readable({"gem-2.1"}, "GEM-2.1")
    assert gem["mbr-2026"] == {"award_assessment"} and "award_assessment" in gem["gem-2.1"]
    other = readable({"adaep-model-2026-v2"}, "ADAEP-2026-V2")
    assert "mbr-2026" not in other and "dgep-2025-ed2" not in other
    assert other["gem-2.1"] == {"influence_explanation"}
    assert other["zgb-award-2025"] == {"zero_bureaucracy"}


def test_a_guide_named_without_a_framework_is_read_for_its_own_purposes():
    """T-120-cont: لا إطار لـ GEM ودبي بعد، فمن سمّى الدليل قرأه، ولا يفتح ذلك غيره."""
    alone = readable()
    for i, row in R.rows.items():
        named = readable(named=i)
        if row.jurisdiction == "tenant" or row.read_with:
            assert named == alone, i
        else:
            assert named == alone | {i: set(row.purposes)}, i
    assert "award_assessment" in readable(named="gem-2.1")["gem-2.1"]
    assert "award_assessment" in readable(named="dgep-2025-ed2")["dgep-2025-ed2"]
    assert readable(named="ghost") == alone
    other = {"adaep-model-2026-v2"}, "ADAEP-2026-V2"
    assert readable(*other, named="gem-2.1") == readable(*other)  # مع إطار: كما كان


def test_read_with_names_a_registered_framework():
    with pytest.raises(reg.RegistryInvalid):
        changed("mbr-2026", read_with=["GHOST"])

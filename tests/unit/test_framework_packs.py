"""T-105: الحزم المرجعية كبيانات تمر بمحرك T-104 بلا كود لكل إطار، والأنطولوجيا المغلقة (G-23)،
وفحص CI ``framework_packs`` بالمحرك والعقود والأوزان وبوابة النص وبصمات المصادر (C3؛ DS-06.R002،
DS-06.R003، DS-06.R005، DS-06.R006، DS-03.R020)."""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from app.framework import packs
from app.framework.rubric import Attribute, Dimension, Rubric, check_rubric
from app.framework.service import FrameworkSettings, valid_packs
from app.shared.contracts import ContractError, load_schema, validate
from scripts.ci import framework_packs as ci
from tests.proposed_contracts import (  # noqa: F401
    framework_packs_cont,
    sourced_weights,
    without_sourced_weights,
)
from tests.proposed_map import proposed

ROOT = Path(__file__).resolve().parents[2]
DEPTH = FrameworkSettings.from_defaults().max_depth
ALL = packs.load_all(DEPTH)
INITIATIVES = "adaep-collaborative-initiatives-2026"


def draft(pack_id, index=0):
    return ALL[pack_id].frameworks[index].parsed.draft


def weights(d, parent):
    return [n.weight for n in d.nodes if n.parent_code == parent]


@pytest.fixture
def tree(tmp_path):
    """نسخة من الحزم ومصادرها في جذر مؤقت، للعبث بها دون لمس المستودع."""
    shutil.copytree(ROOT / ci.PACKS, tmp_path / ci.PACKS)
    shutil.copytree(ROOT / "docs/inputs/g1/adaep", tmp_path / "docs/inputs/g1/adaep")
    stars = "docs/inputs/g1/services/global-star-rating-2022-ed2-ar.pdf"
    (tmp_path / stars).parent.mkdir(parents=True)
    (tmp_path / ci.REGISTRY_NAME).parent.mkdir(parents=True)
    for name in (stars, ci.REFERENCE_MAP, ci.REGISTRY_NAME):
        shutil.copyfile(ROOT / name, tmp_path / name)
    chart = tmp_path / ci.REFERENCE_MAP
    chart.write_text(proposed(chart.read_text(encoding="utf-8")), encoding="utf-8")
    return tmp_path


def edit(root, pack_id, name, change):
    path = root / ci.PACKS / pack_id / name
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def codes(issues):
    return {i.code for i in issues}


def test_committed_packs_pass_the_check(tree, capsys):  # noqa: F811
    """بخريطة T-120 المقترحة؛ والفحص على المستودع نفسه في CI."""
    assert ci.main(["--check"], root=tree) == 0
    assert ci.main([], root=tree) == 0
    assert "adaep-model-2026-v2 2.0.0" in capsys.readouterr().out
    assert set(ALL) == {
        "adaep-model-2026-v2",
        "adaep-collaborative-initiatives-2026",
        "iso-9001",
        "iso-9001-2026",
        "internal-award-template",
        "star-rating-template",
        "global-star-rating-2022",
        "domain-ontology",
    }
    assert set(valid_packs(DEPTH)) == set(ALL)


def test_only_the_pack_with_published_weights_has_any_and_each_has_a_page():
    for pack in ALL.values():
        published = pack.pack_id == INITIATIVES
        for _, _, d in packs.drafts(pack):
            assert all((n.weight is not None) == published for n in d.nodes), pack.pack_id
            assert all(n.weight is None or n.weight_source.page > 0 for n in d.nodes)
            for parent in {None, *(n.code for n in d.nodes)}:
                found = weights(d, parent)
                assert not published or not found or sum(found) == Decimal(100), parent


def test_initiative_weight_pages_follow_the_scorecards():
    pages = {
        "ADGCI-2026-SI": {"A": 12, "B": 12, "C": 13},
        "ADGCI-2026-DAI": {"A": 14, "B": 14, "C": 15, "D": 16},
        "ADGCI-2026-CF": {"A": 17, "B": 17, "C": 18, "D": 19},
    }
    for code, _, d in packs.drafts(ALL[INITIATIVES]):
        for n in d.nodes:
            source = n.weight_source
            assert (source.reference_id, source.edition) == ("adaep-collab-2026", "2026-09-21")
            assert source.page == pages[code][n.code[0]], (code, n.code)


def test_adaep_structure_11_1_1_and_caps():
    d = draft("adaep-model-2026-v2")
    kinds = [n.kind for n in d.nodes]
    criteria = [n.code for n in d.nodes if n.kind == "criterion"]
    assert criteria == [f"1.{i}" for i in range(1, 12)]
    assert kinds.count("accelerator") == 1 and kinds.count("outcome") == 1
    areas = {n.code: n.parent_code for n in d.nodes if n.kind == "criterion"}
    assert sum(p == "VR" for p in areas.values()) == 5
    assert sum(p == "OE" for p in areas.values()) == 6
    titles = {n.code: (n.title_ar, n.title_en) for n in d.nodes}
    assert titles["2.1"] == ("التكيّف والابتكار", "Adaptability & Innovation")
    assert titles["3.1"] == ("الأداء المستدام", "Sustainable Performance")
    assert titles["VR"][0] == "تحقيق الرؤية" and titles["OE"][0] == "التميز التشغيلي"
    r = d.rubric
    assert [a.code for a in r.attributes] == list("ABCDEFGHI")
    assert {(c.by, c.capped) for c in r.caps} == {("A", "B"), ("A", "C")} | {
        ("D", x) for x in "EFGHI"}  # fmt: skip
    assert [(b.label_ar, b.low, b.high) for b in r.bands] == [
        ("لا يوجد", 0, 0),
        ("بعض", 1, 24),
        ("كثير", 25, 49),
        ("معظم", 50, 84),
        ("الكل", 85, 100),
    ]
    m = ALL["adaep-model-2026-v2"].manifest
    assert m["weights"]["owner_confirmation_required"] is True
    assert "dimensions" not in m["scorecard"]  # مكان واحد: بيانات الإطار (Q-272)
    assert [(x.label_ar, x.attributes) for x in r.dimensions] == [
        ("التخطيط", ("A", "B")), ("التنفيذ", ("C",)), ("التحقق", ("D", "E")),
        ("التحسين", ("F",)), ("النتائج", ("G", "H", "I"))]  # fmt: skip
    assert r.formula is None


def test_initiative_scorecard_weights():
    pack = ALL["adaep-collaborative-initiatives-2026"]
    got = {code: {n.code: n.weight for n in d.nodes} for code, _, d in packs.drafts(pack)}
    assert got["ADGCI-2026-SI"] == {
        "A": 30, "A.1": 35, "A.2": 40, "A.3": 25, "B": 50, "B.1": 45, "B.2": 55,
        "C": 20, "C.1": 40, "C.2": 30, "C.3": 30}  # fmt: skip
    for code in ("ADGCI-2026-DAI", "ADGCI-2026-CF"):
        assert {k: got[code][k] for k in "ABCD"} == {"A": 25, "B": 50, "C": 20, "D": 5}
        assert (got[code]["D.1"], got[code]["D.2"]) == (55, 45)
    levels = draft("adaep-collaborative-initiatives-2026").rubric.levels
    assert [lv.score for lv in levels] == [Decimal(x) / 2 for x in range(9)]
    assert levels[0].label_ar == levels[1].label_ar == "غير ناجحة"
    assert levels[-1].label_ar == "ناجحة بدرجة عالية"
    m = pack.manifest
    assert m["eligibility"]["min_partner_entities"] == 2
    assert m["eligibility"]["completed_between"] == {"from": "2024-01-01", "to": "2026-09-30"}
    for i, fw in enumerate(m["frameworks"]):
        assert set(fw["scoring"]) == {"printed"}  # النص المطبوع إسناد، والمعادلة في بيانات الإطار
        assert draft("adaep-collaborative-initiatives-2026", i).rubric.formula.as_dict() == {
            "kind": "weighted_sum", "multiplier": "100", "divisor": "4", "scale_min": "0",
            "scale_max": "4", "step": "0.5"}  # fmt: skip


def test_iso_has_titles_only_and_templates_are_placeholders():
    d = draft("iso-9001")
    assert [n.code for n in d.nodes if n.kind == "criterion"] == [str(i) for i in range(4, 11)]
    assert all(n.clause_ref == n.code for n in d.nodes)
    assert {n.code for n in d.nodes if n.kind == "requirement"} >= {"7.1.5.1", "7.1.5.2"}
    old, new = ALL["iso-9001"].manifest, ALL["iso-9001-2026"].manifest
    assert old["edition_status"]["status"] == "transitional"
    assert old["edition_status"]["superseded_by"] == "iso-9001-2026"
    assert new["edition_status"] == {"status": "current"}
    assert new["arabic_titles"]["status"] == "[تحقق]"
    # نطاقات الدليل ص9: لا نجمة واحدة، والسبع نجوم بشروط إضافية لا تُقرأ من الدرجة
    assert [(s.stars, s.min_score) for s in draft("star-rating-template").rubric.stars] == [
        (2, 31), (3, 51), (4, 71), (5, 81), (6, 91)]  # fmt: skip
    assert draft("internal-award-template").rubric is None
    for pack_id in ("internal-award-template", "star-rating-template"):
        assert ALL[pack_id].manifest["weights"]["status"] == "template_placeholder"


def test_iso_2026_clauses_have_numbers_titles_pages_and_our_own_guidance():
    d, m = draft("iso-9001-2026"), ALL["iso-9001-2026"].manifest
    assert [n.code for n in d.nodes if n.kind == "criterion"] == [str(i) for i in range(4, 11)]
    assert {n.code for n in d.nodes} == set(m["clause_pages"]) and len(d.nodes) == 75
    assert all(n.clause_ref == n.code and not n.evidence for n in d.nodes)
    # إرشاد تطبيق قصير بصياغتنا لكل بند له متطلب، ولا شيء للبند الجامع (Q-311، CLAUDE.md §5)
    parents = {n.parent_code for n in d.nodes}
    assert all(bool(n.intent_ar) == (n.code not in parents) for n in d.nodes)
    assert all(40 < len(n.intent_ar) < 400 for n in d.nodes if n.intent_ar)
    assert "our own application guidance" in m["copyright"]
    codes_ = {n.code: n for n in d.nodes}
    assert codes_["6.1.3"].title_en == "Actions to address opportunities"
    assert m["clause_pages"]["10.2"] == 23 and codes_["10.2"].parent_code == "10"


def test_the_text_gate_reads_the_guidance_too(tree, capsys):
    def boast(doc):
        doc["sheets"]["nodes"][1]["intent_ar"] = "سجل بلا تقييم للفاعلية"

    edit(tree, "iso-9001-2026", "framework.json", boast)
    assert ci.main(["--check"], root=tree) == 1
    assert "intent_ar" in capsys.readouterr().out


@pytest.mark.parametrize("contracts", ["sourced_weights", "without_sourced_weights"])
def test_packs_pass_before_and_after_the_proposed_contracts(request, contracts, tree):
    request.getfixturevalue(contracts)
    assert ci.main(["--check"], root=tree) == 0


def test_a_weight_without_source_and_page_fails(tree, capsys):
    def unsourced(doc):
        for key in ("weight_reference", "weight_edition", "weight_page"):
            doc["sheets"]["nodes"][0].pop(key)

    def no_page(doc):
        doc["sheets"]["nodes"][0].pop("weight_page")

    edit(tree, INITIATIVES, "strategic-impact.json", unsourced)
    edit(tree, INITIATIVES, "digital-ai.json", no_page)
    _, issues = ci.run(tree)
    assert {"weight_source_missing", "weight_source_incomplete"} <= codes(issues)
    assert ci.main(["--check"], root=tree) == 1
    assert "بلا مرجع وصفحة" in capsys.readouterr().out


def test_an_iso_weight_fails_even_with_a_source(tree):
    def weigh(doc):
        for n in doc["sheets"]["nodes"]:
            if n["parent_code"] is None:
                n.update(weight="100" if n["code"] == "4" else "0", weight_page="5")
                n.update(weight_reference="iso-9001-2026", weight_edition="ISO 9001:2026")

    edit(tree, "iso-9001-2026", "framework.json", weigh)
    _, issues = ci.run(tree)
    assert {"iso_weight", "weights_status"} <= codes(issues)


def test_weights_in_an_unpublished_pack_and_unknown_references_fail(tree):
    def one(doc):
        doc["sheets"]["nodes"] = [{**doc["sheets"]["nodes"][0], "weight": "100", "weight_page": 1,
                                   "weight_reference": "x-1", "weight_edition": "1"}]  # fmt: skip

    def evidence(doc):
        doc["sheets"]["evidence"] = [
            {"node_code": "A", "description_ar": "وثيقة", "weight": "100"}]  # fmt: skip

    edit(tree, "domain-ontology", "framework.json", one)
    edit(tree, "domain-ontology", "manifest.json",
         lambda doc: doc["weights"].update(rule="equal_siblings"))  # fmt: skip
    edit(tree, INITIATIVES, "strategic-impact.json", evidence)
    extra = {"reference_id": "nope", "edition": "1"}
    edit(tree, "star-rating-template", "manifest.json",
         lambda doc: doc["references"].append(extra))  # fmt: skip
    _, issues = ci.run(tree)
    assert {"weights_status", "weight_reference_unknown", "weights_rule", "weight_source_missing",
            "reference_unknown"} <= codes(issues)  # fmt: skip


def test_every_scoring_rule_needs_a_page_or_an_open_statement(tree):
    def change(doc):
        caps = doc["rule_sources"][0]
        doc["rule_sources"] = [{**caps, "page": 0}, {**caps, "rule": "stars"}, caps]

    edit(tree, "adaep-model-2026-v2", "manifest.json", change)
    _, issues = ci.run(tree)
    assert codes(issues) == {"rule_source_invalid", "rule_source_missing", "rule_source_unused",
                             "rule_source_repeated", "rule_not_published",
                             "manifest_contract"}  # fmt: skip

    def openly(doc):
        doc["rule_sources"] = [
            {"framework": "ADAEP-2026-V2", "rule": r, "status": "not_published"}
            for r in ("caps", "bands")
        ]

    edit(tree, "adaep-model-2026-v2", "manifest.json", openly)
    assert ci.run(tree)[1] == []


def test_ontology_rejects_unknown_kind(tree):
    def bad(doc):
        doc["sheets"]["nodes"][1]["kind"] = "theme"

    edit(tree, "iso-9001", "framework.json", bad)
    _, issues = ci.run(tree)
    assert "unknown_kind" in codes(issues)
    assert ci.main(["--check"], root=tree) == 1


def test_ontology_rejects_kind_known_to_engine_but_not_closed(tree):
    def narrow(doc):
        doc["ontology"]["node_kinds"] = [k for k in doc["ontology"]["node_kinds"]
                                         if k["id"] != "accelerator"]  # fmt: skip

    edit(tree, "domain-ontology", "manifest.json", narrow)
    _, issues = ci.run(tree)
    assert [i.sheet for i in issues if i.code == "unknown_kind"] == [
        "adaep-model-2026-v2/framework.json: nodes"
    ]


def test_ontology_cannot_widen_beyond_the_engine(tree):
    def widen(doc):
        doc["ontology"]["node_kinds"].append({"id": "theme", "label_ar": "موضوع"})
        doc["ontology"]["framework_types"].append({"id": "kpi", "label_ar": "مؤشر"})
        doc["ontology"]["node_tags"]["stage"]["EX.1"] = "dream"

    edit(tree, "domain-ontology", "manifest.json", widen)
    _, issues = ci.run(tree)
    assert {"kind_outside_engine", "type_outside_engine", "unknown_tag"} <= codes(issues)


def test_drift_check_fails_on_tampered_hash(tree, capsys):
    def tamper(doc):
        doc["sources"][0]["sha256"] = "0" * 64

    edit(tree, "adaep-model-2026-v2", "manifest.json", tamper)
    assert ci.main(["--check"], root=tree) == 1
    out = capsys.readouterr().out
    assert "بصمة المصدر docs/inputs/g1/adaep/adaep-model-2026-v2-ar.pdf لا تطابق" in out


def test_drift_check_fails_on_changed_or_missing_source(tree):
    pdf = tree / "docs/inputs/g1/adaep/adaep-model-2026-v2-en.pdf"
    pdf.write_bytes(pdf.read_bytes() + b"%")
    (tree / "docs/inputs/g1/adaep/adaep-collaborative-initiatives-2026-ar.pdf").unlink()

    def outside(doc):
        doc["sources"] = [{"path": "../secret.pdf", "sha256": "0", "language": "ar"}]

    edit(tree, "iso-9001", "manifest.json", outside)
    _, issues = ci.run(tree)
    assert [i.code for i in issues if i.code.startswith("source")] == [
        "source_missing",
        "source_sha256",
        "source_missing",
    ]


def test_text_gate_needs_a_listed_verbatim_exception(tree):
    def drop(doc):
        doc["verbatim_exceptions"] = doc["verbatim_exceptions"][1:]

    def stale(doc):
        doc["verbatim_exceptions"] = [{"text": "نص لا يحتاج استثناء", "reason": "x"}]

    edit(tree, "adaep-model-2026-v2", "manifest.json", drop)
    edit(tree, "iso-9001", "manifest.json", stale)
    _, issues = ci.run(tree)
    gate = [i for i in issues if i.code == "text_gate"]
    assert len(gate) == 1 and "attribute A" in gate[0].message
    assert [i.sheet for i in issues if i.code == "stale_exception"] == ["iso-9001/manifest.json"]


def test_weights_and_engine_errors_are_reported(tree):
    def unbalanced(doc):
        doc["sheets"]["nodes"][0]["weight"] = "31"

    edit(tree, "adaep-collaborative-initiatives-2026", "strategic-impact.json", unbalanced)
    _, issues = ci.run(tree)
    assert [(i.sheet, i.code) for i in issues] == [
        ("adaep-collaborative-initiatives-2026/strategic-impact.json: البنود", "weights_sum")
    ]
    assert "adaep-collaborative-initiatives-2026" not in valid_packs(DEPTH, tree / ci.PACKS)


def test_manifest_rules(tree):
    def broken(doc):
        doc.update(kind="mystery", market="eg", license_pack="gold", pack_id="other",
                   ontology_version="9", relations=["contains", "owns"])  # fmt: skip
        doc["weights"] = {"status": "unspecified_by_source"}
        doc["sources"] = [{"path": "x"}]
        doc["frameworks"][0]["code"] = "OTHER"

    def missing(doc):
        del doc["sources"]

    edit(tree, "iso-9001", "manifest.json", broken)
    edit(tree, "internal-award-template", "manifest.json", missing)
    _, issues = ci.run(tree)
    found = codes(issues)
    assert {"vocabulary", "pack_id", "version", "weights_confirmation", "unknown_relation",
            "source_field", "code_mismatch", "manifest_field"} <= found  # fmt: skip
    # بوابة النص بسوق الحزمة نفسها؛ سوق غير ae و sa لا يُفحص بسوق مفترض (T-109-cont2)
    assert [i.sheet for i in issues if i.code == "market"] == ["iso-9001/manifest.json"]


def test_relation_used_must_be_declared(tree):
    def undeclare(doc):
        doc["relations"] = ["contains"]

    edit(tree, "adaep-model-2026-v2", "manifest.json", undeclare)
    _, issues = ci.run(tree)
    assert [i.message for i in issues if i.code == "relation_undeclared"] == [
        "العلاقة caps مستعملة ولم يذكرها البيان"
    ]


def test_type_mismatch_and_no_framework(tree):
    edit(tree, "star-rating-template", "manifest.json",
         lambda doc: doc.update(framework_type="award"))  # fmt: skip
    edit(tree, "internal-award-template", "manifest.json", lambda doc: doc.update(frameworks=[]))
    _, issues = ci.run(tree)
    assert {"type_mismatch", "no_framework"} <= codes(issues)


def test_unreadable_pack_and_missing_ontology(tree):
    (tree / ci.PACKS / "iso-9001" / "framework.json").write_text("{", encoding="utf-8")
    with pytest.raises(packs.PackError):
        ci.run(tree)
    (tree / ci.PACKS / "iso-9001" / "framework.json").unlink()
    with pytest.raises(packs.PackError, match="غير موجود"):
        ci.run(tree)
    shutil.rmtree(tree / ci.PACKS / "iso-9001")
    (tree / ci.PACKS / "domain-ontology" / "manifest.json").write_text("[]", encoding="utf-8")
    with pytest.raises(packs.PackError, match="ليس كائناً"):
        ci.run(tree)
    shutil.rmtree(tree / ci.PACKS / "domain-ontology")
    _, issues = ci.run(tree)
    assert codes(issues) == {"ontology_missing"}


def test_ontology_section_is_required():
    pack = ALL["iso-9001"]
    with pytest.raises(packs.PackError, match="بلا قسم ontology"):
        packs.Ontology.of(pack)
    broken = packs.Pack("x", {"ontology": {"version": "1"}}, (), "")
    with pytest.raises(packs.PackError, match="لا يطابق"):
        packs.Ontology.of(broken)


def test_tables_keep_unknown_sheets_for_the_parser_to_ignore():
    found = packs.tables({"sheets": {"notes": [{"b": 1, "a": None}]}})
    assert found[0].name == "notes" and found[0].rows == (("a", "b"), ("", "1"))


def test_contract_docs_are_deterministic_and_valid():
    d = draft("star-rating-template")
    first = packs.contract_docs("TPL-STAR-RATING", "star_rating", d)
    assert first == packs.contract_docs("TPL-STAR-RATING", "star_rating", d)
    assert first[0]["star_scale"]["max_stars"] == 6
    assert packs.relations(draft("adaep-model-2026-v2")) == {"contains", "caps"}


# --- T-105-cont (Q-272): المعادلة والأبعاد بيانات، وعقد البيان ---


def test_packs_pass_with_the_proposed_contracts(framework_packs_cont, tree):  # noqa: F811
    assert load_schema("framework-criterion")["x-version"] == "1.5.0"
    assert ci.main(["--check"], root=tree) == 0


def test_manifest_contract_rejects_what_the_code_checks_miss(framework_packs_cont, tree):  # noqa: F811
    def extra(doc):
        doc["frameworks"][0]["scoring"]["expression"] = "100 * x / 4"  # معادلة نصية خارج البيانات

    edit(tree, INITIATIVES, "manifest.json", extra)
    edit(tree, "iso-9001", "manifest.json", lambda doc: doc.update(surprise=1))
    _, issues = ci.run(tree)
    assert [i.sheet for i in issues if i.code == "manifest_contract"] == [
        f"{INITIATIVES}/manifest.json", "iso-9001/manifest.json"]  # fmt: skip


def test_a_printed_formula_needs_formula_data(tree):
    edit(tree, INITIATIVES, "digital-ai.json", lambda doc: doc["sheets"].pop("formula"))
    _, issues = ci.run(tree)
    assert [(i.sheet, i.code) for i in issues] == [
        (f"{INITIATIVES}/manifest.json", "rule_source_unused"),
        (f"{INITIATIVES}/digital-ai.json", "formula_missing")]  # fmt: skip


def node_rubric_draft():
    d = draft(INITIATIVES)
    rubric = replace(d.rubric, attributes=(Attribute("x", "س"),),
                     dimensions=(Dimension("d", "ب", ("x",)),))  # fmt: skip
    return replace(d, nodes=(replace(d.nodes[0], rubric=rubric), *d.nodes[1:]))


def test_node_rubric_follows_the_loaded_contract():
    doc = packs.contract_docs("X", "award", node_rubric_draft())[0]
    validate("framework-criterion", doc)
    in_contract = (
        "formula" in (load_schema("framework-criterion")["properties"]["rubric"]["properties"])
    )
    assert ("formula" in doc["rubric"]) == ("dimensions" in doc["rubric"]) == in_contract


def test_node_rubric_carries_formula_and_dimensions_in_1_5_0(framework_packs_cont):  # noqa: F811
    doc = packs.contract_docs("X", "award", node_rubric_draft())[0]
    validate("framework-criterion", doc)
    assert doc["rubric"]["formula"]["divisor"] == "4"
    assert doc["rubric"]["dimensions"][0]["attributes"] == ["x"]
    doc["rubric"]["formula"]["expression"] = "1"
    with pytest.raises(ContractError):
        validate("framework-criterion", doc)


def sheets_issues(tree, **sheets):
    edit(tree, INITIATIVES, "strategic-impact.json", lambda doc: doc["sheets"].update(sheets))
    parsed = packs.load(tree / ci.PACKS / INITIATIVES, DEPTH).frameworks[0].parsed
    return codes(parsed.issues)


FORMULA = {"node_code": None, "kind": "weighted_sum", "multiplier": "100", "divisor": "4",
           "scale_min": "0", "scale_max": "4", "step": "0.5"}  # fmt: skip


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"divisor": "0"}, "formula_factor"),
        ({"multiplier": "0"}, "formula_factor"),
        ({"divisor": "3"}, "formula_range"),
        ({"scale_min": "4"}, "formula_scale"),
        ({"step": "0.3"}, "formula_step"),
        ({"step": "0"}, "formula_step"),
        ({"step": "1"}, "formula_level"),  # مستويات أنصاف الدرجات خارج المقياس
        ({"kind": "eval"}, "invalid_formula"),
        ({"divisor": None}, "required"),
    ],
)
def test_formula_rows_are_checked(tree, change, code):
    assert code in sheets_issues(tree, formula=[{**FORMULA, **change}])


def test_one_formula_per_rubric(tree):
    assert sheets_issues(tree, formula=[FORMULA, FORMULA]) == {"formula_rows"}


@pytest.mark.parametrize(
    ("attributes", "code"),
    [("x,q", "unknown_attribute"), ("x,x", "attribute_repeated"), ("x y", "invalid_fcodes")],
)
def test_dimension_rows_are_checked(tree, attributes, code):
    rows = [{"node_code": None, "code": "d", "label_ar": "بعد", "attributes": attributes}]
    labels = [{"node_code": None, "code": "x", "label_ar": "خاصية"}]
    assert sheets_issues(tree, attributes=labels, dimensions=rows) == {code}


def test_rubric_json_round_trip_and_stable_old_shape():
    rubric = node_rubric_draft().nodes[0].rubric
    assert Rubric.from_dict(rubric.as_dict()) == rubric and not rubric.empty
    assert not Rubric(formula=rubric.formula).empty
    plain = replace(rubric, dimensions=(), formula=None).as_dict()
    assert set(plain) == {"attributes", "bands", "caps", "stars", "levels"}
    empty = Rubric(dimensions=(Dimension("d", "ب", ()),))
    assert [i.code for i in check_rubric(empty, None, lambda p, i: (p, i))] == ["dimension_empty"]


@pytest.mark.parametrize("change", [{"kind": "eval"}, {"divisor": "NaN"}, {"divisor": "1e1"},
                                    {"step": "-1"}])  # fmt: skip
def test_formula_json_is_strict(change):
    with pytest.raises(ValueError, match="معادلة|المعادلة"):
        Rubric.from_dict({"formula": {**FORMULA, **change}})

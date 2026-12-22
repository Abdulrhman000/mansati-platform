"""البنود المرشحة وترتيب الفجوات بالوزن المنشور (T-108-cont2؛ DS-03.R026؛ Q-300، Q-301): مطابقة
حتمية مفسرة، والمربوط والمرفوض خارجها، والاقتراح موسوم في الفجوة، ولا وزن يُخترع."""

from __future__ import annotations

import random
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from app.framework.refs import NodeRef
from app.gap_engine.candidates import suggest
from app.gap_engine.documents import confirmed_places, suggestion_documents
from app.gap_engine.engine import GapDetect
from tests.engine_helpers import a2, compute, hashes
from tests.gap_samples import World


def node(code, title, *requirements, parent=None, intent=None):
    return NS(code=code, title_ar=title, intent_ar=intent, parent_code=parent,
              requirements=[NS(description_ar=r) for r in requirements])  # fmt: skip


def graph():
    """S1 ينفذ M1، و S2 ينفذ M1 و M2، و M3 بلا إجراء، و S9 في وحدة منحلة."""
    return NS(
        units={"U1": NS(status="active"), "U9": NS(status="inactive")},
        sops={"S1": NS(unit_code="U1", title_ar="إجراء معالجة الشكاوى"),
              "S2": NS(unit_code="U1", title_ar="أرشفة المراسلات"),
              "S9": NS(unit_code="U9", title_ar="معالجة الشكاوى")},
        steps={1: NS(sop_code="S1", mandate_code="M1", title_ar="استلام الشكوى"),
               2: NS(sop_code="S2", mandate_code="M1", title_ar="حفظ"),
               3: NS(sop_code="S2", mandate_code="M2", title_ar="فهرسة")},
        mandates={"M1": NS(unit_code="U1", text_ar="العناية بالجمهور"),
                  "M2": NS(unit_code="U1", text_ar="تنظيم الوثائق"),
                  "M3": NS(unit_code="U1", text_ar="تدريب الموظفين")},
    )  # fmt: skip


NODES = [
    node("1", "المحور"),
    node("1.1", "إدارة الشكاوى", "سجل معالجة الشكاوى", parent="1"),
    node("1.2", "تطوير القدرات", parent="1", intent="تدريب مستمر للموظفين"),
    node("1.10", "الحوكمة", parent="1"),
]


def test_a_suggestion_names_the_words_that_matched_and_the_rest_get_none():
    found = suggest(graph(), NODES, [], [], 3)
    assert set(found) == {"sop:S1", "mandate:M3"}  # S2 بلا كلمة مشتركة، و S9 وحدته منحلة
    [complaint] = found["sop:S1"]
    assert complaint["node_code"] == "1.1" and complaint["matched_links"] == []
    assert complaint["matched_terms"] == ["الشكاوي", "معالجه"]  # بعد تطبيع الكتابة
    assert [s["node_code"] for s in found["mandate:M3"]] == ["1.2"]


def test_arabic_spelling_variants_match():
    nodes = [node("1", "ادارة الشكاوي")]
    assert suggest(graph(), nodes, [], [], 3)["sop:S1"][0]["node_code"] == "1"


def test_a_confirmed_sibling_link_beats_words():
    found = suggest(graph(), NODES, [("sop:S1", "1.10")], [], 3)
    assert "sop:S1" not in found  # المربوط لا يُقترح له
    assert found["sop:S2"] == [
        {"node_code": "1.10", "matched_terms": [], "matched_links": ["sop:S1"]}
    ]


def test_a_link_to_a_node_outside_the_version_does_not_count_as_a_link():
    assert "sop:S1" in suggest(graph(), NODES, [("sop:S1", "9.9")], [], 3)


def test_a_rejected_pair_does_not_come_back():
    assert "sop:S1" not in suggest(graph(), NODES, [], [("sop:S1", "1.1")], 3)
    assert "sop:S1" in suggest(graph(), NODES, [], [("sop:S1", "1.2")], 3)


def test_a_word_for_the_kind_of_work_is_not_a_subject():
    nodes = [node("1", "إدارة المخاطر"), node("2", "الإجراءات التصحيحية")]
    g = graph()
    g.sops["S1"].title_ar = "إجراء إدارة الشراكات"
    assert "sop:S1" not in suggest(g, nodes, [], [], 3)


def test_words_common_to_many_nodes_and_wide_ties_suggest_nothing():
    same = [node(str(i), "معالجة الشكاوى") for i in range(1, 5)]
    assert "sop:S1" not in suggest(graph(), same, [], [], 3)
    assert [s["node_code"] for s in suggest(graph(), same[:3], [], [], 3)["sop:S1"]] == [
        "1", "2", "3"]  # fmt: skip
    # أربع كلمات مميزة، كل واحدة لبند: تعادل أوسع من الحد
    words = ["معالجة", "الشكاوى", "استلام", "الجمهور"]
    spread = [node(str(i), w) for i, w in enumerate(words)]
    assert "sop:S1" not in suggest(graph(), spread, [], [], 3)


def test_order_of_the_sources_does_not_change_the_suggestions():
    links = [("sop:S1", "1.10"), ("mandate:M3", "1.2")]
    first = suggest(graph(), NODES, links, [], 3)
    for seed in range(5):
        rng = random.Random(seed)  # noqa: S311 - ترتيب اختبار
        nodes, shuffled = rng.sample(NODES, len(NODES)), rng.sample(links, len(links))
        assert suggest(graph(), nodes, shuffled, [], 3) == first


# --- الاقتراح في محرك الفجوات ---


def world(**kpi):
    w = World().node("1.1").node("1.2")
    if kpi:
        w.kpi(0, "1.1", {"2023": "1", "2024": "2", "2025": "3"}, **kpi)
    w.practices = [{"practice": "sop:S1", "candidate_node_codes": ["1.1"], "suggestions": [
        {"node_code": "1.1", "matched_terms": ["الشكاوى"]}]}]  # fmt: skip
    return w


def detected(w, **changes):
    output, _ = compute(GapDetect(), {**w.inputs(), **changes})
    return output


def practice(output):
    return [g for g in output["gaps"] if g["type"] == "undocumented_practice"]


@pytest.mark.parametrize(("kpi", "severity"), [({"baseline": True}, "medium"), ({}, "high")])
def test_severity_follows_the_kpi_on_the_candidate_and_the_gap_stays(kpi, severity):
    [gap] = practice(detected(world(**kpi)))
    assert (gap["severity"], gap["node_code"]) == (severity, "1.1")
    assert gap["suggestion"]["status"] == "suggested"  # الاقتراح لا يغلق الفجوة
    [doc] = suggestion_documents([gap])
    assert doc["gap_id"] == gap["id"] and "لم يؤكده إنسان" in doc["label_ar"]


def test_consumers_do_not_read_a_suggested_place_as_confirmed():
    [gap] = practice(detected(world()))
    bare = {k: v for k, v in gap.items() if k != "suggestion"}
    view = {"gaps": [bare], "practice_suggestions": [{"gap_id": gap["id"]}]}
    [seen] = confirmed_places(view)
    assert seen["node_code"] is None and seen["criterion_key"] is None and bare["node_code"]
    assert confirmed_places({"gaps": [bare]}) == [bare]


def test_a_suggestion_must_be_a_candidate():
    w = world()
    w.practices[0]["candidate_node_codes"] = ["1.2"]
    with pytest.raises(ValidationError):
        GapDetect.inputs_model.model_validate(w.inputs())


# --- الترتيب بالوزن المنشور ---


def weighted(weights):
    """بندان بلا دليل تحت محور؛ ``weights`` بالرمز، والغائب بلا وزن منشور."""
    w = World().node("1").node("1.1", "document").node("1.2", "document")
    w.practices = []
    inputs = w.inputs()
    inputs["criteria"] = [{**c, "weight": weights.get(c["code"]),
                           "parent_code": "1" if c["code"] != "1" else None}
                          for c in inputs["criteria"]]  # fmt: skip
    return compute(GapDetect(), inputs)[0]


def codes(output):
    return [g["node_code"] for g in output["gaps"]]


def test_published_weights_break_ties_after_severity():
    output = weighted({"1": "100", "1.1": "30", "1.2": "70"})
    assert output["order_basis"] == "published_weights" and codes(output) == ["1.2", "1.1"]
    assert "weight" not in output["gaps"][0] and "70" not in str(output["gaps"])  # لا درجة


@pytest.mark.parametrize("weights", [{}, {"1": "100", "1.2": "70"}, {"1.1": "30", "1.2": "70"}])
def test_unpublished_or_partial_weights_keep_the_code_order(weights):
    output = weighted(weights)
    assert output["order_basis"] == "code" and codes(output) == ["1.1", "1.2"]


def test_severity_comes_before_weight():
    w = World().node("1.1").node("1.2")
    w.kpi(0, "1.2", {"2025": "3"})
    w.practices = [{"practice": "sop:A", "candidate_node_codes": ["1.1"]},
                   {"practice": "sop:B", "candidate_node_codes": ["1.2"]}]  # fmt: skip
    inputs = w.inputs()
    for c, share in zip(inputs["criteria"], ("10", "90"), strict=True):
        c.update(parent_code=None, weight=share)
    gaps = practice(compute(GapDetect(), inputs)[0])
    assert [(g["severity"], g["node_code"]) for g in gaps] == [("high", "1.1"), ("medium", "1.2")]


def ref(framework_type, source):
    return NodeRef(*[None] * 9, (), (), weight=Decimal(40), weight_source=source,
                   framework_type=framework_type)  # fmt: skip


def test_only_sourced_weights_or_the_tenants_own_award_are_published():
    assert ref("award", None).published_weight is None
    assert ref("award", object()).published_weight == 40
    assert ref("internal_award", None).published_weight == 40


def test_the_engine_is_deterministic(monkeypatch):
    inputs = world(baseline=True).inputs()
    assert len(a2(monkeypatch, GapDetect(), inputs)) == 1
    assert hashes(GapDetect(), inputs) == hashes(GapDetect(), inputs)

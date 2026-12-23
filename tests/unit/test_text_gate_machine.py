"""T-206: أنماط الكتابة الآلية في بوابة النص (C26، C7؛ DS-05.R002، DS-05.R003): كل ملاحظة بسبب، ولا
إعادة كتابة، ولا تخفيف لقاعدة قائمة."""

from __future__ import annotations

import copy
import uuid

import pytest
import yaml

from app.drafting.api import check_text, run_gates
from app.drafting.text_gate.gate import default_gate
from app.drafting.text_gate.machine import MACHINE_PATH, load_machine, parse_machine
from app.drafting.text_gate.ruleset import RulesetError
from tests.unit.test_text_gate_tenant_market import Markets

TENANT = uuid.uuid4()
PLAIN = (
    "راجعت الإدارة الطلب. وجدت اللجنة أن سبب التأخر نقص في وثيقتين، فطلبت إكمالهما من المتعامل. "
    "وصلت الوثيقتان في اليوم نفسه. اعتمد المدير الطلب."
)
EVEN = " ".join(f"{verb} الفريق خطة العمل كاملة." for verb in ("أعد", "ناقش", "راجع", "عدل", "أقر"))
SAME = "تعمل الإدارة على الخطة. تعمل اللجنة على مراجعة كل بند فيها قبل الاعتماد. تعمل الفرق معاً."
LISTED = "النتائج:\n" + "\n".join(
    f"{n}. بند {w}" for n, w in enumerate("أول ثان ثالث رابع خامس".split(), start=1)
)


def codes(text, market="ae"):
    return [f.code for f in default_gate(market).check(text).findings if f.category == "MP"]


@pytest.mark.parametrize(
    ("text", "code", "shown"),
    [
        ("بصفتي نموذجاً لغوياً أرى أن الخطة كافية", "TG-060", "بصفتي نموذجاً"),
        ("يسعدني مساعدتك في إعداد التقرير", "TG-060", "يسعدني مساعدتك"),
        ("في الختام، يمكن القول إن الخطة كافية", "TG-060", "في الختام، يمكن القول"),
        ("في الختام تطلب الإدارة اعتماد الخطة", "TG-061", "في الختام"),
        ("كتب المتعامل: «يسعدني مساعدتك» في رسالته", "TG-061", "يسعدني مساعدتك"),
        (EVEN, "TG-062", EVEN),
        (SAME, "TG-063", SAME),
        (LISTED, "TG-064", LISTED.partition("\n")[2]),
    ],
)
@pytest.mark.parametrize("market", ["ae", "sa"])
def test_a_machine_pattern_is_found_with_its_reason_and_the_text_is_left_alone(
    text, code, shown, market
):
    report = default_gate(market).check(text)
    [found] = [f for f in report.findings if f.category == "MP"]
    assert (found.code, found.text) == (code, shown) == (code, text[found.start : found.end])
    assert found.reason and found.alternative
    assert (found.severity == "block") == (code == "TG-060") == report.blocked
    assert found.needs_review == (code != "TG-060")


@pytest.mark.parametrize(
    "text",
    [
        PLAIN,
        "بصفتي مدير الإدارة أعتمد الخطة",
        "عقدت الجهة الحفل الختامي، وشكرت الفرق",
        EVEN.rsplit(" ", 5)[0],  # أربع جمل دون الحد
        "نعم. لا. نعم. لا. نعم.",  # كلمات مفردة لا جمل
        "1. أول\n2. ثان\n3. ثالث\n4. رابع",
    ],
)
def test_ordinary_prose_is_not_flagged(text):
    assert codes(text) == []


def test_rhythm_is_measured_inside_one_paragraph_only():
    assert codes(EVEN.replace(". ", ".\n")) == []
    assert codes(SAME.replace(". ", ".\n")) == []


def test_a_long_narrative_with_a_short_list_is_not_rigid():
    assert codes(LISTED + "\n" + "\n".join([PLAIN] * 2)) == []


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("وفي الختام، تطلب الإدارة الاعتماد", "A07"),
        ("بصفتي نموذج ذكاء اصطناعي لا أملك رأياً", "G05"),
        ("من الجدير بالذكر أن الخطة اكتملت", "B02"),
    ],
)
def test_what_the_style_pack_finds_keeps_its_rule_and_is_not_repeated(text, rule):
    report = default_gate("ae").check(text)
    assert report.blocked and codes(text) == []
    assert [f.rule_id for f in report.findings if f.severity == "block"] == [rule]


def test_a_blocking_phrase_is_not_hidden_by_a_review_note_of_the_pack():
    """ملاحظة حزمة تنبّه في الموضع نفسه لا تخفف حجب النمط الآلي."""
    text = "كنموذج لغوي بعبارة أخرى"
    assert codes(text) == ["TG-060"]
    text = "يسعدني مساعدتك، وبعبارة أخرى"
    found = default_gate("ae").check(text).findings
    assert {f.code for f in found} == {"TG-060", "TG-002"}


def test_the_message_carries_the_reason_and_the_draft_fields_stay_in_the_contract():
    outcome = run_gates(
        TENANT, "يسعدني مساعدتك في إعداد التقرير", None, Markets("ae"), settings=None
    )
    [item] = [f for f in outcome.gate_findings() if f["rule_id"] == "TG-060"]
    assert outcome.next_state == "gate_failed" and item["severity"] == "block"
    reason = next(p.reason_ar for p in load_machine().phrases if p.id == "MP-02")
    assert reason in item["message_ar"] and "«يسعدني مساعدتك»" in item["message_ar"]
    assert item["alternative_ar"] and item["pack_rule_id"] is None and item["category"] is None


def test_the_rule_file_passes_its_own_gate():
    rules = load_machine()
    said = [t for r in (*rules.phrases, *rules.rhythm.values())
            for t in (r.reason_ar, r.alternative_ar)]  # fmt: skip
    for market in ("ae", "sa"):
        assert [check_text(TENANT, t, Markets(market)).findings for t in said] == [()] * len(said)


def _set(path, value):
    def change(doc):
        for key in path[:-1]:
            doc = doc[key]
        doc[path[-1]] = value

    return change


@pytest.mark.parametrize(
    "change",
    [
        _set(("format_version",), 2),
        _set(("version",), "1"),
        _set(("phrases",), None),
        _set(("phrases", 0), "MP-01"),
        _set(("phrases", 0, "id"), "MP-1"),
        _set(("phrases", 1, "id"), "MP-01"),
        _set(("phrases", 0, "severity"), "rewrite"),
        _set(("phrases", 0, "reason_ar"), " "),
        _set(("phrases", 0, "patterns"), []),
        _set(("phrases", 0, "patterns"), [""]),
        _set(("rhythm", "uniform_length", "sentences"), 0),
        _set(("rhythm", "uniform_length", "sentences"), True),
        _set(("rhythm", "repeated_opening", "extra"), 1),
        lambda doc: doc["rhythm"].pop("rigid_list"),
    ],
)
def test_a_malformed_rule_file_is_refused(change):
    doc = copy.deepcopy(yaml.safe_load(MACHINE_PATH.read_text(encoding="utf-8")))
    change(doc)
    with pytest.raises(RulesetError):
        parse_machine(doc)
    with pytest.raises(RulesetError):
        parse_machine([])

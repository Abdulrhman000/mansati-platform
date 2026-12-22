"""T-112: ملاحظات السبك والترقيم الحتمية (C7؛ DS-05.R003): تنبّه ولا تحجب ولا تعيد الكتابة."""

from __future__ import annotations

import copy
import uuid

import pytest
import yaml

from app.drafting.assess import Content, assess
from app.drafting.record import ClaimRow
from app.drafting.text_gate.editorial import (
    EDITORIAL_PATH,
    check_editorial,
    load_editorial,
    parse_editorial,
)
from app.drafting.text_gate.provenance import EvidenceFacts
from app.drafting.text_gate.ruleset import RulesetError

EV = f"[[EV:{uuid.UUID(int=1)}]]"


@pytest.mark.parametrize(
    ("text", "code", "shown"),
    [
        ("إن النظام يقوم بتحليل البيانات", "TG-050", "يقوم ب"),
        ("وقامت بإعداد الخطة", "TG-050", "وقامت ب"),
        ("رُوجع الطلب من طرف الإدارة", "TG-051", "من طرف"),
        ("يقوم النظام بتحليل بيانات المتعاملين", "TG-050", "يقوم النظام ب"),
        ("وقامت الإدارة المختصة بإعداد الخطة", "TG-050", "وقامت الإدارة المختصة ب"),
        ("أنا آكل السمك، أحمد لا", "TG-053", "أحمد لا"),
        (f"راجعت الإدارة الطلب واللجنة لا {EV}.", "TG-053", "واللجنة لا"),
        ("راجعت الإدارة الطلب, ثم أقرته", "TG-054", ","),
        (f"راجعت الإدارة الطلب {EV}; ثم أقرته", "TG-054", ";"),
        ("هل اكتملت الخطة?", "TG-054", "?"),
        ("اكتملت الخطة!!", "TG-054", "!!"),
    ],
)
def test_a_translated_pattern_is_noted_where_it_stands(text, code, shown):
    [found] = check_editorial(text)
    assert (found.code, text[found.start : found.end]) == (code, shown)
    assert found.alternative_ar


@pytest.mark.parametrize(
    "text",
    [
        "راجعت الإدارة الطلب، ثم أقرته اللجنة.",
        "يحلل النظام البيانات، أما التقرير فيكتبه الفريق.",
        "لا يهم أحضر المدير أم لا",
        "لا",
        "بلغت القيمة 1,200 درهم",
        "تستعمل الجهة نظام ERP, CRM",
        "هل اكتملت الخطة؟",
        "يقومون عليه",
        "تسلّم الفريق الأول والثاني ملفي التدريب والمشتريات على التوالي",
        "قام المدير من مكانه لاستقبال الوفد",
        "تقوم العلاقة بينهم على الثقة",
        "يقوم التقرير بالأساس على الأدلة",
        "يقوم العمل بشكل منتظم",
        "تقوم الخطة على برامج تدريب",
        "قام الفريق وبدأ العمل",
        "يقوم النظام. بتحليل البيانات تتضح الصورة",
    ],
)
def test_sound_arabic_is_left_alone(text):
    assert check_editorial(text) == []


def test_notes_warn_in_the_draft_and_never_change_its_state_or_text():
    tenant, claim, item = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    row = ClaimRow(claim, 1, "exists", uuid.uuid4(), [item], False, False, [], None,
                   {"statement_ar": "تتوفر وثيقة", "assessment_ar": "الوثيقة موجودة",
                    "recommendation_ar": "تقوم بإضافة مؤشر"})  # fmt: skip
    text = f"تقوم بتحديث وثيقة تتوفر للبند, دورياً [[CL:{claim}]]."

    class Ports:
        def facts(self, tenant_id, ids):
            return {i: EvidenceFacts(i, "approved") for i in ids}

        def market(self, tenant_id):
            return "ae"

    done = assess(tenant, Content(text, f"تتوفر وثيقة [[CL:{claim}]].", ()), [row], (), Ports(),
                  Ports(), improved=())  # fmt: skip
    assert done.status == "awaiting_review" and done.document["text_ar"] == text
    assert done.ruleset_version.endswith("+editorial-v2") and len(done.ruleset_version) <= 100
    notes = [f for f in done.document["gate_findings"] if f["rule_id"].startswith("TG-05")]
    assert {(f["rule_id"], f["severity"], f["needs_review"]) for f in notes} == {
        ("TG-050", "warn", True), ("TG-054", "warn", True)}  # fmt: skip
    [mark] = [f for f in notes if f["rule_id"] == "TG-054"]
    assert (mark["pack_rule_id"], mark["category"], mark["alternative_ar"]) == ("G13", "G", "،")
    assert any(f["offset"] is None and f["message_ar"].startswith("توصية") for f in notes)


def _broken(change):
    document = copy.deepcopy(yaml.safe_load(EDITORIAL_PATH.read_text(encoding="utf-8")))
    change(document)
    return document


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(format_version=2),
        lambda d: d.update(version="1"),
        lambda d: d.update(rules=[]),
        lambda d: d["rules"][0].update(extra=1),
        lambda d: d["rules"][0].update(id="TG-001"),
        lambda d: d["rules"].append(d["rules"][0]),
        lambda d: d["rules"][0].update(patterns=[]),
        lambda d: d["rules"][0].update(patterns=["يقوم … على"]),
        lambda d: d["rules"][0].update(id="TG-052"),
        lambda d: d["rules"][0].update(message_ar=" "),
    ],
)
def test_a_malformed_rule_file_fails_closed(change):
    assert load_editorial().version == 2
    with pytest.raises(RulesetError):
        parse_editorial(_broken(change))

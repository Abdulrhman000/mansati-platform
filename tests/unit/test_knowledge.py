"""T-103: التشابه الحتمي للدروس بأزواج مزروعة، وفحص المحتوى، ومرادفات القاموس في مطابقة الحقائق
(C2، C35؛ DS-02.R007، DS-05.R005، Q-292 البند 3). بلا قاعدة."""

from __future__ import annotations

from fractions import Fraction

import pytest

from app.organization import knowledge as k
from app.organization import knowledge_content as content
from app.organization.facts import Claim, Source, fold, number, reconcile
from app.organization.knowledge import KnowledgeSettings
from app.organization.knowledge_content import KnowledgeInvalid
from app.organization.similarity import SimilaritySettings, Text, comparable, compare, stems
from app.shared.config import load_defaults
from app.shared.contracts import ContractError, validate
from tests.proposed_contracts import (
    knowledge_block,
    proposed_knowledge,  # noqa: F401 - مثبّت
)

RULES = SimilaritySettings.from_defaults()

NEAR = [
    ("رقمنة خدمات المتعاملين", "مبادرة رقمنة خدمة المتعامل"),
    ("إطلاق بوابة الشكاوى الموحّدة", "اطلاق بوابه الشكاوي الموحده"),
    ("تدريب القيادات الوسطى على إدارة الأداء", "برنامج تدريب القيادات الوسطى في إدارة الأداء"),
    ("توحيد نماذج طلبات الموردين", "نماذج طلبات الموردين: توحيدها"),
    ("أرشفة الوثائق الورقية إلكترونياً", "الأرشفة الإلكترونية للوثائق الورقية"),
]
FAR = [
    ("رقمنة خدمات المتعاملين", "رقمنة أرشيف الموارد البشرية"),
    ("تحسين رضا المتعاملين", "تحسين بيئة العمل للموظفين"),
    ("مبادرة إدارة المخاطر", "مبادرة إدارة المعرفة المؤسسية"),
    ("مشروع تطوير منصة التدريب", "مشروع تطوير منصة المشتريات الإلكترونية"),
    ("خطة التحول الرقمي للخدمات", "خطة استدامة الطاقة في المباني"),
    ("التميز", "التميز"),  # كلمة واحدة لا تكفي
    ("مبادرة 2025", "مبادرة 2025"),  # عام ورقم: لا كلمة تُقارن
]


@pytest.mark.parametrize(("new", "known"), NEAR)
def test_planted_near_duplicates_are_alerted(new, known):
    match = compare(Text(new), Text(known), RULES)
    assert match is not None and match.score >= RULES.threshold
    assert len(match.shared_words) >= RULES.min_shared_words
    assert set(match.shared_words) <= set(fold(new).split())  # السبب من نص البند الجديد
    back = compare(Text(known), Text(new), RULES)
    assert back is not None and back.score == match.score


@pytest.mark.parametrize(("new", "known"), FAR)
def test_planted_different_items_are_not_alerted(new, known):
    assert compare(Text(new), Text(known), RULES) is None


def test_the_full_text_is_compared_when_the_titles_differ():
    new = Text("بوابة جديدة", "استقبال شكاوى المتعاملين ومتابعة الرد عليها خلال المهلة")
    known = Text("صوت المتعامل", "استقبال شكاوى المتعاملين ومتابعة الردود خلال المهلة المحددة")
    match = compare(new, known, RULES)
    assert match is not None and match.compared == "full_text"
    assert {"استقبال", "شكاوي", "المتعاملين", "متابعه"} & set(match.shared_words)
    assert compare(new, Text("صوت المتعامل", "حفلات تكريم سنوية للموظفين"), RULES) is None


def test_a_paraphrase_in_other_words_is_a_known_miss():
    """حد موثق للمقياس: كلمات أخرى للمعنى نفسه لا تُكتشف، فالغياب ليس نفياً."""
    assert compare(Text("رقمنة النماذج"), Text("تحويل المعاملات الورقية"), RULES) is None


def test_score_is_exact_and_the_threshold_is_inclusive():
    a, b = Text("الف باء تاء"), Text("الف باء جيم")
    match = compare(a, b, SimilaritySettings(Fraction(2, 3), 2))
    assert match is not None and match.score == Fraction(2, 3)
    assert compare(a, b, SimilaritySettings(Fraction(667, 1000), 2)) is None
    assert compare(a, b, SimilaritySettings(Fraction(1, 2), 3)) is None
    assert k._decimal(Fraction(2, 3)) == "0.66" and k._decimal(Fraction(1)) == "1.00"


def test_stems_ignore_numbers_common_words_and_spelling():
    assert list(stems("في 2025 مبادرة الخدمات والخدمة")) == ["خدم"]
    assert not comparable(Text("مبادرة 2025"), RULES) and comparable(Text("رقمنة الخدمات"), RULES)


def test_settings_are_estimates_and_bounded():
    raw = load_defaults()
    names = ("lessons.similarity_threshold", "lessons.min_shared_words", "knowledge.max_limit")
    assert {raw[f"organization.{n}"].status for n in names} == {"تقدير"}
    assert KnowledgeSettings.from_defaults().similarity == RULES
    for bad in ((Fraction(0), 2), (Fraction(3, 2), 2), (Fraction(1, 2), 0)):
        with pytest.raises(ValueError, match="خارج النطاق"):
            SimilaritySettings(*bad)


# --- المحتوى ---

LEXICON = {"term_ar": "المستفيدون", "definition_ar": "من تقدم لهم الجهة خدماتها",
           "synonyms_ar": ["المتعاملون", "العملاء"]}  # fmt: skip
LESSON = {"lesson_kind": "initiative", "outcome": "stalled", "title_ar": "رقمنة خدمات المتعاملين",
          "description_ar": "تحويل الطلبات الورقية", "reasons_ar": "غياب الربط بين الأنظمة",
          "period": "الربع الثالث 2024", "source_ar": "تقرير الإغلاق"}  # fmt: skip


def fields(call, body):
    with pytest.raises(KnowledgeInvalid) as caught:
        call(body)
    assert all(any("\u0600" <= c <= "\u06ff" for c in e["message"]) for e in caught.value.errors)
    return [e["field"] for e in caught.value.errors]


def test_content_is_kept_as_entered():
    assert content.lexicon(LEXICON) == LEXICON
    assert content.lexicon({k: v for k, v in LEXICON.items() if k != "synonyms_ar"})[
        "synonyms_ar"] == []  # fmt: skip
    saved = content.lesson(LESSON)
    assert saved["period"] == "2024-Q3"
    assert saved["recommendation_ar"] is saved["unit_id"] is None


@pytest.mark.parametrize(
    ("change", "bad"),
    [
        ({"term_ar": "  "}, ["term_ar"]),
        ({"definition_ar": None}, ["definition_ar"]),
        ({"synonyms_ar": "نص"}, ["synonyms_ar"]),
        ({"synonyms_ar": ["أ" * 201]}, ["synonyms_ar"]),
        ({"synonyms_ar": ["عميل"] * 51}, ["synonyms_ar"]),
        ({"synonyms_ar": ["العملاء", "العُملاء"]}, ["synonyms_ar"]),  # المفتاح نفسه
        ({"synonyms_ar": ["المستفيدون"]}, ["synonyms_ar"]),
        ({"kind": "x", "term_ar": 5}, ["kind", "term_ar"]),
    ],
)
def test_bad_lexicon_entries_name_every_field(change, bad):
    assert fields(content.lexicon, {**LEXICON, **change}) == bad


@pytest.mark.parametrize(
    ("change", "bad"),
    [
        ({"outcome": None}, ["outcome"]),
        ({"lesson_kind": "assessor_note"}, ["outcome"]),  # النتيجة للمبادرات
        ({"lesson_kind": "rumour"}, ["lesson_kind"]),
        ({"source_ar": ""}, ["source_ar"]),
        ({"period": "1446"}, ["period"]),
        ({"unit_id": "x", "source_evidence_item_id": 3}, ["source_evidence_item_id", "unit_id"]),
        ({"reasons_ar": "س" * 2001}, ["reasons_ar"]),
    ],
)
def test_bad_lessons_name_every_field(change, bad):
    assert fields(content.lesson, {**LESSON, **change}) == bad


def test_persona_keeps_unstated_preferences_null_and_never_infers():
    saved = content.persona({"depth": "brief", "max_lines": 3})["preferences"]
    assert saved["depth"] == "brief" and saved["max_lines"] == 3
    assert {saved[f] for f in ("red_green_figures", "comparisons", "legal_risks")} == {None}
    assert set(saved) == set(content.PREFERENCES)


@pytest.mark.parametrize(
    ("body", "bad"),
    [
        ({}, ["preferences"]),
        ({"mood": "غاضب"}, ["mood"]),  # لا حقل لوصف الشخص
        ({"depth": "medium"}, ["depth"]),
        ({"max_lines": True}, ["max_lines"]),
        ({"max_lines": 0}, ["max_lines"]),
        ({"comparisons": "نعم"}, ["comparisons"]),
        ({"preferred_phrases_ar": ["شركاء"], "avoided_phrases_ar": ["شُركاء"]},
         ["avoided_phrases_ar"]),
    ],
)  # fmt: skip
def test_bad_personas_name_every_field(body, bad):
    assert fields(content.persona, body) == bad


# --- العقود المقترحة ---

ID = "3f2b0c1e-5a6d-4c7e-8f90-112233445566"
HEAD = {"id": ID, "tenant_id": ID, "entry_id": ID, "version": 1, "status": "pending",
        "created_at": "2026-12-21T09:00:00+00:00", "decided_at": None, "closed_at": None,
        "reason_ar": None}  # fmt: skip


def test_documents_match_the_proposed_contracts(proposed_knowledge):  # noqa: F811
    persona = {**content.persona({"depth": "brief"}), "approval_source": None}
    good = {"lexicon-entry": content.lexicon(LEXICON), "lesson": content.lesson(LESSON),
            "executive-persona": persona}  # fmt: skip
    for name, doc in good.items():
        validate(name, {**HEAD, **doc})
        for broken in ({"status": "rejected"}, {"status": "approved"}, {"author": "س"}):
            with pytest.raises(ContractError):
                validate(name, {**HEAD, **doc, **broken})
        for spec in knowledge_block(name)["properties"].values():
            assert "x-sensitivity" in spec
    validate("executive-persona", {**HEAD, **persona, "preferences": k.mask_personal(
        {"preferences": {}}, "executive-persona")["preferences"]})  # fmt: skip
    with pytest.raises(ContractError):
        validate("lesson", {**HEAD, **good["lesson"], "lesson_kind": "assessor_note"})


# --- المرادفات في مطابقة الحقائق (Q-292 البند 3) ---


def claims(*names_and_values):
    return [
        Claim(name, None, "2025", number(value, "count"), value,
              Source(f"e{i}", "claim", "approved", True, None, "FW:1", None))
        for i, (name, value) in enumerate(names_and_values)
    ]  # fmt: skip


SYNONYMS = {fold(n): "عدد الموظفين" for n in ("عدد الموظفين", "عدد العاملين")}


def test_an_approved_synonym_is_the_same_fact_and_the_names_are_shown():
    data = claims(("عدد العاملين", "12"), ("عدد الموظفين", "10"))
    assert reconcile(data)["conflicts"] == [] and reconcile(data)["facts"] == 2
    out = reconcile(data, SYNONYMS)
    (found,) = out["conflicts"]
    assert out["facts"] == 1 and found["fact_ar"] == "عدد الموظفين"
    assert found["names_ar"] == ["عدد العاملين", "عدد الموظفين"]
    assert "«عدد الموظفين»" in found["message_ar"]


def test_the_term_name_is_used_even_when_only_synonyms_appear():
    data = claims(("عدد العاملين", "12"), ("عَدد العاملين", "10"))
    (found,) = reconcile(data, SYNONYMS)["conflicts"]
    assert found["fact_ar"] == "عدد الموظفين"


def test_a_synonym_inside_a_longer_name_is_never_guessed():
    data = claims(("عدد العاملين الجدد", "12"), ("عدد الموظفين الجدد", "10"))
    assert reconcile(data, SYNONYMS)["conflicts"] == []


def test_conflict_ids_do_not_change_for_names_outside_the_dictionary():
    data = claims(("عدد الفروع", "12"), ("عدد الفروع", "10"))
    assert reconcile(data, SYNONYMS) == reconcile(data)

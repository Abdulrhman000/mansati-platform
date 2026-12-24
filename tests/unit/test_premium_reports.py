"""T-207: قوالب التقارير بيانات بإصدار وبصمة، ونصها بلا رقم ويجتاز البوابة، والرقم مجموع حدوده
في سجلات قراره (C27، DS-05.R008، DS-07.R004، DS-07.R005)."""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.drafting.api import find_numbers, run_gates
from app.engines.api import canonical_json
from app.register.api import BUILT_FROM_RECORDS, load_matrix, path_labels
from app.reports.premium import document, justify, pack, readings, sources
from app.reports.premium.check import ReportCheck
from app.reports.premium.story import Story, at, plain
from app.reports.premium.templates import (
    REGISTERS,
    REPORTS_DIR,
    SECTIONS,
    TemplateError,
    load,
    templates,
)
from tests.unit.test_text_gate_tenant_market import Ledger, Markets

IDS = ["return-certificate", "quarterly-saving-summary", "zb-portfolio", "monthly-leadership",
       "early-warning", "submission-file", "excellence-evidence-pack"]  # fmt: skip


def said(template):
    yield from (template.title_ar, *template.notes_ar, template.no_recommendation_ar)
    yield from (s["text_ar"] for s in template.summary.values())
    for section in template.sections:
        yield from (section["title_ar"], section["intro_ar"], section["empty_ar"])
    yield from template.recommendations.values()


@pytest.fixture
def folder(tmp_path):
    return shutil.copytree(REPORTS_DIR, tmp_path / "reports")


def rewrite(folder, change, sign=True):
    path = folder / "templates" / "zb-portfolio.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    change(raw)
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    if sign:
        target = folder / "manifest.json"
        manifest = json.loads(target.read_text(encoding="utf-8"))
        manifest["templates"][2]["sha256"] = hashlib.sha256(canonical_json(raw)).hexdigest()
        target.write_text(json.dumps(manifest), encoding="utf-8")


# --- القوالب ---


def test_every_template_has_the_sections_and_registers_of_c27():
    assert list(templates()) == IDS
    for template in templates().values():
        assert tuple(s["id"] for s in template.sections) == SECTIONS
        fixed = load_matrix().document_types[template.document_type].audience
        assert set(template.summary) == (set(REGISTERS) if fixed is None else {fixed})
        assert len({s["text_ar"] for s in template.summary.values()}) == len(template.summary)


@pytest.mark.parametrize("market", ["ae", "sa"])
def test_no_template_text_carries_a_number_or_an_unproved_promise(market):
    fixed = [*sources.STATE_AR.values(), sources.UNPROVED[1], document.DRAWER_NOTE,
             document.NO_FIGURES, document.PROSE_FIGURES, readings.COUNT_BASIS,
             readings.RATIO_BASIS, *readings.LACKS.values(), *pack.LACKS.values(), pack.OWN_WEIGHT,
             *justify.BARRED.values(), document.CARDS_NOTE, document.NO_CARDS,
             *(k[1] for k in sources.KINDS.values()),
             *(v for _, v in sources.BASIS_AR.values())]  # fmt: skip
    for text in (*(t for x in templates().values() for t in said(x)), *fixed):
        assert find_numbers(text) == [], text
        outcome = run_gates(uuid.uuid4(), text, Ledger(), Markets(market))
        assert outcome.next_state == "awaiting_review", (text, outcome.gate_findings())


def test_the_certificate_is_neither_an_audit_opinion_nor_a_promise():
    notes = " ".join(templates()["return-certificate"].notes_ar)
    assert "ليست رأي مدقق" in notes and "لا تعد بنتيجة" in notes


def test_a_changed_template_is_not_read_until_its_manifest_names_it(folder):
    rewrite(folder, lambda raw: raw.update(title_ar="عنوان آخر"), sign=False)
    with pytest.raises(TemplateError, match="بصمته"):
        load(folder)
    rewrite(folder, lambda raw: raw.update(title_ar="عنوان آخر"))
    assert load(folder)["zb-portfolio"].title_ar == "عنوان آخر"


@pytest.mark.parametrize(
    "change",
    [lambda r: r.update(extra=1), lambda r: r.pop("notes_ar"), lambda r: r.update(id="other"),
     lambda r: r.update(version=2), lambda r: r.update(format_version=2),
     lambda r: r["sections"].reverse(), lambda r: r["sections"].pop(),
     lambda r: r["summary"].clear(), lambda r: r["summary"].update(customer={})],
)  # fmt: skip
def test_a_template_outside_the_form_is_refused(folder, change):
    rewrite(folder, change)
    with pytest.raises(TemplateError):
        load(folder)


def test_a_missing_or_unknown_manifest_is_refused(folder):
    (folder / "templates" / "zb-portfolio.json").write_text("{", encoding="utf-8")
    with pytest.raises(TemplateError, match="لا يُقرأ"):
        load(folder)
    (folder / "manifest.json").write_text('{"format_version": 2}', encoding="utf-8")
    with pytest.raises(TemplateError, match="صيغة"):
        load(folder)


# --- الرقم ---


def test_a_total_is_the_sum_of_its_rounded_terms():
    proofs = [{"decision_record_id": str(uuid.uuid4()), "engine_id": "e", "engine_version": "1"}
              for _ in range(2)]  # fmt: skip
    values = [Decimal("0.125"), Decimal("0.125")]
    terms = [(p, "output.amount", v) for p, v in zip(proofs, values, strict=True)]
    figure = Story().figure("direct", "ادعاء", "مقيس", "XTS", 2, terms, ["a", "a"])
    assert (figure.label, figure.shown, figure.engines) == ("F-1", "0.26", ("e 1",))
    assert figure.evidence == ("a",) and len(figure.terms) == 2


def test_a_ratio_is_shown_as_a_percentage_of_the_recorded_value():
    proof = {"decision_record_id": str(uuid.uuid4()), "engine_id": "e", "engine_version": "1"}
    term = [(proof, "output.coverage", Decimal("0.3755"))]
    figure = Story().figure("coverage", "ادعاء", "نسبة أدلة", "%", 1, term, ["a"], factor=100)
    record = {"output": {"coverage": "0.3755"}}
    check = ReportCheck(uuid.uuid4(), Ledger(), set(), [figure], lambda _: record)
    assert figure.shown == "37.6" and check._recorded(figure)
    record["output"]["coverage"] = "0.40"
    assert not check._recorded(figure)


def test_a_summary_keeps_every_framework_and_only_the_total_of_a_saving():
    story = Story()
    proof = {"decision_record_id": str(uuid.uuid4()), "engine_id": "e", "engine_version": "1"}
    for key, unit in (("covered", "بند"), ("covered", "بند"), ("direct", "XTS"), ("direct", "XTS")):
        story.figure(key, "ادعاء", "أساس", unit, 0, [(proof, "output.x", Decimal(1))], ["a"])
    shown = document.highlights(templates()["monthly-leadership"], story, "top_leadership")
    assert [f.label for f in shown] == ["F-3", "F-1", "F-2"]


@pytest.mark.parametrize(
    ("value", "least", "shown"),
    [("5.0000", 0, "5"), ("2.5", 0, "2.5"), ("1000", 2, "1000.00"), ("-3.10", 2, "-3.10"),
     ("0", 2, "0.00"), ("1E+3", 0, "1000")],
)  # fmt: skip
def test_a_value_is_written_plainly(value, least, shown):
    assert plain(Decimal(value), least) == shown


def test_a_place_in_a_record_is_read_by_its_path():
    record = {"inputs": {"steps": [{"m": {"value": 3}}]}, "output": {"amount": "1.50"}}
    assert at(record, "inputs.steps.0.m.value") == 3 and at(record, "output.amount") == 1.5
    with pytest.raises(KeyError):
        at(record, "output.low")


@pytest.mark.parametrize(
    ("fields", "state"),
    [({"status": "pending"}, "pending"), ({"lapsed": ["x"]}, "lapsed"),
     ({"from": "2025-12-31"}, "partial"), ({"to": "2026-04-01"}, "partial"), ({}, None),
     ({"status": "rejected"}, None), ({"from": "2026-04-01", "to": "2026-04-30"}, None)],
)  # fmt: skip
def test_what_stays_out_of_a_quarter_has_its_reason(fields, state):
    card = {"status": "approved", "lapsed": [], "from": "2026-01-01", "to": "2026-03-31", **fields}
    assert sources._uncounted(card, date(2026, 1, 1), date(2026, 3, 31)) == state


def test_every_path_has_its_label():
    assert len(path_labels()) == 8


def test_a_document_built_from_records_is_known_to_the_matrix_and_never_drafted():
    reports = {t.document_type for t in templates().values()}
    # هذه الثلاثة من مصفوفة C26 الأصلية، وتُطلب لها مسودات بنود أيضاً
    drafted = {"award_submission", "leadership_report", "early_warning_report"}
    assert drafted <= reports and not drafted & BUILT_FROM_RECORDS
    assert (reports - drafted) | {"justification_card"} == BUILT_FROM_RECORDS
    assert set(load_matrix().document_types) >= BUILT_FROM_RECORDS

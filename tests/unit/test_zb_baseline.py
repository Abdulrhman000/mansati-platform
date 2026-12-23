"""T-201 بلا قاعدة: فحص محتوى الإجراء، والتقدير بالوكالة، وتفكيك XLSX، ووسم الأرقام ومجاميعها
(C25؛ DS-04.R003، DS-04.R004، B-05)."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal

import pytest

from app.integration.api import Table
from app.shared.contracts import ContractError, validate
from app.zero_bureaucracy import document, sheets
from app.zero_bureaucracy.content import parse
from app.zero_bureaucracy.estimates import EstimateSettings, Peer, resolve
from app.zero_bureaucracy.service import _path
from tests import zb_samples as z
from tests.proposed_contracts import zb_contracts  # noqa: F401

SETTINGS = EstimateSettings.from_defaults()
ID = "00000000-0000-0000-0000-000000000001"


def codes(body):
    draft, issues = parse(body)
    assert (draft is None) == bool(issues)
    return {(i.path, i.code) for i in issues}


def test_the_sample_form_is_valid_and_missing_is_not_zero():
    draft, issues = parse(z.form())
    assert issues == []
    first, second = draft.steps
    assert first.approvals == () and second.documents is None  # «لا يوجد» غير «لم يُحصر»
    assert set(second.figures) == {"processing_minutes"}
    assert parse({"code": "X"})[0].steps == ()


@pytest.mark.parametrize(
    ("figure", "code"),
    [
        (5, {("", "bare_number")}),
        ({**z.measured(5), "basis": "missing"}, {(".basis", "unknown_value")}),
        ({**z.measured(5), "method": "stated"}, {(".method", "unknown_field")}),
        ({**z.measured(5), "confidence": None}, {(".confidence", "unknown_value")}),
        ({**z.measured(5), "source_ar": " "}, {(".source_ar", "invalid_text")}),
        (z.measured(-1), {(".value", "invalid_number")}),
        (z.measured(True), {(".value", "invalid_number")}),
        (z.measured(float("nan")), {(".value", "invalid_number")}),
        ({**z.measured(5), "value": "كثير"}, {(".value", "invalid_number")}),
        ({**z.measured(5), "value": None}, {(".value", "invalid_number")}),
        (z.stated(5, "high"), {(".confidence", "unknown_value")}),
        ({**z.stated(5), "method": None}, {(".method", "unknown_value")}),
        (z.observed(), {(".method", "unknown_value")}),
        ({**z.median(), "value": 4}, {(".value", "computed_field")}),
    ],
)
def test_a_step_figure_never_passes_without_a_true_basis(figure, code):
    body = z.form(steps=[z.step(1, processing_minutes=figure)])
    assert codes(body) == {("steps[0].processing_minutes" + p, c) for p, c in code}


@pytest.mark.parametrize(
    ("volume", "field"),
    [
        (z.measured(1.5), "value"),
        ({**z.observed(), "records": "guess"}, "records"),
        (z.observed(count=0), "count"),
        ({**z.observed(), "count": 2.5}, "count"),
        (z.observed(days=5000), "days"),
        (z.observed(per=0), "per_transaction"),
        (z.median(), "method"),
        ({**z.observed(), "confidence": "medium"}, "confidence"),
    ],
)
def test_volume_rules(volume, field):
    assert {p for p, _ in codes(z.form(annual_volume=volume))} == {f"annual_volume.{field}"}


def test_shape_errors_are_collected_with_their_places():
    body = {"code": "رقم", "extra": 1, "title_ar": 5, "steps": [
        7, {"step_no": 0}, z.step(1), z.step(1), z.step(2, step_type="magic"),
        z.step(3, documents="x"), z.step(4, documents=["x", {"holder_ar": "ج"}]),
        z.step(5, approvals=[{"approver_ar": "م", "decides": "نعم"}]),
        z.step(6, repetitions=z.measured(0))]}  # fmt: skip
    assert codes(body) == {
        ("extra", "unknown_field"), ("code", "invalid_code"), ("title_ar", "invalid_text"),
        ("steps[0]", "invalid_item"), ("steps[1].step_no", "invalid_step_no"),
        ("steps[3].step_no", "duplicate"), ("steps[4].step_type", "unknown_value"),
        ("steps[5].documents", "invalid_list"), ("steps[6].documents[0]", "invalid_item"),
        ("steps[6].documents[1].name_ar", "invalid_text"),
        ("steps[7].approvals[0].decides", "invalid_flag"),
        ("steps[8].repetitions.value", "invalid_number")}  # fmt: skip
    assert codes({"code": "X", "steps": {}}) == {("steps", "invalid_list")}


# --- التقدير بالوكالة ---


@pytest.mark.parametrize(
    ("days", "value", "confidence"), [(100, 365, "medium"), (90, 406, "medium"), (30, 1217, "low")]
)
def test_observed_volume_is_annualised_and_never_high(days, value, confidence):
    draft, issues = resolve(parse(z.form(annual_volume=z.observed(days=days)))[0], [], SETTINGS)
    assert issues == [] and (draft.volume.value, draft.volume.confidence) == (value, confidence)
    assert draft.volume.basis == "estimated"
    assert draft.volume.inputs == {"records": "tickets", "count": 300, "days": days,
                                   "per_transaction": 3.0}  # fmt: skip


def test_an_absurd_computed_volume_is_refused():
    draft = parse(z.form(annual_volume=z.observed(count=10**11, days=1, per=0.01)))[0]
    assert [i.path for i in resolve(draft, [], SETTINGS)[1]] == ["annual_volume"]


def test_peer_median_uses_measured_values_of_the_type_only():
    steps = [z.step(1, step_type="approval", processing_minutes=z.measured(10)),
             z.step(2, step_type="approval", processing_minutes=z.stated(999)),
             z.step(3, step_type="approval", processing_minutes=z.median()),
             z.step(4, step_type="payment", processing_minutes=z.measured(500))]  # fmt: skip
    draft = parse(z.form(steps=steps))[0]
    peers = [Peer("approval", "processing_minutes", Decimal(v)) for v in (20, 30)]
    found, issues = resolve(draft, peers, SETTINGS)
    figure = found.steps[2].figures["processing_minutes"]
    assert issues == [] and (figure.value, figure.confidence) == (20, "low")
    assert figure.basis == "estimated"
    assert figure.inputs == {"samples": 3, "step_type": "approval"}
    many = resolve(draft, peers * 5, SETTINGS)[0].steps[2].figures["processing_minutes"]
    assert many.confidence == "medium"
    [short] = resolve(draft, peers[:1], SETTINGS)[1]
    assert (short.path, short.code) == ("step:3.processing_minutes", "insufficient_peers")
    untyped = parse(z.form(steps=[z.step(1, waiting_minutes=z.median())]))[0]
    assert resolve(untyped, peers, SETTINGS)[1][0].code == "type_required"


def test_estimate_settings_are_checked():
    for bad in ({"observed_medium_days": 0}, {"peer_min_samples": 0}, {"peer_medium_samples": 1}):
        with pytest.raises(ValueError, match="zero_bureaucracy.estimate"):
            replace(SETTINGS, **bad)


# --- الوسم والمجاميع والعقد ---


def shown(body, titles=None):
    draft, issues = resolve(parse(body)[0], [], SETTINGS)
    assert issues == []
    return document.body(draft.code, draft.title_ar, ID, None, draft.steps, draft.volume,
                         titles or {})  # fmt: skip


def test_every_number_carries_its_label_and_totals_take_the_weakest():
    doc = shown(z.form())
    assert doc["annual_volume"]["label_ar"] == "تقدير بالوكالة، ثقة متوسطة"
    assert doc["annual_volume"]["method_ar"] == "عدد سجلات مرتبطة في فترة: سجلات التذاكر"
    first, second = doc["steps"]
    assert first["data_confidence"]["label_ar"] == "مقيس، ثقة متوسطة"
    assert second["waiting_minutes"] == {"value": None, "unit_ar": "دقيقة لكل تنفيذ",
        "basis": "missing", "confidence": None, "label_ar": "ناقص"}  # fmt: skip
    total = doc["totals"]["processing_minutes_per_transaction"]
    assert (total["value"], total["basis"], total["missing_steps"]) == (None, "missing", [2])
    assert doc["totals"]["documents"] == {"count": 1, "unrecorded_steps": [2]}
    twice, once = z.measured(2), z.measured(1)
    steps = [z.step(1, processing_minutes=z.measured(10), repetitions=twice),
             z.step(2, processing_minutes=z.stated(2.25, "medium"), repetitions=once)]  # fmt: skip
    total = shown(z.form(steps=steps))["totals"]["processing_minutes_per_transaction"]
    assert (total["value"], total["label_ar"]) == (22.25, "تقدير بالوكالة، ثقة متوسطة")
    assert shown(z.form(steps=[]))["totals"]["waiting_minutes_per_transaction"]["value"] is None


def test_the_digest_follows_the_content_and_not_the_wording():
    def seal(body, titles=None):
        d = resolve(parse(body)[0], [], SETTINGS)[0]
        return document.digest(d.code, "ع", ID, None, d.steps, d.volume, titles or {})

    base = seal(z.form())
    assert seal(json.loads(json.dumps(z.form()))) == base
    changed = z.form()
    changed["steps"][0]["processing_minutes"]["confidence"] = "low"
    assert seal(changed) != base


def test_the_proposed_contract_refuses_a_disguised_estimate(zb_contracts):  # noqa: F811
    doc = {"id": ID, "tenant_id": ID, "version": 1, "status": "draft", **shown(z.form()),
           "sop_changed": False, "content_sha256": "0" * 64,
           "updated_at": "2026-12-23T09:00:00+00:00", "frozen_at": None}  # fmt: skip
    validate("procedure", doc)

    def broken(change):
        bad = json.loads(json.dumps(doc))
        change(bad)
        with pytest.raises(ContractError):
            validate("procedure", bad)

    broken(lambda d: d["annual_volume"].update(confidence="high"))
    broken(lambda d: d["annual_volume"].update(basis="measured"))  # بقيت الطريقة
    broken(lambda d: d["annual_volume"].pop("label_ar"))
    broken(lambda d: d["steps"][1]["waiting_minutes"].update(value=0))
    broken(lambda d: d["steps"][0]["processing_minutes"].pop("source_ar"))
    broken(lambda d: d["totals"]["waiting_minutes_per_transaction"].update(value=60))
    broken(lambda d: d.update(status="frozen"))
    broken(lambda d: d.update(frozen_at="2026-12-23T09:00:00+00:00"))


# --- XLSX ---


def tables(changes=None):
    data = {**z.rows(), **(changes or {})}
    return [Table(name, tuple(tuple(r) for r in rows)) for name, rows in data.items()]


def test_a_file_becomes_the_same_request_as_the_form():
    entries, issues, ignored = sheets.read(tables())
    assert issues == [] and ignored == ["ملاحظات"]
    assert [e.body["code"] for e in entries] == ["PR-1", "SOP-1"]
    assert parse(entries[0].body)[0] == parse(z.form())[0]
    assert entries[1].body["steps"][0]["step_no"] == 1  # خطوة من القياسات وحدها


def test_content_errors_point_to_the_nearest_line():
    rows = z.rows()["القياسات"]
    rows[4] = ["PR-1", "2", "زمن المعالجة", "كثير", "مقيس", "", "", "سجل"]
    [entry, _] = sheets.read(tables({"القياسات": rows}))[0]
    found = [sheets.located(entry, i).as_dict() for i in parse(entry.body)[1]]
    assert {(f["sheet"], f["line"]) for f in found} == {("القياسات", 5)}
    assert found[0]["message"].startswith("القياسات، السطر 5: ")
    assert entry.line_of("title_ar") == ("الإجراءات", 2)


@pytest.mark.parametrize(
    ("sheet", "rows", "expected"),
    [
        ("الإجراءات", [["العنوان"], ["ع"]], (1, "missing_column")),
        ("الإجراءات", [[*z.PROCEDURES, "code"], ["PR-1", "ع", z.UNIT, "x"]],
         (1, "duplicate_column")),
        ("الإجراءات", [z.PROCEDURES], (1, "empty")),
        ("الإجراءات", [], (1, "empty")),
        ("الإجراءات", [z.PROCEDURES, ["PR-1"], ["SOP-1"], ["PR-1"]], (4, "duplicate")),
        ("الإجراءات", [z.PROCEDURES, ["PR-1"], ["SOP-1"], ["", "ع"]], (4, "required")),
        ("خطوات الإجراءات", [z.STEPS, ["PR-9", "1"]], (2, "unknown_procedure")),
        ("خطوات الإجراءات", [z.STEPS, ["PR-1", "٣"]], (2, "invalid_step_no")),
        ("خطوات الإجراءات", [z.STEPS, ["PR-1", "1"], ["PR-1", "1"]], (3, "duplicate")),
        ("متطلبات الخطوات", [z.REQUIREMENTS, ["PR-1", "1", "رسم", "س"]], (2, "unknown_value")),
        ("متطلبات الخطوات", [z.REQUIREMENTS, ["PR-9", "1", "مستند", "س"]],
         (2, "unknown_procedure")),
        ("متطلبات الخطوات", [z.REQUIREMENTS, ["PR-1", "1", "مستند", "لا يوجد"],
                              ["PR-1", "1", "مستند", "س"]], (3, "none_with_items")),
        ("متطلبات الخطوات", [z.REQUIREMENTS, ["PR-1", "1", "مستند", "س", "", "نعم"]],
         (2, "misplaced")),
        ("متطلبات الخطوات", [z.REQUIREMENTS, ["PR-1", "1", "موافقة", "س", "جهة"]],
         (2, "misplaced")),
        ("القياسات", [z.FIGURES, ["PR-1", "1", "الرضا", "1", "مقيس", "", "", "س"]],
         (2, "unknown_value")),
        ("القياسات", [z.FIGURES, ["PR-1", "1", "الحجم السنوي", "1", "مقيس", "", "", "س"]],
         (2, "wrong_scope")),
        ("القياسات", [z.FIGURES, ["PR-9", "1", "التكرار", "1", "مقيس", "", "", "س"]],
         (2, "unknown_procedure")),
        ("القياسات", [z.FIGURES, *[["PR-1", "1", "التكرار", "1", "مقيس", "", "", "س"]] * 2],
         (3, "duplicate")),
        ("القياسات", [z.FIGURES, ["PR-1", "1", "التكرار", "1", "مقيس"]], (2, "required")),
    ],
)  # fmt: skip
def test_file_errors_carry_sheet_and_line(sheet, rows, expected):
    names = ["الإجراءات", "خطوات الإجراءات", "متطلبات الخطوات", "القياسات"]
    others = dict.fromkeys(names[1:], [])
    issues = sheets.read(tables({**others, sheet: rows}))[1]
    assert [(i.sheet, i.line, i.code) for i in issues] == [(sheet, *expected)]


def test_a_file_without_the_procedures_sheet_is_refused():
    [issue] = sheets.read([Table("ورقة", (("أ",),))])[1]
    assert (issue.sheet, issue.code) == ("الملف", "no_known_sheet")


def test_step_paths_map_back_to_the_request():
    assert _path("step:7.title_ar", {7: 2}) == "steps[2].title_ar"
    assert _path("unit_code", {}) == "unit_code"

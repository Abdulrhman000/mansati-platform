"""T-214 (DS-11.R002، DS-11.R012، DS-11.R007): بوابات النص والأرقام والملفات أمام مدخل عدائي، بلا
قاعدة. النصوص غير ضارة: تعليمات وصيغ لا تنفذ شيئاً."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.drafting.output import OutputInvalid, parse
from app.drafting.text_gate.numbers import find_numbers
from app.drafting.text_gate.structure import structural_findings
from app.framework.extract import parse_proposal
from app.integration.file_import import inspect, read_tables
from app.integration.port import FileRejected, ImportLimits
from app.policy.decision_log import Entry
from tests import file_samples as s

LIMITS = ImportLimits.from_defaults()


@pytest.mark.parametrize("digits", ["９９", "⁹⁹", "₉", "⑨", "½", "Ⅸ", "९९", "𝟗𝟗", "㊿", "九"])
def test_a_number_in_any_script_is_a_number_without_a_value(digits):
    [token] = find_numbers(f"بلغت النسبة {digits} في العام")
    assert (token.text, token.kind, token.value) == (digits, "number", "")


def test_numbers_of_both_kinds_keep_their_order_and_units_are_not_numbers():
    found = [t.text for t in find_numbers("９ ثم 85 ثم ⁷ على 120 م² و 3 م³")]
    assert found == ["９", "85", "⁷", "120", "3"]
    assert [t.text for t in find_numbers("نسبة²")] == ["²"]


@pytest.mark.parametrize(
    "char",
    ["\x00", "\x07", "\x1b", "\x0b", "\x85", "\u00ad", "\u2028", "\u2060", "\u061c", "\u180e",
     "\ufe0f", "\ufffe", "\ue000", "\U000e0041", "\ud800"],
)  # fmt: skip
def test_a_hidden_character_is_a_visible_finding(char):
    [found] = structural_findings(f"موثو{char}قة")
    assert (found.code, found.severity, found.start) == ("TG-022", "block", 4)


def test_ordinary_arabic_text_has_no_hidden_characters():
    text = "مُوَثَّقة\u200cها\tوفق المادة\r\nالثانية ـ «نص» \u200e85٪\u200f، ISO 9001\u00a0و ﷺ"
    assert structural_findings(text) == []


@pytest.mark.parametrize("char", ["\x00", "\ud800"])
def test_output_that_cannot_be_stored_is_refused_not_a_crash(char):
    claim = {"key": "C1", "statement_ar": "أ", "evidence": [], "entity_wide": False,
             "assessment_ar": "أ", "recommendation_ar": "أ"}  # fmt: skip
    good = {"summary_ar": "أ", "claims": [claim], "text_ar": "نص",
            "reasoning": [{"text_ar": "أ", "refs": ["CL:C1"]}]}  # fmt: skip
    assert parse(json.dumps(good), uuid4).text_ar == "نص"
    with pytest.raises(OutputInvalid):
        parse(json.dumps(good | {"text_ar": f"نص{char}"}), uuid4)
    nodes, issues = parse_proposal(
        json.dumps({"nodes": [{"code": "1", "kind": "criterion", "title_ar": f"أ{char}"}]}), 5
    )
    assert nodes == [] and [i.code for i in issues] == ["invalid_item"]


def test_a_nul_after_the_sniffed_head_of_a_table_is_refused():
    data = ("code,name\n" + "a,b\n" * 20_000 + "x,\x00\n").encode()
    for read in (inspect, read_tables):
        with pytest.raises(FileRejected) as err:
            read(data, "units.csv", LIMITS)
        assert err.value.code == "malformed"


@pytest.mark.parametrize(
    "name", ["../../etc/x.xml", "/abs/x.xml", "C:\\x.xml", "..\\..\\x.xml", "word/../../x.xml"]
)
def test_a_part_with_a_path_name_is_data_only(name, tmp_path, monkeypatch):
    """لا فك إلى القرص أصلاً: اسم الجزء لا يصير مساراً."""
    monkeypatch.chdir(tmp_path)
    parts = {"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<x/>"}
    try:
        inspect(s.package({**parts, name: b"<x/>"}), "a.docx", LIMITS)
    except FileRejected as exc:
        assert exc.code == "malformed"
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.parametrize("resource_id", ["x\x00y", "\ud800", "a\r\nCRITICAL forged", "\u202ex"])
def test_a_decision_row_is_always_storable(resource_id):
    """صف ترفضه القاعدة يعود إلى رأس المخزن كل دورة ويحبس ما بعده: فلا يُبنى أصلاً."""
    entry = Entry.build(
        tenant_id=uuid4(), subject=("user", "u"), action="evidence.read",
        resource=("evidence_item", resource_id), allowed=False, reason_code="no_grant",
        revision=None, document={"id": resource_id}, now=datetime.now(UTC),
    )  # fmt: skip
    assert entry.resource_id is not None and entry.resource_id.startswith("sha256:")

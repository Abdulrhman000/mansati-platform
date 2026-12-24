"""قواعد سجل الأدلة الصافية (T-106؛ DS-07.R011، DS-06.R007، DS-10.R032): الفترات، والتحقق من
المدخلات، والحجب من العقد، وقراءة ملف القيم، وفهرس DuckDB/Polars المعزول عن الملفات والشبكة."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from app.evidence import kpi, model
from app.evidence.api import EvidenceIndex, IndexSettings, context_messages, mask_personal
from app.evidence.index import _frame
from app.integration.tables import Table


@pytest.mark.parametrize(
    ("period", "first", "last"),
    [
        ("2025", date(2025, 1, 1), date(2025, 12, 31)),
        ("2024-Q1", date(2024, 1, 1), date(2024, 3, 31)),
        ("2025-H2", date(2025, 7, 1), date(2025, 12, 31)),
        ("2024-02", date(2024, 2, 1), date(2024, 2, 29)),
    ],
)
def test_period_bounds(period, first, last):
    assert model.period_bounds(period) == (first, last)


@pytest.mark.parametrize(
    "bad", ["25", "2025-Q5", "2025-13", "2025-00", "0000", "0000-01", "٢٠٢٥", "2025-H3"]
)
def test_bad_periods_are_refused(bad):
    with pytest.raises(model.EvidenceInvalid):
        model.period_bounds(bad)


def test_input_helpers():
    assert model.text("  عنوان ", "title_ar", 10) == "عنوان"
    assert model.text(None, "x", 5, required=False) is None
    assert model.text("  ", "x", 5, required=False) is None
    for bad in (None, "", "طويل جداً"):
        with pytest.raises(model.EvidenceInvalid):
            model.text(bad, "x", 5)
    assert model.day("") is None and model.day("2025-01-02") == date(2025, 1, 2)
    with pytest.raises(model.EvidenceInvalid):
        model.day("02/01/2025")
    item = uuid.uuid4()
    assert model.uuid_of(str(item), "id") == item and model.uuid_of(None, "id") is None
    for value, required in (("x", False), (None, True)):
        with pytest.raises(model.EvidenceInvalid):
            model.uuid_of(value, "id", required)
    assert model.decimal_text(" 12.50 ", "v") == "12.50" and model.decimal_text(7, "v") == "7"
    for bad in (True, 1.5, "1,000", "١٢", "1e3"):
        with pytest.raises(model.EvidenceInvalid):
            model.decimal_text(bad, "v")


def test_mask_reads_personal_fields_from_the_contract():
    doc = {
        "id": "x",
        "submitted_by": "u",
        "decided_by": None,
        "title_ar": "ت",
        "extracted_metadata": {
            "kind": "email",
            "from": "a@b",
            "to": ["c@d", "e@f"],
            "subject": "موضوع",
        },
    }
    out = mask_personal(doc)
    assert out["submitted_by"] == "***" and out["decided_by"] is None
    assert out["extracted_metadata"] == {
        "kind": "email",
        "from": "***",
        "to": ["***", "***"],
        "subject": "موضوع",
    }
    assert doc["submitted_by"] == "u"  # النسخة لا تغير الأصل
    assert mask_personal({"extracted_metadata": None})["extracted_metadata"] is None


def _table(*rows):
    return Table("v", tuple(tuple(r) for r in rows))


def test_value_file_is_all_or_nothing_with_arabic_line_errors():
    source = str(uuid.uuid4())
    rows = kpi._parse(
        _table(["الفترة", "القيمة", "الدليل"], ["2024", "5", source], ["", "", ""]), 10
    )
    assert rows == [("2024", "5", uuid.UUID(source))]
    with pytest.raises(model.EvidenceInvalid) as err:
        kpi._parse(
            _table(
                ["period", "value", "source_evidence_item_id"],
                ["x", "1", source],
                ["2024", "y", source],
                ["2025", "1", "z"],
            ),
            2,
        )
    assert err.value.total == 3 and [e["line"] for e in err.value.errors] == [2, 3]
    for table, code in (
        (_table(), "empty_table"),
        (_table(["period", "value"]), "missing_column"),
        (_table(["period", "value", "الدليل"]), "empty_table"),
    ):
        with pytest.raises(model.EvidenceInvalid) as err:
            kpi._parse(table, 5)
        assert err.value.code == code


def _index(rows, periods=()):
    import polars as pl

    return EvidenceIndex(
        _frame(rows),
        pl.DataFrame(
            list(periods), schema={"id": pl.String, "start": pl.Date, "end": pl.Date}, orient="row"
        ),
    )


def _row(key="FW:1.1", status="approved", current=True, media="image/png", suspended=False):
    return (
        str(uuid.uuid4()),
        key,
        str(uuid.uuid4()),
        None,
        None,
        "file",
        media,
        10,
        status,
        current and status == "approved",
        current and status == "approved" and not suspended,
        date(2025, 1, 1),
        None,
        False,
        None,
    )


def test_index_counts_only_current_approved_without_a_query_engine():
    rows = [_row(), _row(status="draft"), _row(current=False), _row(suspended=True)]
    index = _index([*rows, _row(key="FW:1.2")])
    assert len(index) == 5 and index.keys() == ["FW:1.1", "FW:1.2"]
    summary = index.summary("FW:1.1")
    assert summary["total"] == 4 and summary["counted"] == 1
    assert len(index.restrict(["FW:1.2"])) == 1
    assert [r["media_type"] for r in index.approved_refs("FW:1.1", 5)] == ["image/png"]
    # لا محرك استعلام في الفهرس (Q-281): تعابير Polars ثابتة، فلا SQL ولا قراءة ملف ممكنة منه.
    assert not hasattr(index, "_db")


def test_context_messages_carry_metadata_only():
    messages = context_messages({"criterion_key": "FW:1.1", "total": 1}, [{"id": "x"}])
    assert [m["role"] for m in messages] == ["system", "user"]
    assert "<evidence_index>" in messages[1]["content"]


def test_index_settings_from_defaults():
    settings = IndexSettings.from_defaults()
    assert settings.max_items >= 1000 and settings.budget_seconds > 0

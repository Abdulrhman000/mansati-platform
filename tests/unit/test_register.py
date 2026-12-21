"""T-110: المصفوفة الأساسية للسجل (C26؛ DS-05.R001، DS-05.R006): اختيار حتمي صحيح."""

import copy
import itertools
import json
from pathlib import Path

import pytest

from app.drafting.text_gate.gate import default_gate
from app.organization.api import Graph, Person
from app.organization.labels import LEADERSHIP_AR
from app.register.api import (
    MatrixError,
    RegisterUnresolved,
    audience_of,
    choose,
    load_matrix,
    parse_matrix,
)
from app.register.matrix import AUDIENCE_LEVELS, MATRIX_PATH, SITUATIONS
from app.shared.contracts import load_schema

TOP, HEAD, STAFF = "top_leadership", "department_head", "executive_staff"
WIN, WARN = "achievement", "early_warning"

# الجدول المتوقع كاملاً: (نوع المستند، الجمهور، الموقف) ← (السجل، الموقف) أو رمز الرفض.
# مكتوب صراحة لا مشتق من المصفوفة، وما ليس فيه يُفحص أنه رفض.
EXPECTED = {
    ("award_submission", None, None): (TOP, WIN),
    ("award_submission", None, WIN): (TOP, WIN),
    ("award_submission", TOP, None): (TOP, WIN),
    ("award_submission", TOP, WIN): (TOP, WIN),
    ("leadership_report", None, WIN): (TOP, WIN),
    ("leadership_report", None, WARN): (TOP, WARN),
    ("leadership_report", TOP, WIN): (TOP, WIN),
    ("leadership_report", TOP, WARN): (TOP, WARN),
    ("early_warning_report", TOP, None): (TOP, WARN),
    ("early_warning_report", TOP, WARN): (TOP, WARN),
    ("early_warning_report", HEAD, None): (HEAD, WARN),
    ("early_warning_report", HEAD, WARN): (HEAD, WARN),
}


def raw() -> dict:
    return json.loads(MATRIX_PATH.read_text(encoding="utf-8"))


def test_every_combination_gives_the_expected_register_or_a_refusal() -> None:
    types = ("award_submission", "leadership_report", "early_warning_report")
    assert set(load_matrix().document_types) == set(types)
    space = itertools.product(types, (None, *AUDIENCE_LEVELS), (None, *SITUATIONS))
    for kind, audience, situation in space:
        expected = EXPECTED.get((kind, audience, situation))
        if expected is None:
            with pytest.raises(RegisterUnresolved):
                choose(kind, audience_level=audience, situation=situation)
            continue
        result = choose(kind, audience_level=audience, situation=situation)
        assert (result.register, result.situation) == expected, (kind, audience, situation)
        assert result == choose(kind, audience_level=audience, situation=situation)


def test_every_cell_is_reachable_with_its_own_stance_and_alarm_tone() -> None:
    doc = raw()
    doc["document_types"]["open"] = {"label_ar": "مفتوح", "audience": None, "situation": None}
    matrix = parse_matrix(doc)
    found = {(a, s): choose("open", audience_level=a, situation=s, matrix=matrix)
             for a in (TOP, HEAD) for s in (WIN, WARN)}  # fmt: skip
    assert len({c.stance_ar for c in found.values()}) == 4
    assert {k for k, c in found.items() if c.alarm_tone_ar} == {(TOP, WARN), (HEAD, WARN)}
    assert found[TOP, WARN].opening_ar == doc["audiences"][TOP]["opening_ar"]
    assert found[HEAD, WIN].formality_ar == doc["audiences"][HEAD]["formality_ar"]


@pytest.mark.parametrize(
    ("kind", "audience", "situation", "reason"),
    [
        ("memo", TOP, WIN, "unknown_document_type"),
        ("early_warning_report", None, None, "audience_missing"),
        ("early_warning_report", "ceo", None, "audience_unknown"),
        ("early_warning_report", STAFF, None, "audience_not_built"),
        ("early_warning_report", "customer", None, "audience_not_built"),
        ("award_submission", HEAD, None, "audience_conflict"),
        ("leadership_report", None, None, "situation_missing"),
        ("leadership_report", None, "crisis", "situation_unknown"),
        ("leadership_report", None, "request", "situation_not_built"),
        ("leadership_report", None, "escalation", "situation_not_built"),
        ("award_submission", None, WARN, "situation_conflict"),
    ],
)
def test_refusal_has_a_stable_reason_and_an_arabic_message(
    kind: str, audience: str | None, situation: str | None, reason: str
) -> None:
    with pytest.raises(RegisterUnresolved, match="[ء-ي]") as caught:
        choose(kind, audience_level=audience, situation=situation)
    assert caught.value.reason == reason


def graph() -> Graph:
    levels = {"P-1": TOP, "P-2": HEAD, "P-3": STAFF, "P-4": None}
    return Graph(people={c: Person(c, "اسم", leadership_level=v) for c, v in levels.items()})


def test_audience_comes_from_the_org_graph() -> None:
    for code, expected in (("P-1", TOP), ("P-2", HEAD)):
        audience = audience_of(graph(), code)
        assert choose("early_warning_report", audience_level=audience).register == expected
    assert audience_of(graph(), "P-3") == STAFF
    for code, reason in (("P-4", "audience_missing"), ("P-9", "unknown_person")):
        with pytest.raises(RegisterUnresolved) as caught:
            audience_of(graph(), code)
        assert caught.value.reason == reason


def test_values_match_the_contracts_and_the_org_labels() -> None:
    assert set(AUDIENCE_LEVELS) <= set(
        load_schema("skill-manifest")["properties"]["register"]["enum"]
    )
    levels = load_schema("person-profile")["properties"]["leadership_level"]["enum"]
    assert {v for v in levels if v} <= set(AUDIENCE_LEVELS)
    for level, audience in load_matrix().audiences.items():
        assert audience.label_ar == LEADERSHIP_AR[level]


@pytest.mark.parametrize("market", ["ae", "sa"])
def test_matrix_texts_pass_the_text_gate(market: str) -> None:
    doc = raw()
    entries = [*doc["audiences"].values(), *doc["situations"].values(), *doc["cells"],
               *doc["document_types"].values()]  # fmt: skip
    texts = [v for e in entries for k, v in e.items() if k.endswith("_ar") and v]
    assert len(texts) > 20
    for text in texts:
        assert default_gate(market).check(text).findings == (), text


def _set(path: tuple, value: object):  # type: ignore[no-untyped-def]
    def change(doc: dict) -> None:
        for key in path[:-1]:
            doc = doc[key]
        doc[path[-1]] = value

    return change


@pytest.mark.parametrize(
    "change",
    [
        _set(("format_version",), 2),
        _set(("version",), 0),
        _set(("version",), True),
        _set(("audiences",), []),
        _set(("audiences",), {}),
        _set(("audiences", STAFF), {}),
        _set(("audiences", TOP, "opening_ar"), " "),
        _set(("audiences", TOP, "closing_ar"), "س" * 301),
        _set(("situations", "request"), {"label_ar": "طلب"}),
        _set(("cells",), {}),
        _set(("cells", 0, "audience"), STAFF),
        _set(("cells", 0, "audience"), []),
        _set(("cells", 1, "situation"), WIN),
        _set(("cells", 1, "alarm_tone_ar"), None),
        lambda doc: doc["cells"].pop(),
        _set(("document_types", "award_submission", "audience"), STAFF),
        _set(("document_types", "award_submission", "situation"), ["achievement"]),
    ],
)
def test_malformed_matrix_is_refused(change) -> None:  # type: ignore[no-untyped-def]
    doc = copy.deepcopy(raw())
    change(doc)
    with pytest.raises(MatrixError):
        parse_matrix(doc)


def test_matrix_must_be_an_object_without_duplicate_keys(tmp_path: Path) -> None:
    with pytest.raises(MatrixError):
        parse_matrix([])
    path = tmp_path / "m.json"
    path.write_text('{"version": 1, "version": 2}', encoding="utf-8")
    with pytest.raises(MatrixError, match="مكرر"):
        load_matrix.__wrapped__(path)

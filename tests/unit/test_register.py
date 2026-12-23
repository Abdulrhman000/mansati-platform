"""T-110 و T-206: مصفوفة السجل (C26؛ DS-05.R001، DS-05.R006): السجلات والمواقف الأربعة، واختيار
حتمي صحيح."""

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
CUSTOMER = "customer"
WIN, WARN, ASK, RAISE = "achievement", "early_warning", "request", "escalation"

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
    # T-206: السجلات والمواقف الباقية، وبطاقة التبرير. المتعامل لا يصله مستند داخلي.
    ("leadership_report", None, ASK): (TOP, ASK),
    ("leadership_report", None, RAISE): (TOP, RAISE),
    ("leadership_report", TOP, ASK): (TOP, ASK),
    ("leadership_report", TOP, RAISE): (TOP, RAISE),
    ("early_warning_report", STAFF, None): (STAFF, WARN),
    ("early_warning_report", STAFF, WARN): (STAFF, WARN),
    ("justification_card", TOP, WIN): (TOP, WIN),
    ("justification_card", TOP, WARN): (TOP, WARN),
    ("justification_card", TOP, ASK): (TOP, ASK),
    ("justification_card", TOP, RAISE): (TOP, RAISE),
    ("justification_card", HEAD, WIN): (HEAD, WIN),
    ("justification_card", HEAD, WARN): (HEAD, WARN),
    ("justification_card", HEAD, ASK): (HEAD, ASK),
    ("justification_card", HEAD, RAISE): (HEAD, RAISE),
    ("justification_card", STAFF, WIN): (STAFF, WIN),
    ("justification_card", STAFF, WARN): (STAFF, WARN),
    ("justification_card", STAFF, ASK): (STAFF, ASK),
    ("justification_card", STAFF, RAISE): (STAFF, RAISE),
    # T-207: تقارير مثبتة الموقف، والمتلقي يُسمى دائماً.
    **{(kind, who, asked): (who, pinned)
       for kind, pinned in (("return_certificate", WIN), ("quarterly_saving_summary", WIN),
                            ("zb_portfolio_report", ASK))
       for who in (TOP, HEAD, STAFF) for asked in (None, pinned)},
}  # fmt: skip


def raw() -> dict:
    return json.loads(MATRIX_PATH.read_text(encoding="utf-8"))


def test_every_combination_gives_the_expected_register_or_a_refusal() -> None:
    types = ("award_submission", "leadership_report", "early_warning_report", "justification_card",
             "return_certificate", "quarterly_saving_summary", "zb_portfolio_report")  # fmt: skip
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
             for a in AUDIENCE_LEVELS for s in SITUATIONS}  # fmt: skip
    assert len({c.stance_ar for c in found.values()}) == 16
    assert {s for (_, s), c in found.items() if c.alarm_tone_ar} == {WARN, RAISE}
    assert sum(c.alarm_tone_ar is not None for c in found.values()) == 8
    assert {c.matrix_source for c in found.values()} == {"platform"}
    assert found[TOP, WARN].opening_ar == doc["audiences"][TOP]["opening_ar"]
    assert found[HEAD, WIN].formality_ar == doc["audiences"][HEAD]["formality_ar"]


@pytest.mark.parametrize(
    ("kind", "audience", "situation", "reason"),
    [
        ("memo", TOP, WIN, "unknown_document_type"),
        ("early_warning_report", None, None, "audience_missing"),
        ("early_warning_report", "ceo", None, "audience_unknown"),
        ("early_warning_report", CUSTOMER, None, "audience_conflict"),
        ("justification_card", CUSTOMER, ASK, "audience_conflict"),
        ("justification_card", STAFF, None, "situation_missing"),
        ("award_submission", HEAD, None, "audience_conflict"),
        ("leadership_report", None, None, "situation_missing"),
        ("leadership_report", None, "crisis", "situation_unknown"),
        ("award_submission", None, WARN, "situation_conflict"),
    ],
)
def test_refusal_has_a_stable_reason_and_an_arabic_message(
    kind: str, audience: str | None, situation: str | None, reason: str
) -> None:
    with pytest.raises(RegisterUnresolved, match="[ء-ي]") as caught:
        choose(kind, audience_level=audience, situation=situation)
    assert caught.value.reason == reason


def test_a_matrix_without_a_level_or_a_situation_refuses_it() -> None:
    """مصفوفة أضيق صحيحة البنية، وما ليس فيها يُرفض ولا يُستبدل بأقرب سجل."""
    doc = raw()
    del doc["audiences"][STAFF], doc["situations"][RAISE]
    doc["cells"] = [c for c in doc["cells"]
                    if c["audience"] != STAFF and c["situation"] != RAISE]  # fmt: skip
    matrix = parse_matrix(doc)
    for audience, situation, reason in ((STAFF, ASK, "audience_not_built"),
                                        (HEAD, RAISE, "situation_not_built")):  # fmt: skip
        with pytest.raises(RegisterUnresolved) as caught:
            choose("justification_card", audience_level=audience, situation=situation,
                   matrix=matrix)  # fmt: skip
        assert caught.value.reason == reason


def graph() -> Graph:
    levels = {"P-1": TOP, "P-2": HEAD, "P-3": STAFF, "P-4": None}
    return Graph(people={c: Person(c, "اسم", leadership_level=v) for c, v in levels.items()})


def test_audience_comes_from_the_org_graph() -> None:
    for code, expected in (("P-1", TOP), ("P-2", HEAD), ("P-3", STAFF)):
        audience = audience_of(graph(), code)
        assert choose("early_warning_report", audience_level=audience).register == expected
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
        assert audience.label_ar == {**LEADERSHIP_AR, CUSTOMER: "متعامل"}[level]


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
        _set(("audiences", TOP, "closing_ar"), "سطر\nوسطر"),
        _set(("audiences", "citizen"), {}),
        _set(("situations", "crisis"), {"label_ar": "أزمة"}),
        _set(("cells",), {}),
        _set(("cells", 0, "audience"), STAFF),
        _set(("cells", 0, "audience"), []),
        _set(("cells", 1, "situation"), WIN),
        _set(("cells", 1, "alarm_tone_ar"), None),
        lambda doc: doc["cells"].pop(),
        _set(("document_types", "award_submission", "audience"), "ceo"),
        _set(("document_types", "early_warning_report", "audience"), CUSTOMER),
        _set(("document_types", "early_warning_report", "internal"), "yes"),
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

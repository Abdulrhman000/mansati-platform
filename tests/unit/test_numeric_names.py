"""T-109-cont و T-109-cont2: أسماء فيها أرقام يتخطاها المدقق الرقمي بنصها بعد تطبيع الأرقام والحالة
(C7؛ Q-231، Q-232، Q-243؛ DS-01.R004)."""

from uuid import uuid4

import pytest
import yaml

from app.drafting import api
from app.drafting.text_gate import numeric_names as nn
from app.drafting.text_gate.provenance import NumericAuditor
from app.drafting.text_gate.ruleset import RulesetError
from tests.unit.test_numeric_auditor import KPI, SA, TENANT, Ledger, ev

NAMES = nn.load_names()


def audit(text: str):
    return NumericAuditor(Ledger(), 40, NAMES).audit(TENANT, text)


def test_owner_examples_are_listed():
    for name in ("رؤية 2030", "ISO 9001", "GEM 2.1", "منظومة أبوظبي للأداء والتميز الحكومي 2026",
                 "EFQM 2025"):  # fmt: skip
        assert name in NAMES.names


@pytest.mark.parametrize("name", NAMES.names)
def test_every_listed_name_is_exempt(name):
    report = audit(f"تعمل الجهة وفق {name} في خطتها.")
    assert report.findings == () and report.citations == ()
    assert report.exempted and all(t.text in name for t in report.exempted)


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("ضمن رؤية 2030 و2031", ["2031"]),  # رقم مجاور للاسم يبقى رقماً
        ("رؤية 2030 2031", ["2031"]),
        ("بلغ 86% ضمن رؤية 2030", ["86%"]),
        ("رؤية 20301", ["20301"]),  # ليس الاسم
        ("رؤية2030", ["2030"]),
        ("رؤية 2030م", ["2030"]),
        ("ISO 90010", ["90010"]),
        ("iso 9001", []),  # الحالة اللاتينية لا تُعتبر (Q-243)
        ("رؤية ٢٠٣٠", []),  # الأرقام العربية الهندية (Q-243)
        ("رؤية ۲۰۳۰", []),
        ("رؤية ٢٠٣٠١", ["٢٠٣٠١"]),
        ("رؤيه 2030", ["2030"]),  # الحروف العربية بنصها
        ("ISO ٩٠٠١:٢٠١٥ و gem ٢٫١", []),
        ("iso 9002", ["9002"]),
        ("GEM 2.1.5", ["2.1.5"]),
        ("ISO 9001:2016", ["2016"]),
        ("2030", ["2030"]),
        ("لرؤية 2030 و ISO 9001:2015 وGEM  2.1", []),  # سوابق متصلة ومسافتان
    ],
)
def test_only_numbers_inside_an_exact_name_are_skipped(text, flagged):
    assert [f.text for f in audit(text).findings] == flagged
    assert all(f.code == "PC-001" for f in audit(text).findings)


def test_a_marker_after_a_name_does_not_reach_back():
    assert [f.text for f in audit(f"بلغ 86% ضمن رؤية 2030 {ev(KPI)}").findings] == ["86%"]
    assert audit(f"بلغ 86% {ev(KPI)} ضمن رؤية 2030").findings == ()


def test_decision_marker_alone_still_does_not_attribute():
    """Q-232: وسم DR وحده لا يسند رقماً، والاستثناء لا يغيّر ذلك."""
    assert [f.code for f in audit(f"86 [[DR:{uuid4()}]] ضمن رؤية 2030").findings] == ["PC-001"]


def test_gates_use_the_listed_names_by_default():
    outcome = api.run_gates(TENANT, "تعمل الجهة وفق رؤية 2030.", Ledger(), SA)
    assert outcome.provenance.findings == () and outcome.next_state == "awaiting_review"
    blocked = api.run_gates(TENANT, "رؤية 2030 بنسبة 40%.", Ledger(), SA)
    assert blocked.next_state == "provenance_failed"


@pytest.mark.parametrize(
    "text",
    ["تعمل الجهة وفق رؤية ٢٠٣٠.", "تعمل الجهة وفق iso 9001.", "وفق Iso ٩٠٠١ و EFQM ٢٠٢٥."],
)
def test_normalized_names_pass_the_gates(text):
    """قبول Q-243: «رؤية ٢٠٣٠» و «iso 9001» لا تحجب."""
    outcome = api.run_gates(TENANT, text, Ledger(), SA)
    assert outcome.provenance.findings == () and outcome.provenance.exempted


@pytest.mark.parametrize(
    ("name", "variant"),
    [("رؤية 2030", "رؤية ٢٠٣٠"), ("ISO 9001", "iso 9001"), ("GEM 2.1", "gem ۲٫۱")],
)
def test_fold_is_the_comparison_key(name, variant):
    assert nn.fold(name) == nn.fold(variant)


def test_no_names_exempts_nothing():
    empty = nn.compile_names(1, ())
    assert empty.spans("رؤية 2030") == []
    assert [
        f.text for f in NumericAuditor(Ledger(), 40, empty).audit(TENANT, "رؤية 2030").findings
    ] == ["2030"]


def _doc(**overrides):
    return {
        "format_version": 1,
        "version": 1,
        "names": [{"name": "أ 1", "source": "س"}],
        **overrides,
    }


@pytest.mark.parametrize(
    "document",
    [
        None,
        _doc(format_version=2),
        _doc(names="أ"),
        _doc(version="1"),
        _doc(names=["أ 1"]),
        _doc(names=[{"name": "أ 1"}]),
        _doc(names=[{"name": "أ", "source": "س"}]),  # بلا رقم
        _doc(names=[{"name": " أ 1", "source": "س"}]),
        _doc(names=[{"name": "أ 1", "source": " "}]),
        _doc(names=[{"name": "أ 1", "source": "س"}, {"name": "أ 1", "source": "س"}]),
        _doc(names=[{"name": "ISO 1", "source": "س"}, {"name": "iso ١", "source": "س"}]),
    ],
)
def test_invalid_names_file_is_rejected(document):
    with pytest.raises(RulesetError):
        nn.parse_names(document)


def test_names_file_rejects_duplicate_keys(tmp_path):
    path = tmp_path / "n.yaml"
    path.write_text(yaml.safe_dump(_doc(), allow_unicode=True) + "version: 2\n", encoding="utf-8")
    with pytest.raises(RulesetError):
        nn.load_names.__wrapped__(path)

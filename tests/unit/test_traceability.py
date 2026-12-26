"""T-402: قواعد ربط المتطلب بمهمته في `deep-specs/_build/build.py`."""

import importlib.util
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[2] / "docs/architecture/deep-specs/_build/build.py"
_spec = importlib.util.spec_from_file_location("deep_specs_build", BUILD)
assert _spec and _spec.loader
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

LEDGER = {"K-01": ("بند", "V1.0"), "K-02": ("بند", "V1.0 جزء · V1.3 جزء")}


def _task(status=None, *releases):
    return {"versions": set(releases or ("V1.0",)), "status": status}


def _row(*tasks, condition="", impl="لم يبدأ", verif="غير مثبت", basis="مستنتج", evidence=""):
    return {
        "tasks": list(tasks),
        "condition": condition,
        "impl": impl,
        "verif": verif,
        "release": "لم يصدر",
        "basis": basis,
        "evidence": evidence,
    }


def _errors(**changes):
    """سجل من بندين سليمين، مع تغيير صف أو مهمة."""
    tasks = {"T-001": _task("مدموج (Q-1)"), "T-002": _task(), "T-003": _task(None, "V1.3")}
    rows = {"K-01": _row("T-001", impl="مبني"), "K-02": _row("T-002", "T-003")}
    tasks.update(changes.get("tasks", {}))
    rows.update(changes.get("rows", {}))
    return build.trace_errors(LEDGER, tasks, rows)


def test_clean_register_passes():
    assert _errors() == []


def test_item_without_task_or_condition_is_named():
    assert _errors(rows={"K-01": _row()}) == ["K-01: بلا مهمة ولا شرط تأجيل ولا قرار إلغاء"]
    assert _errors(rows={"K-01": _row(condition="يُفتح مع أول عميل")}) == []


def test_item_missing_from_the_register_is_named():
    (error,) = build.trace_errors({"K-09": ("بند", "V1.0")}, {}, {})
    assert error.startswith("K-09: بلا صف")


def test_unknown_task_and_unknown_requirement_are_named():
    assert "K-01: يذكر مهمة غير معروفة T-999" in _errors(rows={"K-01": _row("T-999")})
    (error,) = _errors(rows={"K-99": _row("T-002")})
    assert error.startswith("K-99: متطلب غير موجود") and "T-002" in error


def test_closed_task_with_an_unfinished_item_needs_a_follow_up():
    (error,) = _errors(rows={"K-01": _row("T-001", impl="جزئي")})
    assert error.startswith("K-01: أُغلقت مهامه (T-001)")
    assert _errors(rows={"K-01": _row("T-001", "T-002", impl="جزئي")}) == []
    assert _errors(rows={"K-01": _row("T-001", impl="جزئي", condition="V1.0: ينتظر قراراً")}) == []


def test_task_of_a_later_release_does_not_hide_an_unfinished_release():
    tasks = {"T-002": _task("مدموج")}
    (error,) = _errors(tasks=tasks, rows={"K-02": _row("T-002", "T-003", impl="جزئي")})
    assert error.startswith("K-02: أُغلقت مهامه")


def test_every_ledger_release_needs_a_task_or_condition():
    assert _errors(rows={"K-02": _row("T-002")}) == ["K-02: موعد V1.3 في السجل بلا مهمة ولا شرط"]


@pytest.mark.parametrize("text", ["مدموج. المتبقي: الشاشة", "الجزء الأول مدموج (Q-2)"])
def test_closed_task_that_states_a_remainder_must_name_its_follow_up(text):
    (error,) = _errors(tasks={"T-001": _task(text)})
    assert error.startswith("T-001: مغلقة")
    assert _errors(tasks={"T-001": _task(text + "، وهو في T-002")}) == []


def test_proven_needs_a_manual_check_and_evidence():
    (error,) = _errors(rows={"K-01": _row("T-001", impl="مبني", verif="مثبت")})
    assert "مثبت" in error
    proven = _row("T-001", impl="مبني", verif="مثبت", basis="مفحوص", evidence="tests/unit/x.py")
    assert _errors(rows={"K-01": proven}) == []


def test_split_task_closes_only_with_all_its_parts(tmp_path):
    plan = tmp_path / "plan.md"
    text = (
        "| # | المهمة |\n|---|---|\n| T-019 | الدخول |\n\n"
        "| المهمة | الحالة | PR |\n|---|---|---|\n| T-019a | مدموج | — |\n| T-019b | {} | — |\n"
    )
    plan.write_bytes(text.format("مدموج").encode())
    assert build.is_closed(build.load_tasks([plan])[0]["T-019"])
    plan.write_bytes(text.format("ينتظر المراجعة").encode())
    assert not build.is_closed(build.load_tasks([plan])[0]["T-019"])


def test_requirement_release_must_match_the_ledger_unless_pending():
    req = {"id": "DS-01.R001", "ver": "V1.1", "ledger": ["K-01"]}
    (error,) = build.release_errors([req], LEDGER)
    assert "DS-01.R001" in error and "K-01" in error
    # القيمة السابقة بين القوسين ليست موعداً سارياً
    assert build.release_errors([req], {"K-01": ("بند", "V1.0 _(كان: V1.1)_")})
    assert not build.release_errors([req], {"K-01": ("بند", "V1.0 _(موعد معلق: Q-360)_")})


# قرار المالك 8: تسعة بنود من V1.0 كانت بلا مهمة.
@pytest.mark.parametrize(
    ("item", "task"),
    [
        ("M-15", "T-436"),
        ("G-09", "T-440"),
        ("B-07", "T-441"),
        ("B-06", "T-442"),
        ("G-28", "T-457"),
        ("G-29", "T-458"),
        ("G-11", "T-483"),
        ("A-09", "T-483"),
        ("M-16", "T-484"),
    ],
)
def test_items_that_had_no_task_now_have_one(item, task):
    rows, errors = build.load_trace()
    tasks, _ = build.load_tasks()
    assert not errors
    assert task in rows[item]["tasks"]
    assert "V1.0" in tasks[task]["versions"]


def test_the_repository_register_is_clean():
    ledger = build.load_ledger()
    tasks, task_errors = build.load_tasks()
    rows, row_errors = build.load_trace()
    assert task_errors + row_errors + build.trace_errors(ledger, tasks, rows) == []
    assert not [x for x, r in rows.items() if r["verif"] == "مثبت" and r["basis"] != "مفحوص"]

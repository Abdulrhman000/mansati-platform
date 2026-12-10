"""T-010: أمر ``certify`` لأداة G2: عتبة A4 عند الحد، ولا كتابة آلية في ملف التوجيه (DS-05.R007)."""

from __future__ import annotations

import csv
import shutil
from fractions import Fraction

import pytest
import yaml

from app.model_gateway.g2 import __main__ as cli
from app.model_gateway.g2.certify import (
    ScoresError,
    Threshold,
    Verdict,
    candidate_outcomes,
    evaluate,
    proposed_changes,
    read_scores,
)
from app.model_gateway.g2.run import COLUMNS, RUBRIC
from app.model_gateway.routing import ROUTING_PATH, ChainEntry, load_routing
from app.shared.config import load_defaults

# عتبة A4 بلا حد أدنى للفقرات كي تُختبر الحدود بعدد صغير
A4 = Threshold(1, 5, Fraction(4), Fraction(4, 5), 1)
LOCAL = ChainEntry("local", "local-instruct")


def row(pid, scores, *, register="customer", entry=LOCAL, status="generated"):
    values = dict.fromkeys(COLUMNS, "")
    values.update(
        paragraph_id=pid,
        register=register,
        adapter=entry.adapter,
        model=entry.model,
        status=status,
        output="نص" if status == "generated" else "",
    )
    values.update(zip(RUBRIC, (str(s) for s in scores), strict=True))
    return values


def write(tmp_path, rows, name="scores.csv"):
    path = tmp_path / name
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def five(passing, failing=0, **kwargs):
    """فقرات بمتوسط 4 تماماً (ناجحة عند الحد) وأخرى بمتوسط 3.8 (راسبة تحت الحد)."""
    rows = [row(f"p{i}", [4, 4, 4, 4, 4], **kwargs) for i in range(passing)]
    rows += [row(f"f{i}", [4, 4, 4, 4, 3], **kwargs) for i in range(failing)]
    return rows


def test_threshold_comes_from_defaults_with_its_a4_source():
    defaults = load_defaults()
    threshold = Threshold.from_defaults(defaults)
    assert (threshold.pass_score, threshold.pass_ratio) == (Fraction(4), Fraction(4, 5))
    assert (threshold.score_min, threshold.score_max, threshold.min_paragraphs) == (1, 5, 30)
    for key in ("pass_score", "pass_ratio", "score_max"):
        assert "A4" in defaults[f"g2.{key}"].source


def test_mean_exactly_at_pass_score_passes_and_just_below_fails():
    (verdict,) = evaluate(five(1), A4)
    assert (verdict.passed, verdict.outcome) == (1, "pass")
    (verdict,) = evaluate(five(0, 1), A4)
    assert (verdict.passed, verdict.outcome) == (0, "fail")


def test_ratio_exactly_at_pass_ratio_passes():
    (verdict,) = evaluate(five(4, 1), A4)  # 4/5 = 80%
    assert (verdict.paragraphs, verdict.passed, verdict.outcome) == (5, 4, "pass")


def test_ratio_just_below_pass_ratio_fails():
    (verdict,) = evaluate(five(7, 2), A4)  # 7/9 < 80%
    assert verdict.outcome == "fail"


def test_rows_without_output_count_as_failed_paragraphs():
    rows = five(4) + [row("x", [""] * 5, status="no_eligible_adapter")]
    (verdict,) = evaluate(rows, A4)
    assert (verdict.paragraphs, verdict.passed, verdict.outcome) == (5, 4, "pass")
    rows.append(row("y", [""] * 5, status="drafting_pending"))
    assert evaluate(rows, A4)[0].outcome == "fail"  # 4/6


def test_fewer_paragraphs_than_the_roadmap_minimum_is_insufficient():
    strict = Threshold(1, 5, Fraction(4), Fraction(4, 5), 30)
    (verdict,) = evaluate(five(29), strict)
    assert verdict.outcome == "insufficient"
    assert evaluate(five(30), strict)[0].outcome == "pass"


def test_arabic_indic_digits_are_read():
    (verdict,) = evaluate([row("p1", ["٥", "٤", "٤", "٤", "٣"])], A4)
    assert verdict.outcome == "pass"


@pytest.mark.parametrize("bad", ["", "0", "6", "4.5", "x", "-1"])
def test_missing_or_out_of_range_scores_refuse_a_verdict(bad):
    with pytest.raises(ScoresError, match="السطر 2"):
        evaluate([row("p1", [4, 4, bad, 4, 4])], A4)


def test_duplicate_and_empty_inputs_are_refused():
    with pytest.raises(ScoresError):
        evaluate([], A4)
    with pytest.raises(ScoresError, match="مكررة"):
        evaluate(five(1) + five(1), A4)


def test_candidate_passes_only_if_every_register_passes():
    verdicts = [
        Verdict(LOCAL, "customer", 30, 30, "pass"),
        Verdict(LOCAL, "top_leadership", 30, 30, "pass"),
        Verdict(ChainEntry("a", "b"), "customer", 30, 30, "pass"),
        Verdict(ChainEntry("a", "b"), "top_leadership", 30, 1, "fail"),
        Verdict(ChainEntry("c", "d"), "customer", 30, 30, "pass"),
        Verdict(ChainEntry("c", "d"), "top_leadership", 3, 3, "insufficient"),
    ]
    assert candidate_outcomes(verdicts) == {
        LOCAL: "pass",
        ChainEntry("a", "b"): "fail",
        ChainEntry("c", "d"): "insufficient",
    }


def test_changes_are_proposed_only_where_the_value_differs():
    routing = load_routing("development")
    assert proposed_changes({LOCAL: "pass"}, routing) == [(LOCAL, False, True)]
    assert proposed_changes({LOCAL: "fail"}, routing) == []
    assert proposed_changes({LOCAL: "insufficient"}, routing) == []
    with pytest.raises(ScoresError, match="غير معرّف"):
        proposed_changes({ChainEntry("x", "y"): "pass"}, routing)


def test_scores_file_without_the_tool_columns_is_refused(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("paragraph_id,register\np1,customer\n", encoding="utf-8")
    with pytest.raises(ScoresError, match="أعمدة ناقصة"):
        read_scores(path)
    with pytest.raises(ScoresError):
        read_scores(tmp_path / "missing.csv")


# --- سطر الأوامر: لا كتابة آلية ---


def certify(tmp_path, rows, capsys):
    routing_path = tmp_path / "model-routing.yaml"
    shutil.copyfile(ROUTING_PATH, routing_path)
    before = (routing_path.read_bytes(), routing_path.stat().st_mtime_ns)
    scores = write(tmp_path, rows)
    files_before = sorted(p.name for p in tmp_path.iterdir())
    code = cli.main(["certify", "--scores", str(scores), "--routing", str(routing_path)], env={})
    assert (routing_path.read_bytes(), routing_path.stat().st_mtime_ns) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == files_before
    return code, capsys.readouterr()


def test_certify_prints_the_exact_change_and_writes_nothing(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(
        cli, "Threshold", type("T", (), {"from_defaults": staticmethod(lambda d: A4)})
    )
    code, out = certify(tmp_path, five(4, 1), capsys)
    assert code == 0
    assert "local/local-instruct  customer: 4/5  ← ناجح" in out.out
    snippet = out.out.split("يطبقه إنسان بمراجعة وإيداع):\n", 1)[1]
    change = yaml.safe_load(snippet)
    assert change == {"adapters": {"local": {"models": {"local-instruct": {"g2_certified": True}}}}}
    assert "# كانت false" in snippet
    assert (
        load_routing("development", tmp_path / "model-routing.yaml").model(LOCAL).g2_certified
        is False
    )


def test_certify_with_the_shipped_minimum_reports_insufficient(tmp_path, capsys):
    code, out = certify(tmp_path, five(3), capsys)  # الفقرات الثلاث المشحونة < 30
    assert code == 0
    assert "غير كافٍ" in out.out
    assert "لا تغيير مقترح" in out.out


def test_certify_refuses_incomplete_scores(tmp_path, capsys):
    code, out = certify(tmp_path, [row("p1", [4, "", 4, 4, 4])], capsys)
    assert code == 2
    assert "لا حكم" in out.err


def test_certify_fails_closed_on_an_invalid_routing_file(tmp_path, capsys):
    scores = write(tmp_path, five(1))
    code = cli.main(["certify", "--scores", str(scores), "--routing", str(tmp_path / "no.yaml")])
    assert code == 1
    assert "ملف التوجيه" in capsys.readouterr().err


def test_certify_module_never_opens_a_file_for_writing():
    from pathlib import Path

    import app.model_gateway.g2.certify as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    for forbidden in ("write_text", "write_bytes", '"w"', "'w'", "safe_dump", "yaml.dump"):
        assert forbidden not in source

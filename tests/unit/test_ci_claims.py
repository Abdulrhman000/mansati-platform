"""T-003: فحص الادعاءات المطلقة (CLAUDE.md §3.2)."""

from pathlib import Path

import pytest

from scripts.ci import check_claims

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "line",
    [
        "دقة 100% في الحساب",  # claims-check: allow
        "دقة 100 % في الحساب",  # claims-check: allow
        "صفر هلوسة",  # claims-check: allow
        "النظام متوافق مع المعيار",  # claims-check: allow
        "نتائج مضمونة",  # claims-check: allow
        "Results are guaranteed",  # claims-check: allow
        "zero-hallucination drafting",  # claims-check: allow
        "fully compliant platform",  # claims-check: allow
    ],
)
def test_absolute_claims_are_detected(line):
    assert check_claims.scan_text(line)


@pytest.mark.parametrize(
    "line",
    ["تغطية 90% هدف مقيس", "نسبة القرارات الحتمية تُقاس", "توافق الأرقام مع الدليل"],
)
def test_measured_wording_passes(line):
    assert check_claims.scan_text(line) == []


def test_allow_pragma_exempts_a_line():
    text = "a 100% b  # claims-check: allow\nc 100% d\n"  # claims-check: allow
    assert check_claims.scan_text(text) == [(2, "100%")]  # claims-check: allow


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("app/main.py", True),
        ("web/public/index.html", True),
        ("docs/architecture/deep-specs/source/M01.md", False),
        ("CLAUDE.md", False),
        (".pr/phase-0-ci-pipeline.md", False),
        ("requirements.lock", False),
        ("config/text_gate/style-pack-v3.json", False),
        ("config/text_gate/other.json", True),
    ],
)
def test_scope(path, expected):
    assert check_claims.in_scope(path) is expected


def test_scan_files_reports_path_and_line(tmp_path):
    (tmp_path / "app").mkdir()
    claim = "نتائج مضمونة"  # claims-check: allow
    (tmp_path / "app" / "x.py").write_text(f'"""ok"""\nMSG = "{claim}"\n', encoding="utf-8")
    (tmp_path / "bin.dat").write_bytes(b"\xff\xfe\x00")
    report = check_claims.scan_files(tmp_path, ["app/x.py", "bin.dat", "missing.txt", "docs/a.md"])
    assert len(report) == 1
    assert report[0].startswith("app/x.py:2:")


def test_repository_has_no_absolute_claims():
    assert check_claims.scan_files(ROOT, check_claims.tracked_files(ROOT)) == []


def test_main_exit_code(monkeypatch):
    monkeypatch.setattr(check_claims, "tracked_files", lambda root: [])
    assert check_claims.main() == 0
    monkeypatch.setattr(check_claims, "scan_files", lambda root, paths: ["x:1: ادعاء"])
    assert check_claims.main() == 1


def test_tracked_files_returns_unquoted_unicode_paths():
    """git يقتبس المسارات العربية افتراضياً ("\\330..."): القائمة الخام تُبقيها قابلة للاستثناء."""
    paths = check_claims.tracked_files(check_claims.ROOT)
    assert not any(p.startswith('"') for p in paths)
    arabic = [p for p in paths if any("\u0600" <= ch <= "\u06ff" for ch in p)]
    assert arabic and all(not check_claims.in_scope(p) for p in arabic if p.startswith("docs/"))

"""T-018a: حزمة السياسات: البناء الحتمي، والتطابق مع جداول ``authorize.py``، والسلامة والإصدار."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.policy import bundle as b


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    root = tmp_path / "rego"
    shutil.copytree(b.BUNDLE_DIR, root)
    return root


def test_committed_bundle_is_what_the_tables_generate():
    assert b.main(["--check"]) == 0
    loaded = b.load_bundle()
    assert loaded.data == b.tables() and loaded.revision == b.BUNDLE_REVISION
    assert list(loaded.modules) == list(b.LOAD_ORDER)


def test_digest_is_deterministic_and_ignores_crlf(copy: Path):
    before = b.load_bundle(copy).digest
    rel = b.LOAD_ORDER[0]
    path = copy / rel
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert b.load_bundle(copy).digest == before == b.load_bundle().digest


def test_digest_binds_names_and_content():
    base = b.digest({"a": b"xy"})
    assert base != b.digest({"a": b"xz"}) != b.digest({"b": b"xy"})
    assert b.digest({"a": b"x", "b": b"y"}) != b.digest({"a": b"xb", "": b"y"})


@pytest.mark.parametrize("rel", [*b.LOAD_ORDER, b.DATA_PATH])
def test_a_tampered_file_is_refused(copy: Path, rel: str):
    path = copy / rel
    if rel == b.DATA_PATH:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["permissions"]["reviewer"].append("user.create")
        path.write_text(json.dumps(data), encoding="utf-8")
    else:
        path.write_text(path.read_text(encoding="utf-8") + "\n# x\n", encoding="utf-8")
    with pytest.raises(b.BundleInvalid) as exc:
        b.load_bundle(copy)
    assert exc.value.code == "bundle_tampered"


def test_a_wrong_version_is_refused(copy: Path):
    with pytest.raises(b.BundleInvalid) as exc:
        b.load_bundle(copy, expected_revision="2.0.0")
    assert exc.value.code == "bundle_version_mismatch"
    manifest = json.loads((copy / b.MANIFEST).read_text(encoding="utf-8"))
    manifest["revision"] = "0.9.0"
    (copy / b.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(b.BundleInvalid) as exc:
        b.load_bundle(copy)
    assert exc.value.code == "bundle_version_mismatch"


def test_data_revision_must_match_too(copy: Path):
    path = copy / b.DATA_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    data["revision"] = "0.9.0"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(b.BundleInvalid) as exc:
        b.load_bundle(copy)
    assert exc.value.code == "bundle_version_mismatch"


@pytest.mark.parametrize("change", ["extra", "missing_module", "no_manifest", "bad_manifest"])
def test_a_malformed_bundle_is_refused(copy: Path, change: str):
    if change == "extra":
        (copy / "mansati" / "extra.rego").write_text("package mansati.extra\n", encoding="utf-8")
        b.main([], root=copy)  # حتى مع بصمة محدّثة: ملف خارج القائمة مرفوض
    elif change == "missing_module":
        (copy / b.LOAD_ORDER[-1]).unlink()
    elif change == "no_manifest":
        (copy / b.MANIFEST).unlink()
    else:
        (copy / b.MANIFEST).write_text("[]", encoding="utf-8")
    with pytest.raises(b.BundleInvalid) as exc:
        b.load_bundle(copy)
    assert exc.value.code in {"bundle_malformed", "bundle_tampered"}
    if change in {"extra", "bad_manifest", "no_manifest"}:
        assert exc.value.code == "bundle_malformed"


def test_check_reports_stale_files_and_write_fixes_them(copy: Path, capsys):
    (copy / b.DATA_PATH).write_text("{}\n", encoding="utf-8")
    assert b.main(["--check"], root=copy) == 1
    assert "data.json" in capsys.readouterr().err
    assert b.main([], root=copy) == 0
    assert b.main(["--check"], root=copy) == 0
    assert b.load_bundle(copy).digest == b.load_bundle().digest


def test_usage_error():
    assert b.main(["--bogus"]) == 2

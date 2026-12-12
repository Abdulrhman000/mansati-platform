"""T-003 (Q-04): القفل بالبصمات متسق مع pyproject، ويُكشف أي انحراف دون اتصال."""

import tomllib
from pathlib import Path

import pytest

from scripts.ci import lockfile

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
H1 = "--hash=sha256:" + "a" * 64
H2 = "--hash=sha256:" + "b" * 64


@pytest.mark.parametrize(
    ("lock", "extras"), [("requirements.lock", ()), ("requirements-dev.lock", ("dev",))]
)
def test_committed_locks_match_pyproject(lock, extras):
    text = (ROOT / lock).read_text(encoding="utf-8")
    assert lockfile.verify(PYPROJECT, text, extras) == []


def test_runtime_lock_excludes_dev_only_tools():
    names = set(lockfile.parse_lock((ROOT / "requirements.lock").read_text(encoding="utf-8")))
    assert {"fastapi", "uvicorn", "pydantic"} <= names
    assert not names & {"pytest", "ruff", "mypy", "pip-audit", "uv"}


def test_runtime_lock_has_pyyaml_for_model_routing():
    """T-009: ``config/model-routing.yaml`` يُقرأ وقت التشغيل (C9)، فصارت PyYAML تبعية تشغيل."""
    names = set(lockfile.parse_lock((ROOT / "requirements.lock").read_text(encoding="utf-8")))
    assert "pyyaml" in names


def test_dev_lock_contains_q04_libraries():
    names = set(lockfile.parse_lock((ROOT / "requirements-dev.lock").read_text(encoding="utf-8")))
    assert {"uvicorn", "pyyaml"} <= names


def test_parse_lock_reads_multiline_hashes_and_markers():
    text = (
        "# header\n"
        f"Foo_Bar==1.0 \\\n    {H1} \\\n    {H2}\n    # via x\n"
        f"colorama==0.4.6 ; sys_platform == 'win32' \\\n    {H1}\n"
    )
    entries = lockfile.parse_lock(text)
    assert entries["foo-bar"].version == "1.0"
    assert len(entries["foo-bar"].hashes) == 2
    assert entries["colorama"].version == "0.4.6"


def test_parse_lock_rejects_stray_lines():
    with pytest.raises(ValueError):
        lockfile.parse_lock(f"    {H1}\n")


def _project(deps, dev=()):
    return {"project": {"dependencies": list(deps), "optional-dependencies": {"dev": list(dev)}}}


def test_verify_flags_missing_hash_version_mismatch_and_missing_package():
    project = _project(["a==1", "b==2", "c==3"])
    lock = f"a==1\nb==9 \\\n    {H1}\n"
    errors = lockfile.verify(project, lock, ())
    assert any("a==1" in e and "بصمة" in e for e in errors)
    assert any(e.startswith("b:") for e in errors)
    assert any(e.startswith("c ") for e in errors)


def test_verify_includes_requested_extras_only():
    project = _project(["a==1"], dev=["t==5"])
    lock = f"a==1 \\\n    {H1}\n"
    assert lockfile.verify(project, lock, ()) == []
    assert lockfile.verify(project, lock, ("dev",)) != []


def test_verify_rejects_empty_lock_and_unpinned_dependency():
    assert lockfile.verify(_project([]), "", ()) == ["القفل فارغ"]
    with pytest.raises(ValueError):
        lockfile.direct_pins(_project(["a>=1"]), ())
    with pytest.raises(ValueError):
        lockfile.direct_pins({"project": "x"}, ())


def test_compile_uses_hashes_universal_py312_and_age_cutoff(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(lockfile.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    lockfile.compile_locks(tmp_path)
    assert len(calls) == len(lockfile.LOCKS)
    for cmd in calls:
        assert {"--generate-hashes", "--universal", "--exclude-newer"} <= set(cmd)
        assert cmd[cmd.index("--python-version") + 1] == "3.12"
    assert ["--extra", "dev"] == calls[1][calls[1].index("--extra") : calls[1].index("--extra") + 2]


def test_main_verify_passes_on_committed_locks(capsys):
    assert lockfile.main(["verify"]) == 0


def test_main_drift_detects_changed_output(monkeypatch, tmp_path):
    root = tmp_path
    (root / "pyproject.toml").write_text(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    for lock in lockfile.LOCKS:
        (root / lock).write_text("old\n", encoding="utf-8")
    monkeypatch.setattr(lockfile, "ROOT", root)
    monkeypatch.setattr(lockfile, "PYPROJECT", root / "pyproject.toml")

    def fake_compile(out_dir):
        for lock in lockfile.LOCKS:
            (out_dir / lock).write_text("new\n", encoding="utf-8")

    monkeypatch.setattr(lockfile, "compile_locks", fake_compile)
    assert lockfile.main(["drift"]) == 1

    def same_compile(out_dir):
        for lock in lockfile.LOCKS:
            (out_dir / lock).write_text("old\n", encoding="utf-8")

    monkeypatch.setattr(lockfile, "compile_locks", same_compile)
    assert lockfile.main(["drift"]) == 0
    monkeypatch.setattr(lockfile, "compile_locks", lambda out_dir: None)
    assert lockfile.main(["compile"]) == 0


def test_main_verify_fails_on_bad_lock(monkeypatch, tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    for lock in lockfile.LOCKS:
        (tmp_path / lock).write_text("fastapi==0.0.1\n", encoding="utf-8")
    monkeypatch.setattr(lockfile, "ROOT", tmp_path)
    monkeypatch.setattr(lockfile, "PYPROJECT", tmp_path / "pyproject.toml")
    assert lockfile.main(["verify"]) == 1
    assert "بلا بصمة" in capsys.readouterr().out


def test_dockerfile_installs_only_from_hash_lock():
    dockerfile = (ROOT / "docker/python.Dockerfile").read_text(encoding="utf-8")
    assert "pip install --require-hashes --no-deps -r requirements.lock" in dockerfile
    assert "pyproject.toml" not in dockerfile.split("FROM", 1)[1].split("COPY app")[0].replace(
        "#", ""
    )


def test_lock_blocks_keep_each_package_with_its_marker_and_hashes():
    text = (
        f"# h\nfoo==1 ; implementation_name != 'PyPy' \\\n    {H1}\n"
        f"    # via x\nbar==2 \\\n    {H2}\n"
    )
    blocks = lockfile.lock_blocks(text)
    assert list(blocks) == ["foo", "bar"]
    assert "implementation_name" in blocks["foo"] and H1 in blocks["foo"]
    assert H2 not in blocks["foo"] and H2 in blocks["bar"]
    assert lockfile.parse_lock(blocks["foo"])["foo"].hashes == [H1]
    with pytest.raises(ValueError):
        lockfile.lock_blocks(f"    {H1}\n")


def test_wheels_command_asks_for_musl_cp312_binaries_only_with_hashes(tmp_path):
    cmd = lockfile.wheels_command(tmp_path / "r.txt", tmp_path / "d")
    assert cmd[1:4] == ["-m", "pip", "download"]
    assert {"--only-binary=:all:", "--no-deps", "--require-hashes"} <= set(cmd)
    platforms = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--platform"]
    assert platforms == ["musllinux_1_2_x86_64", "musllinux_1_1_x86_64"]
    for flag, value in (
        ("--python-version", "3.12"),
        ("--implementation", "cp"),
        ("--abi", "cp312"),
    ):
        assert cmd[cmd.index(flag) + 1] == value
    assert cmd[cmd.index("-r") + 1] == str(tmp_path / "r.txt")
    assert lockfile.WHEELS_LOCK == "requirements.lock"


def _fake_pip(monkeypatch, no_wheel=(), offline=False):
    """pip download وهمي: يفشل للقفل كله إن كان فيه حزمة بلا عجلة، كما يقف pip عند أولها."""
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        names = set(lockfile.parse_lock(Path(cmd[cmd.index("-r") + 1]).read_text(encoding="utf-8")))
        if offline:
            return lockfile.subprocess.CompletedProcess(cmd, 1, "", "ERROR: network unreachable")
        bad = sorted(names & set(no_wheel))
        if bad:
            err = f"ERROR: No matching distribution found for {bad[0]}"
            return lockfile.subprocess.CompletedProcess(cmd, 1, "", err)
        return lockfile.subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(lockfile.subprocess, "run", run)
    return calls


LOCK3 = f"a==1 \\\n    {H1}\nduckdb==2.0.1 \\\n    {H1}\nzz==3 \\\n    {H2}\n"


def test_wheels_passes_with_a_single_download_when_every_package_has_a_wheel(monkeypatch, tmp_path):
    calls = _fake_pip(monkeypatch)
    assert lockfile.missing_wheels(LOCK3, tmp_path) == ([], "")
    assert len(calls) == 1


def test_wheels_names_every_package_without_a_musl_or_pure_wheel(monkeypatch, tmp_path):
    calls = _fake_pip(monkeypatch, no_wheel=("duckdb", "zz"))
    assert lockfile.missing_wheels(LOCK3, tmp_path) == (["duckdb", "zz"], "")
    assert len(calls) == 4  # القفل كله، ثم كل حزمة منفردة لتسمية الجميع لا أولها فقط


def test_wheels_reports_a_network_failure_without_blaming_packages(monkeypatch, tmp_path):
    _fake_pip(monkeypatch, offline=True)
    missing, failure = lockfile.missing_wheels(LOCK3, tmp_path)
    assert missing == []
    assert "network unreachable" in failure


def test_main_wheels_fails_and_names_the_package(monkeypatch, tmp_path, capsys):
    (tmp_path / lockfile.WHEELS_LOCK).write_text(LOCK3, encoding="utf-8")
    monkeypatch.setattr(lockfile, "ROOT", tmp_path)
    _fake_pip(monkeypatch, no_wheel=("duckdb",))
    assert lockfile.main(["wheels"]) == 1
    out = capsys.readouterr().out
    assert "duckdb==2.0.1" in out and "musl" in out
    assert "a==1" not in out and "zz==3" not in out
    _fake_pip(monkeypatch, offline=True)
    assert lockfile.main(["wheels"]) == 1
    assert "network unreachable" in capsys.readouterr().out
    _fake_pip(monkeypatch)
    assert lockfile.main(["wheels"]) == 0
    assert capsys.readouterr().out == ""


def test_committed_runtime_lock_has_no_package_known_to_lack_musl_wheels():
    """duckdb (كل إصداراته) بلا عجلة musllinux؛ فشل بناء صورة Alpine في CI (Q-281)."""
    names = set(lockfile.parse_lock((ROOT / lockfile.WHEELS_LOCK).read_text(encoding="utf-8")))
    assert "duckdb" not in names


def test_wheels_reports_pip_output_when_only_the_whole_lock_fails(monkeypatch, tmp_path):
    def run(cmd, **kw):
        whole = Path(cmd[cmd.index("-r") + 1]).name == "lock.txt"
        err = "ERROR: hashes conflict" if whole else ""
        return lockfile.subprocess.CompletedProcess(cmd, 1 if whole else 0, "", err)

    monkeypatch.setattr(lockfile.subprocess, "run", run)
    assert lockfile.missing_wheels(LOCK3, tmp_path) == ([], "ERROR: hashes conflict")

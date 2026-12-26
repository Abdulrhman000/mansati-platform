"""T-410، الشريحة 3: عملية عامل المصادر: ما تصل إليه، ومتى ترفض الإقلاع."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app import source_worker
from app.shared.crypto import add_local_key
from app.shared.heartbeat import WorkerConfigError

ROOT = Path(__file__).resolve().parents[2]
HEARTBEAT = {
    "WORKER_HEARTBEAT_INTERVAL_SECONDS": "1",
    "WORKER_HEARTBEAT_MAX_AGE_SECONDS": "30",
}


def _module(name: str) -> Path | None:
    base = ROOT.joinpath(*name.split("."))
    return next((p for p in (base.with_suffix(".py"), base / "__init__.py") if p.is_file()), None)


def _graph(start: str) -> set[str]:
    """كل ما قد يُستورد من ``start`` في ``app``، ومنه الاستيراد داخل الدوال."""
    seen: set[str] = set()
    left = [start]
    while left:
        name = left.pop()
        parts = name.split(".")
        for end in range(1, len(parts) + 1):
            module = ".".join(parts[:end])
            path = _module(module)
            if path is None or module in seen:
                continue
            seen.add(module)
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    left += [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    assert node.level == 0 and node.module, module
                    left += [f"{node.module}.{a.name}" for a in node.names]
    return {m for m in seen if m.startswith("app")}


def test_no_import_path_leads_to_the_model_gateway():
    graph = _graph("app.source_worker")
    assert "app.integration.sources.scan" in graph and "app.audit.jobs.worker" in graph
    reached = {m.split(".")[1] for m in graph if "." in m}
    # قائمة مغلقة: سياق جديد هنا قرار يُراجع، لا نتيجة استيراد عابر.
    assert reached == {"audit", "commercial", "integration", "policy", "shared", "source_worker"}
    # الفحص نفسه يرى الاستيراد داخل دالة: العامل القائم يصل إلى البوابة.
    assert any(m.startswith("app.model_gateway") for m in _graph("app.worker"))


def test_no_dynamic_import_hides_from_the_graph():
    for module in _graph("app.source_worker"):
        path = _module(module)
        assert path is not None
        text = path.read_text(encoding="utf-8")
        if module != "app.shared.context":  # يكتشف السياقات للمخططات، ولا يستدعيه العامل
            assert "import_module" not in text and "__import__" not in text, module


def _env(tmp_path: Path, **changes: str) -> dict[str, str]:
    files, roots, key = tmp_path / "files", tmp_path / "roots.toml", tmp_path / "master.keys"
    files.mkdir()
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "ملف.csv").write_bytes(b"x")
    source = (tmp_path / "source").as_posix()
    roots.write_text(f'[roots.documents]\npath = "{source}"\n', encoding="utf-8")
    add_local_key(key)
    return HEARTBEAT | {
        "WORKER_HEARTBEAT_PATH": str(tmp_path / "beat"), "MANSATI_FILES_DIR": str(files),
        "MANSATI_SOURCE_ROOTS_FILE": str(roots), "MANSATI_ENVIRONMENT": "test",
        "MANSATI_LOCAL_MASTER_FILE": str(key)} | changes  # fmt: skip


def test_a_complete_environment_gives_the_roots(tmp_path):
    assert source_worker.checked_roots(_env(tmp_path)) == {"documents": tmp_path / "source"}


@pytest.mark.parametrize("missing", ["", "nowhere"])
@pytest.mark.parametrize(
    "name", ["MANSATI_SOURCE_ROOTS_FILE", "MANSATI_FILES_DIR", "MANSATI_LOCAL_MASTER_FILE"]
)
def test_it_refuses_to_start_and_names_what_is_missing(name, missing, tmp_path):
    value = missing and str(tmp_path / missing)
    with pytest.raises(WorkerConfigError, match=name):
        source_worker.checked_roots(_env(tmp_path, **{name: value}))


@pytest.mark.parametrize("gone", [False, True])
def test_an_empty_or_absent_source_folder_is_a_refusal(gone, tmp_path):
    """Docker Desktop ينشئ مساراً مكتوباً خطأ فارغاً: لا يبدأ جرد يعد كل شيء مفقوداً."""
    env = _env(tmp_path)
    (tmp_path / "source" / "ملف.csv").unlink()
    if gone:
        (tmp_path / "source").rmdir()
    with pytest.raises(WorkerConfigError, match="SOURCE_DIR"):
        source_worker.checked_roots(env)


def test_the_placeholder_roots_file_is_a_refusal_too(tmp_path):
    absent = str(ROOT / "docker" / "source-roots.absent.toml")
    with pytest.raises(WorkerConfigError, match="لا جذر فيه"):
        source_worker.checked_roots(_env(tmp_path, MANSATI_SOURCE_ROOTS_FILE=absent))


def _start(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in os.environ.items() if not k.startswith(("MANSATI_", "WORKER_"))}
    return subprocess.run(  # noqa: S603 - مفسر الاختبار نفسه
        [sys.executable, "-m", "app.source_worker", *args], cwd=ROOT, text=True,
        env=base | {"PYTHONIOENCODING": "utf-8"} | env, encoding="utf-8", capture_output=True,
        check=False, timeout=60)  # fmt: skip


def test_the_process_exits_with_the_reason_and_the_check_reads_the_heartbeat(tmp_path):
    env = _env(tmp_path)
    refused = _start(env | {"MANSATI_SOURCE_ROOTS_FILE": ""})
    assert refused.returncode == 2 and "MANSATI_SOURCE_ROOTS_FILE" in refused.stderr
    assert "Traceback" not in refused.stderr
    assert _start(env, "--check").returncode == 1
    Path(env["WORKER_HEARTBEAT_PATH"]).touch()
    assert _start(env, "--check").returncode == 0

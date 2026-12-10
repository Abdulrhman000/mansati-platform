"""T-012: وثيقة المكدس تذكر كل تبعية مباشرة بإصدار القفل، وكل صورة مثبتة بالبصمة.

DS-10.R008، DS-11.R012. الصف في الوثيقة: ``| `<الاسم>` | `<الإصدار>` | ...``.
"""

import json
import re
import tomllib
from pathlib import Path

from scripts.ci import lockfile

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "architecture" / "04-tech-stack-and-dependencies.md"
_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|", re.MULTILINE)
_PINNED_IMAGE = re.compile(r"(?:^FROM\s+|^\s*image:\s*)(\S+@sha256:[0-9a-f]{64})", re.MULTILINE)


def doc_rows(text: str) -> dict[str, set[str]]:
    rows: dict[str, set[str]] = {}
    for name, version in _ROW.findall(text):
        rows.setdefault(lockfile.normalize(name), set()).add(version)
    return rows


def problems(text: str, expected: dict[str, str]) -> list[str]:
    """``expected``: اسم ← إصدار القفل. يعيد المخالفات (فارغة = سليم)."""
    rows = doc_rows(text)
    errors: list[str] = []
    for name, version in sorted(expected.items()):
        found = rows.get(lockfile.normalize(name))
        if not found:
            errors.append(f"{name} غائب عن الوثيقة")
        elif found != {version}:
            errors.append(f"{name}: الوثيقة={sorted(found)} والقفل={version}")
    return errors


def python_expected() -> dict[str, str]:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = lockfile.parse_lock((ROOT / "requirements-dev.lock").read_text(encoding="utf-8"))
    return {name: lock[name].version for name in lockfile.direct_pins(pyproject, ("dev",))}


def web_expected() -> dict[str, str]:
    package = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "web" / "package-lock.json").read_text(encoding="utf-8"))
    names = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    return {name: lock["packages"][f"node_modules/{name}"]["version"] for name in names}


def pinned_images() -> list[str]:
    sources = [*sorted((ROOT / "docker").glob("*.Dockerfile")), ROOT / "compose.yaml"]
    return [ref for path in sources for ref in _PINNED_IMAGE.findall(path.read_text("utf-8"))]


def test_every_python_direct_dependency_is_documented_at_lock_version():
    expected = python_expected()
    assert {"fastapi", "psycopg", "pytest", "uv"} <= set(expected)
    assert problems(DOC.read_text(encoding="utf-8"), expected) == []


def test_every_web_direct_dependency_is_documented_at_lock_version():
    expected = web_expected()
    assert {"react", "vite", "axe-core"} <= set(expected)
    assert problems(DOC.read_text(encoding="utf-8"), expected) == []


def test_every_pinned_image_is_documented_with_its_digest():
    images = pinned_images()
    assert len(images) >= 5
    text = DOC.read_text(encoding="utf-8")
    assert [ref for ref in images if ref not in text] == []


def test_checker_reports_missing_and_mismatched_versions():
    text = "| `fastapi` | `0.1.0` | MIT |\n| `PyYAML` | `6.0.3` | MIT |\n"
    assert problems(text, {"pyyaml": "6.0.3"}) == []
    errors = problems(text, {"fastapi": "0.2.0", "react": "19.0.0"})
    assert errors == ["fastapi: الوثيقة=['0.1.0'] والقفل=0.2.0", "react غائب عن الوثيقة"]

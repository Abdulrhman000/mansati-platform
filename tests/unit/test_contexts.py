"""T-001: وحدات السياقات تطابق 01-bounded-contexts.md §1، ومعزولة."""

import ast
from pathlib import Path

import pytest

from app.shared.context import ContextDefinitionError, ContextInfo, discover_contexts

APP_DIR = Path(__file__).resolve().parents[2] / "app"

# منقولة من docs/architecture/01-bounded-contexts.md §1 (سياقات V1.0: 1–23، و 27).
EXPECTED = {
    1: ("identity", "kernel", ("C1", "C37")),
    2: ("policy", "kernel", ("C21", "C15")),
    3: ("model_gateway", "kernel", ("C9",)),
    4: ("audit", "kernel", ("C10", "C18", "C12", "C13")),
    5: ("agents", "kernel", ("C16",)),
    6: ("engines", "kernel", ("C17",)),
    7: ("integration", "kernel", ("C19",)),
    8: ("channels", "kernel", ("C14", "C32")),
    9: ("organization", "pillar_1", ("C2", "C35")),
    10: ("framework", "pillar_2", ("C3",)),
    11: ("evidence", "pillar_2", ("C4",)),
    12: ("measurement", "pillar_2", ("C31",)),
    13: ("gap_engine", "pillar_2", ("C5",)),
    14: ("studio", "pillar_2", ("C22",)),
    15: ("advisor", "pillar_2", ("C23",)),
    16: ("zero_bureaucracy", "pillar_3", ("C25",)),
    17: ("drafting", "pillar_4", ("C6", "C7")),
    18: ("register", "pillar_4", ("C26",)),
    19: ("reports", "pillar_4", ("C27", "C8")),
    20: ("commercial", "pillar_5", ("C28", "C11")),
    21: ("provisioning", "pillar_5", ("C29", "C37")),
    22: ("maturity", "governance", ("C24",)),
    23: ("cockpit", "governance", ("C30", "C14")),
    27: ("work", "kernel", ("C39",)),  # CR-006؛ رقم المكون افتراض (Q-358)
}

# سياقات لاحقة (01 §9): ممنوع بناؤها قبل إصدارها.
LATER = {"simulation", "process_simulation", "front_office", "federation", "learning"}


def test_every_v1_context_has_a_module():
    found = {c.number: (c.slug, c.pillar, c.components) for c in discover_contexts()}
    assert found == EXPECTED


def test_no_later_release_context_is_built():
    packages = {p.name for p in APP_DIR.iterdir() if p.is_dir()}
    assert not packages & LATER


def test_each_context_owns_a_distinct_db_schema():
    schemas = [c.db_schema for c in discover_contexts()]
    assert len(schemas) == len(set(schemas))


def _imported_modules(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def test_contexts_do_not_import_each_others_internals():
    """سياق يستورد من سياق آخر واجهته العامة ``api`` فقط، أو ``app.shared``."""
    slugs = {c.slug for c in discover_contexts()}
    violations = []
    for slug in slugs:
        for path in (APP_DIR / slug).rglob("*.py"):
            for name in _imported_modules(path):
                parts = name.split(".")
                if len(parts) < 2 or parts[0] != "app" or parts[1] not in slugs:
                    continue
                if parts[1] == slug:
                    continue
                if parts[2:3] != ["api"]:
                    violations.append(f"{path.relative_to(APP_DIR)} -> {name}")
    assert violations == []


@pytest.mark.parametrize(
    "kwargs",
    [
        {"number": 0},
        {"slug": "Bad-Slug"},
        {"pillar": "pillar_9"},
        {"components": ()},
        {"components": ("X1",)},
    ],
)
def test_invalid_context_definition_is_rejected(kwargs):
    base = {
        "number": 1,
        "slug": "identity",
        "name": "Identity & Tenancy",
        "pillar": "kernel",
        "components": ("C1",),
    }
    with pytest.raises(ContextDefinitionError):
        ContextInfo(**{**base, **kwargs})


def _make_package(root: Path, name: str, body: str) -> None:
    pkg = root / name
    pkg.mkdir()
    (pkg / "__init__.py").write_text(body, encoding="utf-8")


def test_discovery_rejects_package_without_context(tmp_path, monkeypatch):
    _make_package(tmp_path, "fakeapp", "")
    _make_package(tmp_path / "fakeapp", "orphan", "")
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(ContextDefinitionError):
        discover_contexts("fakeapp")


def test_discovery_rejects_slug_mismatch(tmp_path, monkeypatch):
    _make_package(tmp_path, "fakeapp2", "")
    _make_package(
        tmp_path / "fakeapp2",
        "alpha",
        "from app.shared.context import ContextInfo\n"
        "CONTEXT = ContextInfo(number=1, slug='beta', name='B', pillar='kernel',"
        " components=('C1',))\n",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(ContextDefinitionError):
        discover_contexts("fakeapp2")

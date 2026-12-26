"""T-420: حدود سياق work: لا يعرف تخصصاً بعينه، بالاستيراد ولا بالجداول (01، السياق 27)."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOWED = ("app.shared", "app.work", "app.audit.api", "app.identity.api", "app.policy.api")
SCHEMAS = {"work", "identity", "audit"}
"""ما يذكره SQL هنا: جداوله، و identity.current_tenant ومفاتيح المستخدمين، ودوال الاحتفاظ."""


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, path
            found |= {f"{node.module}.{a.name}" for a in node.names}
    return found


def _allowed(name: str) -> bool:
    return not name.startswith("app") or name.startswith(tuple(f"{a}." for a in ALLOWED))


def test_work_imports_no_specialization():
    files = sorted((ROOT / "app" / "work").rglob("*.py"))
    assert files
    assert {(p.name, n) for p in files for n in _imports(p) if not _allowed(n)} == set()
    # الفحص نفسه يرى المخالف
    assert not _allowed("app.drafting.api.x") and not _allowed("app.framework.api.x")


def test_work_sql_names_no_table_of_another_context():
    """جداول السياقات الأخرى لا تُقرأ بالاسم من كود work ولا من مخططه."""
    contexts = {p.name for p in (ROOT / "app").iterdir() if (p / "__init__.py").exists()}
    pattern = re.compile(rf"\b({'|'.join(sorted(contexts))})\.[a-z_]+")
    texts = [p.read_text(encoding="utf-8") for p in (ROOT / "app" / "work").rglob("*.py")]
    for text in texts:
        statements = [n.value for n in ast.walk(ast.parse(text))
                      if isinstance(n, ast.Constant) and isinstance(n.value, str)
                      and re.search(r"\b(SELECT|INSERT|UPDATE|DELETE)\b", n.value)]  # fmt: skip
        assert {m for s in statements for m in pattern.findall(s)} <= SCHEMAS
    for name in (
        "0076_work.sql",
        "0078_work_runs.sql",
        "0080_run_control.sql",
        "0083_artifacts.sql",
        "0085_run_levels.sql",
    ):
        migration = (ROOT / "migrations" / name).read_text(encoding="utf-8")
        schema = migration.split("CREATE OR REPLACE FUNCTION audit.retention_classes", 1)[0]
        code = "\n".join(line.split("--", 1)[0] for line in schema.splitlines())
        assert set(pattern.findall(code)) <= SCHEMAS

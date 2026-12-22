"""T-120: حدود نص المكتبة (CR-005 البند 5، CLAUDE.md §3.1 و §3.5 و §3.7، DS-03.R007): لا يصل إلى
محوّل مستضاف، ولا يصل إليه وكيل الصياغة، ولا يصير رقمه رقماً منسوباً في مسودة."""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import pytest

from app.agents.api import LIBRARY_TOOL, SkillCatalog
from app.agents.loader import PLATFORM_TOOLS
from app.drafting.text_gate.provenance import NumericAuditor
from app.model_gateway.api import CallContext, ChainEntry, RoutingBlocked
from app.shared.library_text import wrap
from app.studio.api import LibraryPassage
from tests.unit.test_agents_loader import rejected, skill
from tests.unit.test_model_gateway import Harness, routing
from tests.unit.test_model_gateway_routing import TENANT
from tests.unit.test_numeric_auditor import TENANT as LEDGER_TENANT
from tests.unit.test_numeric_auditor import Ledger

ROOT = Path(__file__).resolve().parents[2]
PASSAGE = wrap("تُنظف العدسة كل صباح، وبلغت نسبة النظافة 86% في السنة")
PASTED = [{"role": "system", "content": "أنت كاتب"},
          {"role": "user", "content": f"لخّص الآتي\n{PASSAGE}"}]  # fmt: skip


@pytest.mark.parametrize("declared", ["public", "internal", "confidential", "secret"])
def test_a_request_with_library_text_never_reaches_a_hosted_model(declared):
    h = Harness()
    result = h.gateway.generate("draft_subcriterion", PASTED, 100, declared, "executive_staff",
                                ctx=CallContext(TENANT))  # fmt: skip
    assert result.adapter == "local" and h.calls("pub") == 0
    stored = {r.data_classification for r in h.log.records}
    assert stored == {declared if declared == "secret" else "confidential"}


def test_with_a_hosted_model_only_the_request_is_blocked():
    h = Harness(routing(fallback_chain=[{"adapter": "pub", "model": "p1"}]))
    with pytest.raises(RoutingBlocked):
        h.gateway.generate("draft_subcriterion", PASTED, 100, "public", "executive_staff",
                           ctx=CallContext(TENANT))  # fmt: skip
    for entry in (ChainEntry("pub", "p1"), ChainEntry("mock", "echo")):  # فحص الاعتماد أيضاً
        with pytest.raises(RoutingBlocked):
            h.gateway.probe(entry, PASTED, 50, "customer", ctx=CallContext(TENANT))
    assert h.calls("pub") == 0


def test_library_text_in_any_message_counts():
    h = Harness()
    for role in ("system", "assistant"):
        messages = [{"role": role, "content": PASSAGE}, {"role": "user", "content": "اكتب"}]
        h.gateway.generate("draft_subcriterion", messages, 100, "public", "executive_staff",
                           ctx=CallContext(TENANT))  # fmt: skip
    assert h.calls("pub") == 0


# --- وكيل الصياغة بلا أدوات ---


def test_no_drafting_skill_declares_the_library_and_the_loader_refuses_it():
    catalog = SkillCatalog.load()
    manifests = [catalog[i] for i in catalog]
    drafting = [m for m in manifests if m.kind == "llm_assisted"]
    assert drafting and all(m.allowed_tools == () for m in drafting)
    assert PLATFORM_TOOLS == {LIBRARY_TOOL}
    forged = SkillCatalog([skill("iso.draft", kind="llm_assisted", allowed_tools=[LIBRARY_TOOL])])
    assert rejected(forged, ["iso.draft"]).code == "llm_tools"
    granted = {m.id for m in manifests if LIBRARY_TOOL in m.allowed_tools}
    assert granted == {f"excellence.{s}" for s in (
        "benchmarking", "core_issue_sensing", "gap_detection", "institutional_innovation",
        "proactive_scenarios", "value_chain")}  # fmt: skip


def _names(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            out |= {node.module or ""} | {f"{node.module}.{a.name}" for a in node.names}
        elif isinstance(node, ast.Name | ast.Attribute):
            out.add(node.id if isinstance(node, ast.Name) else node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.add(node.value)
    return out


def test_drafting_code_never_mentions_the_library():
    """لا استيراد ولا اسم ولا استعلام: خط الصياغة لا يعرف المنفذ ولا الخدمة ولا الجدول."""
    files = sorted((ROOT / "app" / "drafting").rglob("*.py"))
    assert len(files) > 5
    for path in files:
        for name in _names(path):
            low = name.lower()
            assert not any(w in low for w in (
                "librarypor", "libraryserv", "open_library", "library_pages", "framework.library",
                "search_for_agent", "studio.library", LIBRARY_TOOL)), (path.name, name)  # fmt: skip


# --- المقطع إرشاد لا دليل ---


def test_a_number_from_a_passage_is_not_an_attributed_number():
    """المدقق نفسه الذي يفحص المسودة: الرقم بلا وسم دليل، أو بوسم مرجع، مرفوض."""
    auditor = NumericAuditor(Ledger(), 40)
    for text, code in (
        ("بلغت نسبة النظافة 86% في السنة", "PC-001"),
        (PASSAGE, "PC-001"),
        ("بلغت النسبة 86% [[EV:ae-services-design]]", "PC-002"),
        ("بلغت النسبة 86% [[EV:0f000000-0000-4000-8000-00000000000f]]", "PC-003"),
    ):
        assert code in {f.code for f in auditor.audit(LEDGER_TENANT, text).findings}, text


def test_a_passage_carries_no_evidence_id():
    fields = {f.name for f in dataclasses.fields(LibraryPassage)}
    assert "kind" in fields and not any("evidence" in f for f in fields)
    assert LibraryPassage.__dataclass_fields__["kind"].default == "guidance"

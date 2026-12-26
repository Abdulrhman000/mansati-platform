"""العقود المقترحة في T-101-cont، خلف مثبّت اختبار (لا تعديل لـ docs/architecture/03-data-contracts).

``proposed`` ينسخ العقود إلى مجلد مؤقت ويضيف إليه المقترح، ويوجّه ``app.shared.contracts`` إليه طوال
الاختبار ثم يعيده:
- ``organization-unit`` 1.3.0: ``status`` (``active`` أو ``inactive``، Q-237).
- ``audit-event``: الإجراءات ``org.mandate_saved`` و ``org.sop_saved`` و ``org.raci_saved`` (Q-248)
  و ``org.personal_read`` (Q-235).
- ``organization-sop`` 1.0.0 (جديد) (Q-253).

ضُمّت كلها إلى العقود عند الدمج (audit-event 1.17.0، و organization-unit 1.3.0،
و organization-sop 1.0.0)، فصار المثبّت بلا أثر.

**T-101-cont2:** ``audit-event``: الإجراء ``org.write_rejected`` (Q-256)، مقترح في
``.pr/phase-a-org-cont2-contracts.md``، فالمثبّت يضيفه ما دام العقد لا يضمه.

حين يضم المعماري المقترح إلى العقود عند الدمج، يصير المثبّت بلا أثر ويبقى الاختبار صحيحاً.

``proposed_draft`` (T-109-cont2): ``draft-section`` 1.2.0 بحقلي ``market`` و ``ruleset_version``.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.organization import service
from app.shared import contracts

ROOT = Path(__file__).resolve().parents[1]
SOP_SCHEMA = ROOT / "docs" / "architecture" / "03-data-contracts" / "organization-sop.schema.json"
SOP_FIXTURES = ROOT / "tests" / "fixtures" / "contracts" / "organization-sop"
AUDIT_ACTIONS = ("org.mandate_saved", "org.sop_saved", "org.raci_saved", "org.personal_read",
                 "org.write_rejected")  # fmt: skip
UNIT_STATUS = {"type": "string", "enum": ["active", "inactive"],
               "description": "inactive للوحدة المنحلة؛ لا حذف (Q-237، T-101-cont)",
               "x-sensitivity": "internal"}  # fmt: skip


def _clear() -> None:
    for cached in (contracts.load_schema, contracts._registry, contracts._validator,
                   service._personal_fields):  # fmt: skip
        cached.cache_clear()


def _edit(folder: Path, name: str, change) -> None:  # type: ignore[no-untyped-def]
    path = folder / f"{name}.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    change(schema)
    path.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")


def _unit(schema: dict) -> None:  # type: ignore[type-arg]
    schema["x-version"] = "1.3.0"
    schema["properties"]["status"] = UNIT_STATUS


def _audit(schema: dict) -> None:  # type: ignore[type-arg]
    enum = schema["properties"]["action"]["enum"]
    enum.extend(a for a in AUDIT_ACTIONS if a not in enum)


@pytest.fixture
def proposed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = tmp_path / "contracts"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    _edit(folder, "organization-unit", _unit)
    _edit(folder, "audit-event", _audit)
    shutil.copyfile(SOP_SCHEMA, folder / "organization-sop.schema.json")
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-109-cont2: draft-section 1.2.0 (``market`` و ``ruleset_version``) ---
# النص نفسه في .pr/phase-a-text-gate-cont2.md؛ حين يضمه المعماري إلى العقد يصير المثبّت بلا أثر.
DRAFT_MARKET = {"type": "string", "enum": ["ae", "sa"],
                "description": "سوق المستأجر الذي فُحص به النص، من إعداده (Q-242)",
                "x-sensitivity": "internal"}  # fmt: skip
DRAFT_RULESET_VERSION = {"type": "string", "maxLength": 100, "pattern": "^[a-z0-9][a-z0-9.+-]*$",
                         "description": "إصدار قواعد بوابة النص التي فُحص بها (الحزمة والادعاءات "
                                        "المطلقة وقائمة الأسماء ذات الأرقام)",
                         "x-sensitivity": "internal"}  # fmt: skip


def _draft(schema: dict) -> None:  # type: ignore[type-arg]
    schema["x-version"] = "1.2.0"
    schema["properties"]["market"] = DRAFT_MARKET
    schema["properties"]["ruleset_version"] = DRAFT_RULESET_VERSION


@pytest.fixture
def proposed_draft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = tmp_path / "contracts"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    _edit(folder, "draft-section", _draft)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-104-cont (Q-260، Q-263) ---
FRAMEWORK_ACTIONS = ("framework.publish_rejected", "framework.extraction_queued",
                     "framework.extraction_failed")  # fmt: skip
"""مقترح ``audit-event`` (بعد 1.19.0): رفض النشر بفصل الأيدي، وإدراج الاستخراج ونتيجته الفاشلة."""
EXTRACTION_TASK = "framework_extraction"


def _framework_audit(schema: dict) -> None:  # type: ignore[type-arg]
    enum = schema["properties"]["action"]["enum"]
    enum.extend(a for a in FRAMEWORK_ACTIONS if a not in enum)


def _invocation(schema: dict) -> None:  # type: ignore[type-arg]
    """``model-invocation`` 1.2.0: ``task_type`` يضيف ``framework_extraction``."""
    schema["x-version"] = "1.2.0"
    enum = schema["properties"]["task_type"]["enum"]
    if EXTRACTION_TASK not in enum:
        enum.append(EXTRACTION_TASK)


@pytest.fixture
def framework_cont(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """مقترحات T-104-cont في نسخة مؤقتة من العقود طوال الاختبار، ثم تُعاد."""
    folder = tmp_path / "contracts-t104c"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    _edit(folder, "audit-event", _framework_audit)
    _edit(folder, "model-invocation", _invocation)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-106-cont (Q-275، Q-277) ---
EVIDENCE_ACTIONS = ("evidence.unlocked", "evidence.carried", "evidence.review_confirmed")
"""مقترح ``audit-event`` (بعد 1.20.0): .pr/phase-a-evidence-cont-contracts.md."""


def _evidence_audit(schema: dict) -> None:  # type: ignore[type-arg]
    enum = schema["properties"]["action"]["enum"]
    enum.extend(a for a in EVIDENCE_ACTIONS if a not in enum)


def _evidence_audit_absent(schema: dict) -> None:  # type: ignore[type-arg]
    enum = schema["properties"]["action"]["enum"]
    enum[:] = [a for a in enum if a not in EVIDENCE_ACTIONS]


def _evidence_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change) -> Path:  # type: ignore[no-untyped-def]
    folder = tmp_path / "contracts-t106c"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    _edit(folder, "audit-event", change)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    _clear()
    return folder


@pytest.fixture
def evidence_cont(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود وفيها الأحداث المقترحة."""
    yield _evidence_folder(tmp_path, monkeypatch, _evidence_audit)
    monkeypatch.undo()
    _clear()


@pytest.fixture
def evidence_cont_absent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بلا الأحداث المقترحة (قبل الضم)، فتبقى اختبارات الفشل المغلق صحيحة بعده."""
    yield _evidence_folder(tmp_path, monkeypatch, _evidence_audit_absent)
    monkeypatch.undo()
    _clear()


# --- T-105-cont (Q-272) ---
PROPOSED = ROOT / "tests" / "fixtures" / "proposed_contracts"
MANIFEST_SCHEMA = "framework-pack-manifest.schema.json"
RUBRIC_PARTS_FILE = PROPOSED / "framework-criterion-rubric-1.5.0.json"


def _criterion_rubric(schema: dict) -> None:  # type: ignore[type-arg]
    """``framework-criterion`` 1.5.0: ``rubric.dimensions`` و ``rubric.formula``."""
    schema["x-version"] = "1.5.0"
    parts = json.loads(RUBRIC_PARTS_FILE.read_text(encoding="utf-8"))
    schema["properties"]["rubric"]["properties"].update(parts)


@pytest.fixture
def framework_packs_cont(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """مقترحا T-105-cont (``.pr/phase-a-framework-packs-cont-contracts.md``) في نسخة مؤقتة."""
    folder = tmp_path / "contracts-t105c"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    _edit(folder, "framework-criterion", _criterion_rubric)
    shutil.copyfile(PROPOSED / MANIFEST_SCHEMA, folder / MANIFEST_SCHEMA)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-108: gap 1.0.0 و coverage-result 1.1.0 و audit-event 1.22.0 ---
GAP_PROPOSAL = ROOT / ".pr" / "phase-a-gap-engine-contracts.md"


def gap_block(name: str) -> Any:
    """كتلة ``json <name>`` من نص المقترح نفسه: ما يُختبر هو ما يُقترح."""
    text = GAP_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


def _contracts_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "contracts-t108"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    return folder


@pytest.fixture
def proposed_gap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-108؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)

    def coverage(schema: dict) -> None:  # type: ignore[type-arg]
        if schema["x-version"] == "1.0.0":
            schema.update(gap_block("coverage-result"))

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum.extend(a for a in gap_block("audit-actions") if a not in enum)

    target = folder / "gap.schema.json"
    if not target.exists():
        target.write_text(json.dumps(gap_block("gap"), ensure_ascii=False), encoding="utf-8")
    _edit(folder, "coverage-result", coverage)
    _edit(folder, "audit-event", audit)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_gap_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    (folder / "gap.schema.json").unlink(missing_ok=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-103: lexicon-entry و lesson و executive-persona 1.0.0 و audit-event 1.23.0 ---
KNOWLEDGE_PROPOSAL = ROOT / ".pr" / "phase-a-leadership-dictionary-lessons-contracts.md"
KNOWLEDGE_CONTRACTS = ("lexicon-entry", "lesson", "executive-persona")


def knowledge_block(name: str) -> Any:
    """كتلة ``json <name>`` من نص المقترح نفسه: ما يُختبر هو ما يُقترح."""
    text = KNOWLEDGE_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


@pytest.fixture
def proposed_knowledge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-103؛ بلا أثر على ما ضمه المعماري."""
    folder = tmp_path / "contracts-t103"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum.extend(a for a in knowledge_block("audit-actions") if a not in enum)

    for name in KNOWLEDGE_CONTRACTS:
        target = folder / f"{name}.schema.json"
        if not target.exists():
            text = json.dumps(knowledge_block(name), ensure_ascii=False)
            target.write_text(text, encoding="utf-8")
    _edit(folder, "audit-event", audit)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_knowledge_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = tmp_path / "contracts-t103-before"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    for name in KNOWLEDGE_CONTRACTS:
        (folder / f"{name}.schema.json").unlink(missing_ok=True)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-111: claim 1.0.0 و draft-section 1.3.0 و audit-event 1.24.0 ---
DRAFTING_PROPOSAL = ROOT / ".pr" / "phase-a-drafting-contracts.md"
CLAIM_EXAMPLE = PROPOSED / "claim-valid.json"


def drafting_block(name: str) -> Any:
    text = DRAFTING_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


@pytest.fixture
def proposed_drafting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-111؛ بلا أثر على ما ضمه المعماري."""
    folder = tmp_path / "contracts-t111"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)

    def draft(schema: dict) -> None:  # type: ignore[type-arg]
        for name, spec in drafting_block("draft-section-properties").items():
            schema["properties"].setdefault(name, spec)

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum.extend(a for a in drafting_block("audit-actions") if a not in enum)

    target = folder / "claim.schema.json"
    if not target.exists():
        target.write_text(json.dumps(drafting_block("claim"), ensure_ascii=False), encoding="utf-8")
    _edit(folder, "draft-section", draft)
    _edit(folder, "audit-event", audit)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_drafting_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = tmp_path / "contracts-t111"
    shutil.copytree(contracts.CONTRACTS_DIR, folder)
    monkeypatch.setattr(contracts, "CONTRACTS_DIR", folder)
    (folder / "claim.schema.json").unlink(missing_ok=True)

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum[:] = [a for a in enum if a not in drafting_block("audit-actions")]

    _edit(folder, "audit-event", audit)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-114: agent-charter 1.0.0 و agent-team-plan 1.0.0 و audit-event و model-invocation ---
STUDIO_PROPOSAL = ROOT / ".pr" / "phase-a-agent-factory-contracts.md"
STUDIO_CONTRACTS = ("agent-charter", "agent-team-plan")


def studio_block(name: str) -> Any:
    text = STUDIO_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


def _extend(folder: Path, contract: str, field_name: str, block: str) -> None:
    def change(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"][field_name]["enum"]
        enum.extend(v for v in studio_block(block) if v not in enum)

    _edit(folder, contract, change)


@pytest.fixture
def proposed_studio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-114؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    for name in STUDIO_CONTRACTS:
        target = folder / f"{name}.schema.json"
        if not target.exists():
            target.write_text(json.dumps(studio_block(name), ensure_ascii=False), encoding="utf-8")
    _extend(folder, "audit-event", "action", "audit-actions")
    _extend(folder, "model-invocation", "task_type", "task-types")
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_studio_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    for name in STUDIO_CONTRACTS:
        (folder / f"{name}.schema.json").unlink(missing_ok=True)

    def drop(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["task_type"]["enum"]
        enum[:] = [v for v in enum if v not in studio_block("task-types")]

    _edit(folder, "model-invocation", drop)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


ADVISOR_PROPOSAL = ROOT / ".pr" / "phase-a-advisor-contracts.md"


def advisor_block(name: str) -> Any:
    text = ADVISOR_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


@pytest.fixture
def proposed_advisor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-115؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    target = folder / "proposal.schema.json"
    if not target.exists():
        target.write_text(json.dumps(advisor_block("proposal"), ensure_ascii=False),
                          encoding="utf-8")  # fmt: skip

    def add(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum.extend(a for a in advisor_block("audit-actions") if a not in enum)

    _edit(folder, "audit-event", add)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_advisor_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    (folder / "proposal.schema.json").unlink(missing_ok=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-106-cont3: gap 1.1.0 (``suspended_evidence_ids``) ---
CHANGED_EVIDENCE_PROPOSAL = ROOT / ".pr" / "phase-a-changed-evidence-contracts.md"


def changed_evidence_block() -> Any:
    text = CHANGED_EVIDENCE_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split("```json gap-properties\n", 1)[1].split("\n```", 1)[0])


@pytest.fixture
def changed_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-106-cont3؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)

    def gap(schema: dict) -> None:  # type: ignore[type-arg]
        for name, spec in changed_evidence_block().items():
            schema["properties"].setdefault(name, spec)

    _edit(folder, "gap", gap)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_changed_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """عقد ``gap`` قبل المقترح، حتى بعد أن يضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)

    def gap(schema: dict) -> None:  # type: ignore[type-arg]
        for name in changed_evidence_block():
            schema["properties"].pop(name, None)

    _edit(folder, "gap", gap)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-105-cont2: framework-criterion 1.6.0 و framework-pack-manifest 1.1.0 و coverage-result 1.2.0
# و audit-event 1.29.0 ---
SOURCED_WEIGHTS_PROPOSAL = ROOT / ".pr" / "phase-a-sourced-weights-contracts.md"


def sourced_block(name: str) -> Any:
    text = SOURCED_WEIGHTS_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


def _entries(schema: dict) -> list[dict]:  # type: ignore[type-arg]
    entry = schema["properties"]["criteria"]["items"]["properties"]
    return [entry, entry["subcriteria"]["items"]["properties"]]


@pytest.fixture
def sourced_weights(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-105-cont2؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)

    def criterion(schema: dict) -> None:  # type: ignore[type-arg]
        schema["properties"].update(sourced_block("criterion-properties"))
        items = schema["properties"]["evidence_requirements"]["items"]
        items["properties"]["weight"] = sourced_block("evidence-weight")

    def coverage(schema: dict) -> None:  # type: ignore[type-arg]
        schema["properties"].update(sourced_block("coverage-properties"))
        for entry in _entries(schema):
            entry["basis"] = sourced_block("coverage-entry-basis")

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum.extend(a for a in sourced_block("audit-actions") if a not in enum)

    def manifest(schema: dict) -> None:  # type: ignore[type-arg]
        schema["properties"].update(sourced_block("manifest-properties"))

    _edit(folder, "framework-criterion", criterion)
    _edit(folder, "framework-pack-manifest", manifest)
    _edit(folder, "coverage-result", coverage)
    _edit(folder, "audit-event", audit)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_sourced_weights(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)

    def criterion(schema: dict) -> None:  # type: ignore[type-arg]
        schema["properties"].pop("weight_source", None)
        items = schema["properties"]["evidence_requirements"]["items"]
        for spec in (schema["properties"], items["properties"]):
            spec["weight"] = {**spec["weight"], "type": "string"}

    def coverage(schema: dict) -> None:  # type: ignore[type-arg]
        for name in sourced_block("coverage-properties"):
            schema["properties"].pop(name, None)
        for entry in _entries(schema):
            entry.pop("basis", None)

    def manifest(schema: dict) -> None:  # type: ignore[type-arg]
        for name in sourced_block("manifest-properties"):
            schema["properties"].pop(name, None)

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum[:] = [a for a in enum if a not in sourced_block("audit-actions")]

    _edit(folder, "framework-criterion", criterion)
    _edit(folder, "framework-pack-manifest", manifest)
    _edit(folder, "coverage-result", coverage)
    _edit(folder, "audit-event", audit)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-116-cont: audit-event 1.30.0 (``evidence.conflict_*``) ---
CONFLICTS_PROPOSAL = ROOT / ".pr" / "phase-a-conflict-resolution-contracts.md"


def conflicts_block() -> Any:
    text = CONFLICTS_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split("```json audit-actions\n", 1)[1].split("\n```", 1)[0])


@pytest.fixture
def proposed_conflicts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-116-cont؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)

    def add(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum.extend(a for a in conflicts_block() if a not in enum)

    _edit(folder, "audit-event", add)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_conflicts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)

    def drop(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum[:] = [a for a in enum if a not in conflicts_block()]

    _edit(folder, "audit-event", drop)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-108-cont2: audit-event 1.31.0 و gap 1.2.0 و kpi-series 1.2.0 ---
KPI_EFFECTIVENESS_PROPOSAL = ROOT / ".pr" / "phase-a-kpi-effectiveness-contracts.md"


def effectiveness_block(name: str) -> Any:
    text = KPI_EFFECTIVENESS_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


@pytest.fixture
def kpi_effectiveness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-108-cont2؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)

    def gap(schema: dict) -> None:  # type: ignore[type-arg]
        for name, spec in effectiveness_block("gap-properties").items():
            schema["properties"].setdefault(name, spec)

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum.extend(a for a in effectiveness_block("audit-actions") if a not in enum)

    def series(schema: dict) -> None:  # type: ignore[type-arg]
        fields = schema["properties"]["methodology"]["properties"]
        fields.update(effectiveness_block("methodology-properties"))

    _edit(folder, "gap", gap)
    _edit(folder, "audit-event", audit)
    _edit(folder, "kpi-series", series)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_kpi_effectiveness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:  # fmt: skip
    """العقود قبل المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path / "before", monkeypatch)  # قد يسبقه مثبّت المقترح

    def gap(schema: dict) -> None:  # type: ignore[type-arg]
        for name in effectiveness_block("gap-properties"):
            schema["properties"].pop(name, None)

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        actions = effectiveness_block("audit-actions")
        spec = schema["properties"]["action"]
        spec["enum"] = [a for a in spec["enum"] if a not in actions]

    def series(schema: dict) -> None:  # type: ignore[type-arg]
        for name in effectiveness_block("methodology-properties"):
            schema["properties"]["methodology"]["properties"].pop(name, None)

    _edit(folder, "gap", gap)
    _edit(folder, "audit-event", audit)
    _edit(folder, "kpi-series", series)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-119: audit-event 1.32.0 (``framework.reference_*``) و agent-team-plan 1.1.0 ---
REFERENCES_PROPOSAL = ROOT / ".pr" / "phase-a-reference-registry-contracts.md"


def references_block(name: str) -> Any:
    text = REFERENCES_PROPOSAL.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


def _reference_change(folder: Path, *, add: bool) -> None:
    def enum(values: list[str], block: str) -> None:
        names = references_block(block)
        values[:] = [v for v in values if v not in names] + (names if add else [])

    def plan(schema: dict) -> None:  # type: ignore[type-arg]
        fields = schema["properties"]["members"]["items"]["properties"]
        enum(fields["invocation_reason"]["properties"]["code"]["enum"], "reason-codes")
        for name, spec in references_block("member-properties").items():
            fields.pop(name, None)
            if add:
                fields[name] = spec

    _edit(folder, "agent-team-plan", plan)
    _edit(folder, "audit-event",
          lambda s: enum(s["properties"]["action"]["enum"], "audit-actions"))  # fmt: skip


@pytest.fixture
def reference_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-119؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _reference_change(folder, add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_reference_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _reference_change(folder, add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-113: audit-event 1.33.0 (``export.generated``) ---
EXPORT_PROPOSAL = ROOT / ".pr" / "phase-a-export-contracts.md"


def _export_change(folder: Path, *, add: bool) -> None:
    text = EXPORT_PROPOSAL.read_text(encoding="utf-8")
    names = json.loads(text.split("```json audit-actions\n", 1)[1].split("\n```", 1)[0])

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum[:] = [v for v in enum if v not in names] + (names if add else [])

    _edit(folder, "audit-event", audit)


@pytest.fixture
def export_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-113؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _export_change(folder, add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_export_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _export_change(folder, add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-120: audit-event 1.34.0 (``library.searched``) ---
LIBRARY_PROPOSAL = ROOT / ".pr" / "phase-a-library-search-contracts.md"


def _library_change(folder: Path, *, add: bool) -> None:
    text = LIBRARY_PROPOSAL.read_text(encoding="utf-8")
    names = json.loads(text.split("```json audit-actions\n", 1)[1].split("\n```", 1)[0])

    def audit(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum[:] = [v for v in enum if v not in names] + (names if add else [])

    _edit(folder, "audit-event", audit)


@pytest.fixture
def library_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-120؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _library_change(folder, add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_library_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _library_change(folder, add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-112: editorial-critique 1.0.0 و model-invocation 1.4.0 و audit-event 1.35.0 ---
CRITIC_PROPOSAL = ROOT / ".pr" / "phase-a-arabic-critic-contracts.md"
CRITIC_EXAMPLE = PROPOSED / "editorial-critique-valid.json"


def _critic_change(folder: Path, *, add: bool) -> None:
    text = CRITIC_PROPOSAL.read_text(encoding="utf-8")

    def block(name: str) -> Any:
        return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])

    def enum(field_name: str, names: list[str]):  # type: ignore[no-untyped-def]
        def change(schema: dict) -> None:  # type: ignore[type-arg]
            values = schema["properties"][field_name]["enum"]
            values[:] = [v for v in values if v not in names] + (names if add else [])

        return change

    target = folder / "editorial-critique.schema.json"
    if not add:
        target.unlink(missing_ok=True)
    elif not target.exists():
        target.write_text(json.dumps(block("editorial-critique"), ensure_ascii=False),
                          encoding="utf-8")  # fmt: skip
    _edit(folder, "model-invocation", enum("task_type", block("task-types")))
    _edit(folder, "audit-event", enum("action", block("audit-actions")))


@pytest.fixture
def proposed_critic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-112؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _critic_change(folder, add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_critic_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترح، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _critic_change(folder, add=False)
    monkeypatch.setattr("app.model_gateway.routing.PROPOSED_TASK_TYPES",
                        frozenset({"editorial_critique"}))  # fmt: skip
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-201: procedure 1.0.0 و audit-event 1.36.0 ---
ZB_PROPOSAL = ROOT / ".pr" / "phase-b-zb-baseline-contracts.md"


TRIAGE_PROPOSAL = ROOT / ".pr" / "phase-b-zb-triage-contracts.md"


def _block(path: Path, name: str) -> Any:
    text = path.read_text(encoding="utf-8")
    return json.loads(text.split(f"```json {name}\n", 1)[1].split("\n```", 1)[0])


def _audit_names(folder: Path, names: list[str], *, add: bool) -> None:
    def change(schema: dict) -> None:  # type: ignore[type-arg]
        enum = schema["properties"]["action"]["enum"]
        enum[:] = [v for v in enum if v not in names] + (names if add else [])

    _edit(folder, "audit-event", change)


def _zb_change(folder: Path, *, add: bool) -> None:
    target = folder / "procedure.schema.json"
    if not add:
        target.unlink(missing_ok=True)
    elif not target.exists():
        proposed = json.dumps(_block(ZB_PROPOSAL, "procedure"), ensure_ascii=False)
        target.write_text(proposed, encoding="utf-8")
    _audit_names(folder, _block(ZB_PROPOSAL, "audit-actions"), add=add)


# --- T-202: procedure 1.1.0 و audit-event 1.38.0 ---
def _triage_change(folder: Path, *, add: bool) -> None:
    fields = _block(TRIAGE_PROPOSAL, "procedure-step")

    def step(schema: dict) -> None:  # type: ignore[type-arg]
        properties = schema["$defs"]["step"]["properties"]
        for name in fields:
            properties.pop(name, None)
        properties.update(fields if add else {})

    _edit(folder, "procedure", step)
    _audit_names(folder, _block(TRIAGE_PROPOSAL, "audit-actions"), add=add)


@pytest.fixture
def zb_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترحي T-201 و T-202؛ بلا أثر على ما ضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _zb_change(folder, add=True)
    _triage_change(folder, add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_triage_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """عقود T-201 قبل ضم مقترح T-202، حتى بعد أن يضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _zb_change(folder, add=True)
    _triage_change(folder, add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_zb_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود قبل ضم المقترحين، حتى بعد أن يضمهما المعماري: يثبت الحجب."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _triage_change(folder, add=False)
    _zb_change(folder, add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-205: audit-event 1.39.0 ---
ROI_PROPOSAL = ROOT / ".pr" / "phase-b-measurement-ledger-contracts.md"


SERIES_PROPOSAL = ROOT / ".pr" / "phase-b-measurement-ledger-cont-contracts.md"


@pytest.fixture
def roi_contracts(zb_contracts: Path) -> Path:
    """عقود T-201 و T-202 ومعها أحداث الدفتر وربط السلاسل (audit-event 1.39.0 و 1.40.0)."""
    for proposal in (ROI_PROPOSAL, SERIES_PROPOSAL):
        _audit_names(zb_contracts, _block(proposal, "audit-actions"), add=True)
    _clear()
    return zb_contracts


@pytest.fixture
def without_series_contracts(roi_contracts: Path) -> Path:
    """عقد 1.39.0 قبل ضم مقترح T-205-cont، حتى بعد أن يضمه المعماري."""
    _audit_names(roi_contracts, _block(SERIES_PROPOSAL, "audit-actions"), add=False)
    _clear()
    return roi_contracts


@pytest.fixture
def without_roi_contracts(zb_contracts: Path) -> Path:
    """العقود قبل ضم مقترح T-205، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    _audit_names(zb_contracts, _block(ROI_PROPOSAL, "audit-actions"), add=False)
    _clear()
    return zb_contracts


# --- T-202-cont: audit-event 1.41.0 ---
LINK_PROPOSAL = ROOT / ".pr" / "phase-b-position-link-contracts.md"


@pytest.fixture
def link_contracts(zb_contracts: Path) -> Path:
    """عقود تصفير البيروقراطية ومعها أحداث ربط الوظائف."""
    _audit_names(zb_contracts, _block(LINK_PROPOSAL, "audit-actions"), add=True)
    _clear()
    return zb_contracts


@pytest.fixture
def without_link_contracts(zb_contracts: Path) -> Path:
    """العقد قبل ضم مقترح T-202-cont، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    _audit_names(zb_contracts, _block(LINK_PROPOSAL, "audit-actions"), add=False)
    _clear()
    return zb_contracts


# --- T-204: agent-spec-draft 1.0.0 و agent-team-plan 1.2.0 ---
SPEC_PROPOSAL = ROOT / ".pr" / "phase-b-agent-spec-draft-contracts.md"


def _spec_change(folder: Path, *, add: bool) -> None:
    target = folder / "agent-spec-draft.schema.json"
    if not add:
        target.unlink(missing_ok=True)
    elif not target.exists():
        schema = _block(SPEC_PROPOSAL, "agent-spec-draft")
        target.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")

    def plan(schema: dict) -> None:  # type: ignore[type-arg]
        fields = schema["properties"]
        reason = fields["members"]["items"]["properties"]["invocation_reason"]
        for enum, block in ((fields["source"]["enum"], "plan-sources"),
                            (reason["properties"]["code"]["enum"], "plan-reasons")):  # fmt: skip
            names = _block(SPEC_PROPOSAL, block)
            enum[:] = [v for v in enum if v not in names] + (names if add else [])
        fields.pop("spec", None)
        if add:
            fields["spec"] = _block(SPEC_PROPOSAL, "plan-spec")

    _edit(folder, "agent-team-plan", plan)
    _clear()


@pytest.fixture
def spec_contracts(link_contracts: Path) -> Path:
    """عقود تصفير البيروقراطية والربط ومعها مواصفة الوكيل."""
    _spec_change(link_contracts, add=True)
    return link_contracts


@pytest.fixture
def without_spec_contracts(link_contracts: Path) -> Path:
    """العقود قبل ضم مقترح T-204، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    _spec_change(link_contracts, add=False)
    return link_contracts


# --- T-208: audit-event 1.42.0 و maturity-scorecard 2.0.0 ---
MATURITY_PROPOSAL = ROOT / ".pr" / "phase-b-maturity-gate-contracts.md"


WITHDRAWAL_PROPOSAL = ROOT / ".pr" / "phase-b-maturity-links-contracts.md"


def maturity_block(name: str) -> Any:
    return _block(MATURITY_PROPOSAL, name)


@pytest.fixture
def maturity_contracts(spec_contracts: Path) -> Path:
    """عقود المصنع والفرز ومعها أحداث بوابة النضج وبطاقتها."""
    _audit_names(spec_contracts, maturity_block("audit-actions"), add=True)
    _audit_names(spec_contracts, _block(WITHDRAWAL_PROPOSAL, "audit-actions"), add=True)
    card = json.dumps(maturity_block("maturity-scorecard"), ensure_ascii=False)
    (spec_contracts / "maturity-scorecard.schema.json").write_text(card, encoding="utf-8")
    _clear()
    return spec_contracts


@pytest.fixture
def without_maturity_contracts(maturity_contracts: Path) -> Path:
    """الأحداث قبل ضم مقترح T-208، حتى بعد أن يضمه المعماري: يثبت الحجب."""
    _audit_names(maturity_contracts, maturity_block("audit-actions"), add=False)
    _clear()
    return maturity_contracts


@pytest.fixture
def without_withdrawal_contract(maturity_contracts: Path) -> Path:
    """قبل ضم مقترح T-208-cont، حتى بعد أن يضمه المعماري: السحب وحده ينتظر."""
    _audit_names(maturity_contracts, _block(WITHDRAWAL_PROPOSAL, "audit-actions"), add=False)
    _clear()
    return maturity_contracts


# --- T-209: audit-event 1.47.0 ---
RND_PROPOSAL = ROOT / ".pr" / "phase-b-rnd-signals-contracts.md"


@pytest.fixture
def rnd_contracts(maturity_contracts: Path) -> Path:
    """عقود بوابة النضج ومعها أحداث البحث والتطوير."""
    _audit_names(maturity_contracts, _block(RND_PROPOSAL, "audit-actions"), add=True)
    _clear()
    return maturity_contracts


@pytest.fixture
def without_rnd_contracts(maturity_contracts: Path) -> Path:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    _audit_names(maturity_contracts, _block(RND_PROPOSAL, "audit-actions"), add=False)
    _clear()
    return maturity_contracts


# --- T-205-cost: model-invocation 1.5.0 و audit-event 1.43.0 ---
COST_PROPOSAL = ROOT / ".pr" / "phase-b-model-cost-contracts.md"


def _links_change(folder: Path, *, add: bool) -> None:
    def change(schema: dict) -> None:  # type: ignore[type-arg]
        fields = _block(COST_PROPOSAL, "invocation-links")
        for name in fields:
            schema["properties"].pop(name, None)
        if add:
            schema["properties"].update(fields)

    _edit(folder, "model-invocation", change)
    _clear()


@pytest.fixture
def link_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """عقد الاستدعاء بحقلي الوكيل والإجراء."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _links_change(folder, add=True)
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_link_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """عقد الاستدعاء قبل الضم، حتى بعد أن يضمه المعماري."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _links_change(folder, add=False)
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def cost_contracts(roi_contracts: Path) -> Path:
    """عقود الدفتر ومعها حدث الصافي وحقلا الربط."""
    _audit_names(roi_contracts, _block(COST_PROPOSAL, "audit-actions"), add=True)
    _links_change(roi_contracts, add=True)
    return roi_contracts


@pytest.fixture
def without_cost_contracts(roi_contracts: Path) -> Path:
    _audit_names(roi_contracts, _block(COST_PROPOSAL, "audit-actions"), add=False)
    _links_change(roi_contracts, add=False)
    return roi_contracts


# --- T-207-cont: إقرار «بلا نموذج» (audit-event 1.45.0) ---

NO_MODEL_PROPOSAL = ROOT / ".pr" / "phase-b-premium-reports-2-contracts.md"


@pytest.fixture
def no_model_contracts(cost_contracts: Path) -> Path:
    _audit_names(cost_contracts, _block(NO_MODEL_PROPOSAL, "audit-actions"), add=True)
    _clear()
    return cost_contracts


@pytest.fixture
def without_no_model_contracts(cost_contracts: Path) -> Path:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    _audit_names(cost_contracts, _block(NO_MODEL_PROPOSAL, "audit-actions"), add=False)
    _clear()
    return cost_contracts


# --- T-206: مصفوفة السجل للجهة ---

REGISTER_PROPOSAL = ROOT / ".pr" / "phase-b-writing-registers-contracts.md"


@pytest.fixture
def register_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بأحداث مصفوفة السجل (audit-event 1.44.0)."""
    folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(REGISTER_PROPOSAL, "audit-actions"), add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_register_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(REGISTER_PROPOSAL, "audit-actions"), add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-207: مصدر مصفوفة السجل في المسودة، وعقد بطاقة التبرير ---

PREMIUM_PROPOSAL = ROOT / ".pr" / "phase-b-premium-reports-contracts.md"


def _premium_change(folder: Path, *, add: bool) -> None:
    fields = _block(PREMIUM_PROPOSAL, "draft-matrix-source")

    def change(schema: dict) -> None:  # type: ignore[type-arg]
        for name, value in fields.items():
            schema["properties"].pop(name, None)
            if add:
                schema["properties"][name] = value

    _edit(folder, "draft-section", change)
    card = folder / "justification-card.schema.json"
    card.unlink(missing_ok=True)
    if add:
        body = _block(PREMIUM_PROPOSAL, "justification-card")
        card.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    _clear()


@pytest.fixture
def premium_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح T-207. تعمل فوق نسخة تجهيز آخر إن وُجدت."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    _premium_change(folder, add=True)
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_premium_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = _contracts_copy(tmp_path, monkeypatch)
    _premium_change(folder, add=False)
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-203: عقد نسخة القواعد ---

RULESET_PROPOSAL = ROOT / ".pr" / "phase-b-zb-importer-contracts.md"


def ruleset_block(name: str) -> Any:
    return _block(RULESET_PROPOSAL, name)


@pytest.fixture
def ruleset_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود ومعها ``zb-ruleset`` 1.0.0. تعمل فوق نسخة تجهيز آخر إن وُجدت."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    body = json.dumps(ruleset_block("zb-ruleset"), ensure_ascii=False)
    (folder / "zb-ruleset.schema.json").write_text(body, encoding="utf-8")
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_ruleset_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    (folder / "zb-ruleset.schema.json").unlink(missing_ok=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-207-cont: عقد قيد الدفتر ---

ROI_ENTRY_PROPOSAL = ROOT / ".pr" / "phase-b-premium-reports-3-contracts.md"
ROI_ENTRY = PROPOSED / "roi-entry"
ROI_ENTRY_APPLIED = ROOT / "tests" / "fixtures" / "contracts" / "roi-entry"


def roi_entry_examples(kind: str) -> list[Path]:
    """أمثلة المقترح من مكانها، أو مما نقله المعماري عند الضم."""
    folder = ROI_ENTRY if ROI_ENTRY.exists() else ROI_ENTRY_APPLIED
    return sorted((folder / kind).glob("*.json"))


@pytest.fixture
def roi_entry_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """العقود بمقترح ``roi-entry``. تعمل فوق نسخة تجهيز آخر إن وُجدت."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    target = folder / "roi-entry.schema.json"
    if not target.exists():
        body = _block(ROI_ENTRY_PROPOSAL, "roi-entry")
        target.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-209-cont: audit-event 1.48.0 و agent-team-plan 1.3.0 ---
RND_FACTORY_PROPOSAL = ROOT / ".pr" / "phase-b-rnd-factory-contracts.md"


def _rnd_factory_change(folder: Path, *, add: bool) -> None:
    def plan(schema: dict) -> None:  # type: ignore[type-arg]
        fields = schema["properties"]
        reason = fields["members"]["items"]["properties"]["invocation_reason"]
        for enum, block in ((fields["source"]["enum"], "plan-sources"),
                            (reason["properties"]["code"]["enum"], "plan-reasons")):  # fmt: skip
            names = _block(RND_FACTORY_PROPOSAL, block)
            enum[:] = [v for v in enum if v not in names] + (names if add else [])
        fields.pop("study", None)
        if add:
            fields["study"] = _block(RND_FACTORY_PROPOSAL, "plan-study")

    _edit(folder, "agent-team-plan", plan)
    _tracking_change(folder, add=add)


def _tracking_change(folder: Path, *, add: bool) -> None:
    def proposal(schema: dict) -> None:  # type: ignore[type-arg]
        fields = schema["properties"]
        names = _block(RND_FACTORY_PROPOSAL, "proposal-status")
        enum = fields["status"]["enum"]
        enum[:] = [v for v in enum if v not in names] + (names if add else [])
        fields.pop("framework_change", None)
        if add:
            fields["framework_change"] = _block(RND_FACTORY_PROPOSAL, "proposal-framework-change")

    _edit(folder, "proposal", proposal)
    _audit_names(folder, _block(RND_FACTORY_PROPOSAL, "audit-actions"), add=add)
    _clear()


@pytest.fixture
def tracking_contracts(proposed_advisor: Path) -> Path:
    """صندوق المقترحات ومعه تتبع الفجوة عبر النسخ."""
    _tracking_change(proposed_advisor, add=True)
    return proposed_advisor


@pytest.fixture
def rnd_factory_contracts(rnd_contracts: Path) -> Path:
    """عقود البحث والتطوير ومعها طلب البناء والإغلاق."""
    _rnd_factory_change(rnd_contracts, add=True)
    return rnd_contracts


@pytest.fixture
def without_rnd_factory_contracts(rnd_contracts: Path) -> Path:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    _rnd_factory_change(rnd_contracts, add=False)
    return rnd_contracts


# --- T-210: أحداث تصدير SIEM ---

SIEM_PROPOSAL = ROOT / ".pr" / "phase-b-siem-export-contracts.md"


@pytest.fixture
def siem_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(SIEM_PROPOSAL, "audit-actions"), add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_siem_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(SIEM_PROPOSAL, "audit-actions"), add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-213: أحداث النسخ والاستعادة ---

BACKUP_PROPOSAL = ROOT / ".pr" / "phase-b-retention-backup-contracts.md"


@pytest.fixture
def backup_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(BACKUP_PROPOSAL, "audit-actions"), add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_backup_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(BACKUP_PROPOSAL, "audit-actions"), add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-213-cont: أحداث الاحتفاظ ---

RETENTION_PROPOSAL = ROOT / ".pr" / "phase-b-retention-contracts.md"


@pytest.fixture
def retention_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(RETENTION_PROPOSAL, "audit-actions"), add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_retention_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(RETENTION_PROPOSAL, "audit-actions"), add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-214-cont: agent-team-plan 1.4.0 ---

WAITING_PROPOSAL = ROOT / ".pr" / "phase-b-isolation-fixes-contracts.md"


def _waiting_change(folder: Path, *, add: bool) -> None:
    def plan(schema: dict) -> None:  # type: ignore[type-arg]
        fields = schema["properties"]["proposal"]["properties"]
        for name, body in _block(WAITING_PROPOSAL, "proposal-waiting").items():
            fields.pop(name, None)
            if add:
                fields[name] = body

    _edit(folder, "agent-team-plan", plan)
    _clear()


@pytest.fixture
def waiting_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    _waiting_change(folder, add=True)
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_waiting_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    _waiting_change(folder, add=False)
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-213-cont: أحداث خروج الجهة ---

TENANT_EXIT_PROPOSAL = ROOT / ".pr" / "phase-b-tenant-exit-contracts.md"


@pytest.fixture
def tenant_exit_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(TENANT_EXIT_PROPOSAL, "audit-actions"), add=True)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_tenant_exit_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(TENANT_EXIT_PROPOSAL, "audit-actions"), add=False)
    _clear()
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-420: project و task 1.0.0 و audit-event 1.53.0 ---

WORK_PROPOSAL = ROOT / ".pr" / "m1-work-projects-contracts.md"
WORK_CONTRACTS = ("project", "task")


def _work_change(folder: Path, *, add: bool) -> None:
    for name in WORK_CONTRACTS:
        target = folder / f"{name}.schema.json"
        if not add:
            target.unlink(missing_ok=True)
        elif not target.exists():
            text = json.dumps(_block(WORK_PROPOSAL, name), ensure_ascii=False)
            target.write_text(text, encoding="utf-8")
    _audit_names(folder, _block(WORK_PROPOSAL, "audit-actions"), add=add)
    _clear()


@pytest.fixture
def work_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = _contracts_copy(tmp_path, monkeypatch)
    _work_change(folder, add=True)
    yield folder
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_work_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:
        folder = _contracts_copy(tmp_path, monkeypatch)
    _work_change(folder, add=False)
    yield folder
    monkeypatch.undo()
    _clear()


# --- T-410: أحداث مصدر المجلد المحلي ---

SOURCE_PROPOSAL = ROOT / ".pr" / "m1-folder-source-contracts.md"


def _source_actions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, add: bool,
                    proposal: Path = SOURCE_PROPOSAL) -> Path:  # fmt: skip
    folder = contracts.CONTRACTS_DIR
    if folder.parent != tmp_path:  # مثبّت آخر نسخها قبله في الاختبار نفسه
        folder = _contracts_copy(tmp_path, monkeypatch)
    _audit_names(folder, _block(proposal, "audit-actions"), add=add)
    _clear()
    return folder


@pytest.fixture
def source_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    yield _source_actions(tmp_path, monkeypatch, add=True)
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_source_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    yield _source_actions(tmp_path, monkeypatch, add=False)
    monkeypatch.undo()
    _clear()


# --- T-421: run و run-step 1.0.0 و audit-event 1.55.0 ---

RUN_PROPOSAL = ROOT / ".pr" / "m1-work-runs-contracts.md"
RUN_CONTRACTS = ("run", "run-step")


def _run_change(folder: Path, *, add: bool) -> None:
    for name in RUN_CONTRACTS:
        target = folder / f"{name}.schema.json"
        if not add:
            target.unlink(missing_ok=True)
        elif not target.exists():
            text = json.dumps(_block(RUN_PROPOSAL, name), ensure_ascii=False)
            target.write_text(text, encoding="utf-8")
    _audit_names(folder, _block(RUN_PROPOSAL, "audit-actions"), add=add)
    _clear()


@pytest.fixture
def run_contracts(work_contracts: Path) -> Path:
    """مع عقود T-420، فالتشغيل فوق المهمة."""
    _run_change(work_contracts, add=True)
    return work_contracts


@pytest.fixture
def without_run_contracts(work_contracts: Path) -> Path:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    _run_change(work_contracts, add=False)
    return work_contracts


# --- T-410، الشريحة 3: حدثا ربط المصدر بالمشروع (audit-event 1.56.0) ---

SOURCE_LINK_PROPOSAL = ROOT / ".pr" / "m1-extraction-worker-contracts.md"


@pytest.fixture
def source_link_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    yield _source_actions(tmp_path, monkeypatch, add=True, proposal=SOURCE_LINK_PROPOSAL)
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_source_link_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    yield _source_actions(tmp_path, monkeypatch, add=False, proposal=SOURCE_LINK_PROPOSAL)
    monkeypatch.undo()
    _clear()


# --- T-437: run 1.1.0 و audit-event 1.57.0 ---

CONTROL_PROPOSAL = ROOT / ".pr" / "m1-run-control-contracts.md"


def _control_change(folder: Path, *, add: bool) -> None:
    fields = _block(CONTROL_PROPOSAL, "run-properties")

    def change(schema: dict) -> None:  # type: ignore[type-arg]
        for name in fields:
            schema["properties"].pop(name, None)
        if add:
            schema["x-version"] = "1.1.0"
            schema["properties"] |= fields
            for name, text in _block(CONTROL_PROPOSAL, "run-descriptions").items():
                schema["properties"][name]["description"] = text

    _edit(folder, "run", change)
    _audit_names(folder, _block(CONTROL_PROPOSAL, "audit-actions"), add=add)
    _clear()


@pytest.fixture
def control_contracts(run_contracts: Path) -> Path:
    _control_change(run_contracts, add=True)
    return run_contracts


@pytest.fixture
def without_control_contracts(run_contracts: Path) -> Path:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    _control_change(run_contracts, add=False)
    return run_contracts


# --- T-430، الشريحة 3: حدث البحث عن شخص لمشروع (audit-event 1.58.0) ---

LOOKUP_PROPOSAL = ROOT / ".pr" / "m1-diwan-members-contracts.md"


@pytest.fixture
def lookup_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    yield _source_actions(tmp_path, monkeypatch, add=True, proposal=LOOKUP_PROPOSAL)
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_lookup_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    yield _source_actions(tmp_path, monkeypatch, add=False, proposal=LOOKUP_PROPOSAL)
    monkeypatch.undo()
    _clear()


# --- T-411: حدثا استبعاد ملف وإعادته (audit-event 1.59.0) ---

COVERAGE_PROPOSAL = ROOT / ".pr" / "m1-file-coverage-contracts.md"


@pytest.fixture
def coverage_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    yield _source_actions(tmp_path, monkeypatch, add=True, proposal=COVERAGE_PROPOSAL)
    monkeypatch.undo()
    _clear()


@pytest.fixture
def without_coverage_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    yield _source_actions(tmp_path, monkeypatch, add=False, proposal=COVERAGE_PROPOSAL)
    monkeypatch.undo()
    _clear()


# --- T-426: artifact 1.0.0 و audit-event 1.60.0 ---

ARTIFACT_PROPOSAL = ROOT / ".pr" / "m1-artifacts-contracts.md"


def _artifact_change(folder: Path, *, add: bool) -> None:
    target = folder / "artifact.schema.json"
    if not add:
        target.unlink(missing_ok=True)
    elif not target.exists():
        text = json.dumps(_block(ARTIFACT_PROPOSAL, "artifact"), ensure_ascii=False)
        target.write_text(text, encoding="utf-8")
    _audit_names(folder, _block(ARTIFACT_PROPOSAL, "audit-actions"), add=add)
    _clear()


@pytest.fixture
def artifact_contracts(control_contracts: Path) -> Path:
    """مع عقود التشغيل، فالمخرج تكتبه خطوة."""
    _artifact_change(control_contracts, add=True)
    return control_contracts


@pytest.fixture
def without_artifact_contracts(control_contracts: Path) -> Path:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    _artifact_change(control_contracts, add=False)
    return control_contracts


# --- T-435: run 1.2.0 و run-step 1.1.0 ---

LEVEL_PROPOSAL = ROOT / ".pr" / "m1-autonomy-contracts.md"


def _level_change(folder: Path, *, add: bool) -> None:
    meaning, needs = (_block(LEVEL_PROPOSAL, f"{n}-properties") for n in ("autonomy", "step"))

    def described(schema: dict, block: str) -> None:  # type: ignore[type-arg]
        for name, text in _block(LEVEL_PROPOSAL, block).items():
            schema["properties"][name]["description"] = text

    def run(schema: dict) -> None:  # type: ignore[type-arg]
        fields = schema["properties"]["autonomy"]["properties"]
        for name in meaning:
            fields.pop(name, None)
        if add:
            schema["x-version"] = "1.2.0"
            fields.update(meaning)
            described(schema, "run-descriptions")

    def step(schema: dict) -> None:  # type: ignore[type-arg]
        status = schema["properties"]["status"]["enum"]
        status[:] = [s for s in status if s != "skipped"] + (["skipped"] if add else [])
        for name in needs:
            schema["properties"].pop(name, None)
        if add:
            schema["x-version"] = "1.1.0"
            schema["properties"] |= needs
            described(schema, "step-descriptions")

    _edit(folder, "run", run)
    _edit(folder, "run-step", step)
    _clear()


@pytest.fixture
def level_contracts(artifact_contracts: Path) -> Path:
    """مع عقد المخرج، فهو ناتج ``L2``."""
    _level_change(artifact_contracts, add=True)
    return artifact_contracts


@pytest.fixture
def without_level_contracts(artifact_contracts: Path) -> Path:
    """قبل الضم، حتى بعد أن يضمه المعماري."""
    _level_change(artifact_contracts, add=False)
    return artifact_contracts

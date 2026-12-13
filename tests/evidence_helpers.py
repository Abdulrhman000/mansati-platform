"""مساعدات اختبارات سجل الأدلة (T-106): خدمة على مخزن مؤقت، وإطار منشور بشكل منظومة أبوظبي
الاصطناعي، وفاعلون بأدوار ونطاقات، والإجراءات المقترحة في ``audit-event`` خلف مثبّت.

**المقترح (``.pr/phase-a-evidence-ledger-contracts.md``):** ``evidence.created`` و
``evidence.locked`` و ``evidence.replaced`` و ``evidence.personal_read``.
``proposed_evidence_audit`` يضمها إلى العقد المحمّل طوال الاختبار ثم يزيلها؛
حين يضمها المعماري عند الدمج يصير بلا أثر.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from app.commercial.api import LicenseState
from app.evidence.api import EvidenceService, EvidenceSettings
from app.framework.api import FrameworkService, FrameworkSettings, published
from app.integration.api import FileImport, FileStore, ImportLimits
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.contracts import load_schema
from tests import framework_samples as f
from tests.integration.test_organization_pg import Gate

T0 = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
FW = "ADGPEM-SYN"
KEY = f"{FW}:1.1"
OTHER_KEY = f"{FW}:1.2"
PROPOSED = ("evidence.created", "evidence.locked", "evidence.replaced", "evidence.personal_read")
ACTIVE = LicenseState.ACTIVE


def files(tmp_path) -> FileImport:
    return FileImport(
        ImportLimits.from_defaults(), FileStore(tmp_path / "files"), Gate(), clock=lambda: T0
    )


def ledger(tmp_path, settings: EvidenceSettings | None = None) -> EvidenceService:
    return EvidenceService(
        files(tmp_path), settings or EvidenceSettings.from_defaults(), clock=lambda: T0
    )


def publish_framework(database, org, tmp_path) -> dict[str, object]:
    """إطار منشور؛ يعيد معرّفه وبنوده بالرمز (``NodeRef``)."""
    frameworks = FrameworkService(
        files(tmp_path), FrameworkSettings.from_defaults(), clock=lambda: T0
    )
    with database.app_conn() as conn:
        fid = uuid.UUID(
            frameworks.import_xlsx(conn, org.admin(), f.xlsx(), "fw.xlsx")["framework_id"]
        )
        frameworks.publish(conn, f.publisher(org), fid, 1)
    with database.app_scope(org.id) as conn:
        nodes = {n.code: n for n in published(conn, fid)}
    return {"framework_id": fid, "nodes": nodes}


def person(org, role: Role | None, scope: str | None = "tenant", user=None) -> Subject:
    """فاعل بدور ونطاق: ``tenant``، أو مفتاح معيار، أو ``unit:<uuid>``."""
    grants: set[Grant] = set()
    if role is not None:
        if scope == "tenant":
            grants.add(Grant(role))
        elif scope is not None and scope.startswith("unit:"):
            grants.add(Grant(role, Scope(ScopeKind.DEPARTMENT, scope[5:])))
        elif scope is not None:
            grants.add(Grant(role, Scope(ScopeKind.CRITERION, scope)))
    return Subject(user or uuid.uuid4(), org.id, frozenset(grants), ACTIVE)


@pytest.fixture
def proposed_evidence_audit() -> Iterator[None]:
    enum = load_schema("audit-event")["properties"]["action"]["enum"]
    added = [a for a in PROPOSED if a not in enum]
    enum.extend(added)
    yield
    for action in added:
        enum.remove(action)


def audits(database, org, action: str) -> list[tuple[object, ...]]:
    with database.app_scope(org.id) as conn:
        return conn.execute(
            "SELECT outcome, details, resource->>'id' FROM audit.events WHERE"
            " action = %s ORDER BY seq",
            (action,),
        ).fetchall()

"""T-101d على PostgreSQL حقيقي: استيراد الهيكل عبر منفذ الموصلات (T-016) كله أو لا شيء، وملف
مولّد بـ 500 وحدة ضمن المهلة، والأسطر الخاطئة والدورية والمكررة، والتدقيق، والعزل بين المستأجرين،
والقراءة والسلاسل (C2؛ DS-02.R008، DS-02.R001)."""

from __future__ import annotations

import statistics
import time
import uuid
from datetime import UTC, datetime

import pytest

from app.commercial.api import LicenseState
from app.integration.api import (
    CapabilityGate,
    ConnectorRefused,
    FileImport,
    FileRejected,
    FileStore,
    ImportLimits,
)
from app.organization import record
from app.organization.record import OrgNotFound
from app.organization.service import (
    IMPORTED_ACTION,
    REJECTED_ACTION,
    OrgImportInvalid,
    OrgService,
    OrgSettings,
    audit_wired,
)
from app.policy.api import CapabilityDecision, Grant, PermissionDenied, Role, Subject
from app.shared.config import load_defaults
from app.shared.contracts import ContractError, validate
from tests import org_samples as o
from tests.integration.test_auth_pg import _org

T0 = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
SETTINGS = OrgSettings.from_defaults()


class Gate:
    def __init__(self, allowed: bool = True) -> None:
        self.allowed = allowed

    def capability_check(self, tenant_id, name):
        if self.allowed:
            return CapabilityDecision(True, "allowed")
        return CapabilityDecision(False, "not_entitled", upgrade_tier="gov")


def service(tmp_path, gate: CapabilityGate | None = None, settings=SETTINGS) -> OrgService:
    files = FileImport(ImportLimits.from_defaults(), FileStore(tmp_path / "files"), gate or Gate(),
                       clock=lambda: T0)  # fmt: skip
    return OrgService(files, settings, clock=lambda: T0)


@pytest.fixture
def orgs(database):
    return _org(database, "org-a"), _org(database, "org-b")


@pytest.fixture
def svc(tmp_path):
    return service(tmp_path)


def member(org, role):
    return Subject(uuid.uuid4(), org.id, frozenset({Grant(role)}), LicenseState.ACTIVE)


def do_import(database, svc, subject, data, name="هيكل.xlsx", entity="units"):
    with database.app_conn() as conn:
        return svc.import_file(conn, subject, data, name, entity, ip="10.0.0.1")


def read(database, svc, subject, fn="graph", *args):
    with database.app_conn() as conn:
        return getattr(svc, fn)(conn, subject, *args)


def audits(database, org, action):
    with database.app_scope(org.id) as conn:
        return conn.execute(
            "SELECT outcome, actor, resource, details FROM audit.events WHERE action = %s"
            " ORDER BY seq", (action,)).fetchall()  # fmt: skip


def counts(database, org):
    with database.app_scope(org.id) as conn:
        return tuple(conn.execute(f"SELECT count(*) FROM organization.{t}").fetchone()[0]  # noqa: S608
                     for t in ("units", "positions", "people", "unit_links"))  # fmt: skip


# --- 500 وحدة ---


def test_500_units_import_within_the_setting_and_read_back(database, svc, orgs):
    a, _ = orgs
    data = o.org_xlsx()
    started = time.perf_counter()
    result = do_import(database, svc, a.admin(), data)
    elapsed = time.perf_counter() - started
    assert elapsed < SETTINGS.max_seconds, f"استيراد 500 وحدة استغرق {elapsed:.2f} ث"
    assert result["units"] == {"created": 500, "updated": 0}
    assert result["positions"] == result["people"] == {"created": 500, "updated": 0}
    assert result["links"] == {"created": 40, "updated": 0}
    assert counts(database, a) == (500, 500, 500, 40)
    budget = load_defaults()["nfr.api_latency_p95_ms"].value / 1000
    reviewer, times = member(a, Role.REVIEWER), []
    for _ in range(5):
        started = time.perf_counter()
        graph = read(database, svc, reviewer)
        times.append(time.perf_counter() - started)
    # الحد لأغلب القراءات لا لكل قراءة: توقف عابر للجهاز لا يحكم على الكود.
    assert statistics.median(times) < budget, times
    assert len(graph["units"]) == 500 and len(graph["links"]) == 40
    for unit in graph["units"]:
        validate("organization-unit", unit)
    [(outcome, actor, resource, details)] = audits(database, a, IMPORTED_ACTION)
    assert (outcome, actor["id"], actor["ip"]) == ("success", str(a.admin_id), "10.0.0.1")
    assert resource == {"type": "org_graph", "id": result["file_id"]}
    assert details["units"] == {"created": 500, "updated": 0} and len(details["sha256"]) == 64
    assert len(audits(database, a, "connector.file_imported")) == 1


def test_reimport_is_idempotent_and_update_counts(database, svc, orgs):
    a, _ = orgs
    do_import(database, svc, a.admin(), o.org_xlsx(o.org_rows(1, 2, 2)))
    again = do_import(database, svc, a.admin(), o.org_xlsx(o.org_rows(1, 2, 2)))
    assert again["units"] == again["people"] == {"created": 0, "updated": 0}
    rows = o.org_rows(1, 2, 2)
    rows["الوحدات"][1][1] = "القطاع الأول"
    changed = do_import(database, svc, a.admin(), o.org_xlsx(rows))
    assert changed["units"] == {"created": 0, "updated": 1}


def test_csv_import_of_units_then_positions(database, svc, orgs):
    a, _ = orgs
    units = o.units_csv([["S", "القطاع", "", "قطاع", ""], ["D", "الإدارة", "", "إدارة", "S"]])
    assert do_import(database, svc, a.admin(), units, "units.csv")["units"]["created"] == 2
    positions = o.s.csv_file([o.POSITIONS_HEADER, ["P", "مدير", "D", ""]])
    result = do_import(database, svc, a.admin(), positions, "p.csv", "positions")
    assert result["positions"] == {"created": 1, "updated": 0}


# --- كل شيء أو لا شيء ---


def test_bad_cyclic_and_duplicate_rows_write_nothing(database, svc, orgs):
    a, _ = orgs
    rows = o.org_rows()
    rows["الوحدات"] += [
        ["S1", "مكرر", "", "قطاع", ""],  # مكرر
        ["CY1", "دورة 1", "", "إدارة", "CY2"],
        ["CY2", "دورة 2", "", "إدارة", "CY1"],
    ]
    rows["الوظائف"].append(["P-BAD", "وظيفة", "NOPE", ""])
    with pytest.raises(OrgImportInvalid) as info:
        do_import(database, svc, a.admin(), o.org_xlsx(rows))
    assert [(e["sheet"], e["line"], e["code"]) for e in info.value.errors] == [
        ("الوحدات", 502, "duplicate")]  # المرحلة الأولى توقف الفحص  # fmt: skip
    rows["الوحدات"].pop(501)
    with pytest.raises(OrgImportInvalid) as info:
        do_import(database, svc, a.admin(), o.org_xlsx(rows))
    assert [(e["sheet"], e["line"], e["code"]) for e in info.value.errors] == [
        ("الوحدات", 502, "cycle"), ("الوظائف", 502, "unknown_unit")]  # fmt: skip
    assert info.value.errors[0]["message"].startswith("الوحدات، السطر 502: دورة")
    assert "لم يُكتب منه شيء" in info.value.message
    assert counts(database, a) == (0, 0, 0, 0)
    assert audits(database, a, IMPORTED_ACTION) == []
    assert audits(database, a, "connector.file_imported") == []
    assert len(audits(database, a, REJECTED_ACTION)) == (2 if audit_wired(REJECTED_ACTION) else 0)


def test_reported_errors_are_capped_but_counted(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path, settings=OrgSettings(10, 3))
    bad = o.units_csv([[f"X{i}", "س", "", "مديرية", ""] for i in range(7)])
    with pytest.raises(OrgImportInvalid) as info:
        do_import(database, svc, a.admin(), bad, "u.csv")
    assert (info.value.total, len(info.value.errors)) == (7, 3)


def test_unsafe_file_is_rejected_by_the_connector(database, svc, orgs):
    a, _ = orgs
    with pytest.raises(FileRejected) as info:
        do_import(database, svc, a.admin(), o.org_xlsx(), "هيكل.csv")
    assert info.value.code == "extension_mismatch"
    assert counts(database, a) == (0, 0, 0, 0)


def test_connector_capability_refused_writes_nothing(database, tmp_path, orgs):
    a, _ = orgs
    with pytest.raises(ConnectorRefused):
        do_import(database, service(tmp_path, Gate(False)), a.admin(), o.org_xlsx())
    assert counts(database, a) == (0, 0, 0, 0) and audits(database, a, IMPORTED_ACTION) == []


# --- الصلاحيات والعزل ---


@pytest.mark.parametrize("role", [Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER])
def test_only_system_admin_imports(database, svc, orgs, role):
    a, _ = orgs
    with pytest.raises(PermissionDenied):
        do_import(database, svc, member(a, role), o.org_xlsx())
    assert read(database, svc, member(a, role)) == {
        "units": [], "positions": [], "people": [], "links": [], "masked": True}  # fmt: skip


def test_expired_licence_blocks_import_not_read(database, svc, orgs):
    a, _ = orgs
    expired = Subject(a.admin_id, a.id, a.admin().grants, LicenseState.EXPIRED)
    with pytest.raises(PermissionDenied):
        do_import(database, svc, expired, o.org_xlsx())
    assert read(database, svc, expired)["units"] == []


def test_tenants_are_isolated(database, svc, orgs):
    a, b = orgs
    do_import(database, svc, a.admin(), o.org_xlsx(o.org_rows(1, 1, 1)))
    unit_id = read(database, svc, a.admin())["units"][0]["id"]
    assert read(database, svc, b.admin())["units"] == []
    with pytest.raises(OrgNotFound):
        read(database, svc, b.admin(), "unit_chain", uuid.UUID(unit_id))
    with pytest.raises(OrgNotFound):
        read(database, svc, b.admin(), "graph", uuid.UUID(unit_id))
    # الرموز نفسها في مستأجر آخر مستقلة.
    result = do_import(database, svc, b.admin(), o.org_xlsx(o.org_rows(1, 1, 1)))
    assert result["units"] == {"created": 3, "updated": 0}


# --- القراءة والسلاسل ---


def test_subtree_and_chains(database, svc, orgs):
    a, _ = orgs
    do_import(database, svc, a.admin(), o.org_xlsx(o.org_rows(2, 2, 2)))
    graph = read(database, svc, a.admin())
    ids = {u["code"]: uuid.UUID(u["id"]) for u in graph["units"]}
    sub = read(database, svc, a.admin(), "graph", ids["S1.D2"])
    assert [u["code"] for u in sub["units"]] == ["S1.D2", "S1.D2.C1", "S1.D2.C2"]
    assert [p["code"] for p in sub["positions"]] == ["P-S1.D2", "P-S1.D2.C1", "P-S1.D2.C2"]
    assert [p["code"] for p in sub["people"]] == ["E-S1.D2", "E-S1.D2.C1", "E-S1.D2.C2"]
    assert sub["links"] == []
    s1 = read(database, svc, a.admin(), "graph", ids["S1"])
    assert len(s1["links"]) == 1 and s1["links"][0]["kind"] == "depends_on"
    chain = read(database, svc, a.admin(), "unit_chain", ids["S1.D2.C1"])
    assert [u["code"] for u in chain] == ["S1.D2.C1", "S1.D2", "S1"]
    position = next(p for p in graph["positions"] if p["code"] == "P-S1.D2.C1")
    line = read(database, svc, a.admin(), "reporting_chain", uuid.UUID(position["id"]))
    assert [p["code"] for p in line] == ["P-S1.D2.C1", "P-S1.D2", "P-S1"]
    with pytest.raises(OrgNotFound):
        read(database, svc, a.admin(), "reporting_chain", uuid.uuid4())


def test_people_without_position_appear_in_full_graph_only(database, svc, orgs):
    a, _ = orgs
    do_import(database, svc, a.admin(), o.org_xlsx(o.org_rows(1, 1, 1)))
    people = o.s.csv_file([o.PEOPLE_HEADER, ["E-FREE", "بلا وظيفة", "", ""]])
    do_import(database, svc, a.admin(), people, "people.csv", "people")
    graph = read(database, svc, a.admin())
    free = next(p for p in graph["people"] if p["code"] == "E-FREE")
    assert free["position_id"] is None and free["leadership_level"] is None
    root = uuid.UUID(graph["units"][0]["id"])
    assert "E-FREE" not in {
        p["code"] for p in read(database, svc, a.admin(), "graph", root)["people"]
    }


# --- التحقق من العقد عند الكتابة لا عند قراءة الرسم (Q-273، T-105-cont) ---


def test_graph_read_does_not_validate_each_item_and_items_still_match(database, svc, orgs):
    a, _ = orgs
    do_import(database, svc, a.admin(), o.org_xlsx(o.org_rows(1, 2, 2)))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(record, "validate", _refuse)
        graph = read(database, svc, a.admin())
    for name, contract in (("units", "organization-unit"), ("people", "person-profile"),
                           ("positions", "organization-position")):  # fmt: skip
        assert graph[name]
        for doc in graph[name]:
            validate(contract, doc)


def test_a_write_outside_the_contract_is_rolled_back(database, svc, orgs, monkeypatch):
    a, _ = orgs
    monkeypatch.setattr(record, "validate", _refuse)
    with pytest.raises(ContractError):
        do_import(database, svc, a.admin(), o.org_xlsx(o.org_rows(1, 2, 2)))
    assert counts(database, a) == (0, 0, 0, 0)


@pytest.mark.parametrize("contract", ["organization-unit", "organization-position",
                                      "person-profile"])  # fmt: skip
def test_created_and_updated_rows_are_validated_on_write(
    database, svc, orgs, monkeypatch, contract
):
    a, _ = orgs
    seen = []
    monkeypatch.setattr(record, "validate", lambda name, doc: seen.append((name, doc["code"])))
    rows = o.org_rows(1, 2, 2)
    do_import(database, svc, a.admin(), o.org_xlsx(rows))
    assert [c for n, c in seen if n == contract]
    seen.clear()
    sheet = {"organization-unit": "الوحدات", "organization-position": "الوظائف",
             "person-profile": "الأشخاص"}[contract]  # fmt: skip
    rows[sheet][1][1] = "اسم جديد"
    do_import(database, svc, a.admin(), o.org_xlsx(rows))
    assert seen == [(contract, rows[sheet][1][0])]  # المتغير وحده


def _refuse(contract, _doc):
    raise ContractError(contract, [])

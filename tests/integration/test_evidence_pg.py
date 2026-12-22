# ruff: noqa: F811 - تجهيزات pytest مستوردة من tests.evidence_helpers و test_evidence_pg
"""T-106 على PostgreSQL حقيقي: الأدلة بكل صيغ T-016، والأدلة الفرعية، ودورة الاعتماد بفصل المهام،
والقفل والبديل المُدقَّق، وفرض القاعدة نفسها، والمؤشرات، والجاهزية (C4؛ DS-07.R011، DS-06.R007)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.evidence.api import EvidenceConflict, EvidenceInvalid, EvidenceNotFound, EvidenceSettings
from app.integration.api import FileRejected
from app.organization.api import OrgService, OrgSettings
from app.policy.api import Grant, PermissionDenied, Role, Scope, ScopeKind, Subject, authorize
from app.shared.contracts import load_schema, validate
from tests import file_samples as s
from tests.evidence_helpers import (
    KEY,
    OTHER_KEY,
    T0,
    audits,
    files,
    ledger,
    person,
    proposed_evidence_audit,  # noqa: F401 - مثبّت
    publish_framework,
)
from tests.integration.test_auth_pg import _org
from tests.org_samples import org_rows, org_xlsx

FORMATS = [
    ("csv_file", "a.csv"),
    ("docx", "a.docx"),
    ("xlsx", "a.xlsx"),
    ("pptx", "a.pptx"),
    ("pdf", "a.pdf"),
    ("eml", "a.eml"),
    ("msg", "a.msg"),
    ("png", "a.png"),
    ("jpeg", "a.jpg"),
    ("webp", "a.webp"),
]


@pytest.fixture
def world(database, tmp_path):
    org, other = _org(database, "ev-a"), _org(database, "ev-b")
    fw = publish_framework(database, org, tmp_path)
    return {"org": org, "other": other, "svc": ledger(tmp_path), **fw}


def run(database, fn, *args, **kwargs):
    with database.app_conn() as conn:
        return fn(conn, *args, **kwargs)


def node(world, code):
    return world["nodes"][code]


def upload(database, world, data, name, code="1.1.1", who=None, **fields):
    who = who or person(world["org"], Role.EVIDENCE_CONTRIBUTOR)
    body = {"subcriterion_id": str(node(world, code).id), "title_ar": "دليل", **fields}
    return run(database, world["svc"].create, who, data, name, body)


def approved(database, world, data=None, name="a.png", code="1.1.1", **fields):
    created = upload(database, world, data or s.png(), name, code, **fields)
    item = uuid.UUID(created["id"])
    run(database, world["svc"].submit, person(world["org"], Role.EVIDENCE_CONTRIBUTOR), item)
    run(database, world["svc"].approve, person(world["org"], Role.REVIEWER), item)
    return item


# --- الصيغ والبصمة والبيانات الوصفية (DS-07.R011، A17) ---


@pytest.mark.parametrize(("sample", "name"), FORMATS)
def test_every_t016_format_becomes_evidence_with_sha256_and_metadata(database, world, sample, name):
    data = getattr(s, sample)()
    created = upload(database, world, data, name)
    assert created["sha256"] == hashlib.sha256(data).hexdigest()
    reviewer = person(world["org"], Role.REVIEWER)
    got = run(database, world["svc"].get, reviewer, uuid.UUID(created["id"]))
    validate("evidence-item", got["evidence"])
    assert got["evidence"]["status"] == "draft" and got["criterion_key"] == KEY
    assert got["evidence"]["file"]["media_type"] == created["media_type"]
    assert got["evidence"]["extracted_metadata"]["kind"] in ("email", "image", "document", "table")
    assert got["evidence"]["subcriterion_id"] == str(node(world, "1.1.1").id)


def test_spoofed_extension_is_rejected_and_the_rejection_audit_is_kept(database, world):
    """Q-155: حدث الرفض في معاملتنا يُثبَّت قبل إعادة الخطأ."""
    with pytest.raises(FileRejected) as err:
        upload(database, world, s.png(), "a.pdf")
    assert err.value.code == "extension_mismatch"
    assert [r[0] for r in audits(database, world["org"], "connector.file_rejected")] == ["failure"]
    with database.app_scope(world["org"].id) as conn:
        assert conn.execute("SELECT count(*) FROM evidence.items").fetchone()[0] == 0


def test_size_setting_applies_below_the_contract_cap(database, world, tmp_path):
    small = EvidenceSettings(10, 50, 200, 200, EvidenceSettings.from_defaults().index)
    world["svc"] = ledger(tmp_path, small)
    with pytest.raises(FileRejected) as err:
        upload(database, world, s.png(), "a.png")
    assert err.value.code == "too_large"
    with pytest.raises(ValueError):
        EvidenceSettings(52428801, 50, 200, 200, small.index)


def test_email_attachments_become_sub_evidence_with_their_own_cycle(database, world):
    data = s.eml(
        [
            ("r.png", s.png(), "image/png"),
            ("t.csv", s.csv_file(), "text/csv"),
            ("x.pdf", s.png(), "application/pdf"),
        ]
    )
    created = upload(database, world, data, "m.eml")
    assert len(created["sub_evidence"]) == 2
    assert created["rejected_attachments"] == [{"name": "x.pdf", "code": "extension_mismatch"}]
    reviewer = person(world["org"], Role.REVIEWER, KEY)
    got = run(database, world["svc"].get, reviewer, uuid.UUID(created["id"]))
    assert got["masked"] is False
    meta = got["evidence"]["extracted_metadata"]
    assert meta["from"] == "planning@example.gov" and meta["attachments_count"] == 3
    children = got["sub_evidence"]
    assert {c["evidence"]["parent_evidence_id"] for c in children} == {created["id"]}
    assert {c["evidence"]["file"]["sha256"] for c in children} == {
        hashlib.sha256(s.png()).hexdigest(),
        hashlib.sha256(s.csv_file()).hexdigest(),
    }
    for child in children:
        validate("evidence-item", child["evidence"])
        assert child["evidence"]["status"] == "draft"
    first = uuid.UUID(children[0]["evidence"]["id"])
    contributor = person(world["org"], Role.EVIDENCE_CONTRIBUTOR, KEY)
    run(database, world["svc"].submit, contributor, first)
    run(database, world["svc"].approve, reviewer, first)
    parent = run(database, world["svc"].get, reviewer, uuid.UUID(created["id"]))
    assert parent["evidence"]["status"] == "draft"


def test_personal_fields_are_masked_without_the_personal_right(
    database, world, proposed_evidence_audit
):
    created = upload(database, world, s.eml(), "m.eml")
    owner = person(world["org"], Role.CRITERION_OWNER, KEY)
    got = run(database, world["svc"].get, owner, uuid.UUID(created["id"]))
    meta = got["evidence"]["extracted_metadata"]
    assert got["masked"] is True and meta["from"] == "***" and meta["to"] == ["***", "***"]
    assert got["evidence"]["submitted_by"] == "***" and meta["subject"] == "تقرير الربع الأول"
    assert audits(database, world["org"], "evidence.personal_read") == []
    reviewer = person(world["org"], Role.REVIEWER, KEY)
    shown = run(database, world["svc"].list_items, reviewer, {})
    assert shown["items"][0]["evidence"]["extracted_metadata"]["from"] == "planning@example.gov"
    assert audits(database, world["org"], "evidence.personal_read")[0][1] == {"count": 1}


# --- الدورة وفصل المهام (CLAUDE.md §3.4) ---


def test_lifecycle_with_separation_of_duties_and_reasons(database, world):
    uploader = person(world["org"], Role.EVIDENCE_CONTRIBUTOR, KEY)
    created = upload(database, world, s.png(), "a.png", who=uploader)
    item = uuid.UUID(created["id"])
    svc = world["svc"]
    with pytest.raises(EvidenceConflict) as err:
        run(database, svc.approve, person(world["org"], Role.REVIEWER), item)
    assert err.value.code == "not_submitted"
    run(database, svc.submit, uploader, item)
    with pytest.raises(EvidenceConflict):
        run(database, svc.submit, uploader, item)
    self_review = person(world["org"], Role.REVIEWER, user=uploader.user_id)
    with pytest.raises(PermissionDenied):
        run(database, svc.approve, self_review, item)
    with pytest.raises(EvidenceInvalid):
        run(database, svc.reject, person(world["org"], Role.REVIEWER), item, "  ")
    reviewer = person(world["org"], Role.REVIEWER)
    done = run(database, svc.reject, reviewer, item, "الوثيقة غير موقعة")
    assert done["status"] == "rejected"
    got = run(database, svc.get, reviewer, item)
    assert got["evidence"]["rejection_reason_ar"] == "الوثيقة غير موقعة"
    assert got["evidence"]["decided_by"] == str(reviewer.user_id)
    validate("evidence-item", got["evidence"])
    actions = [
        a
        for a in ("evidence.metadata_extracted", "evidence.submitted", "evidence.rejected")
        if audits(database, world["org"], a)
    ]
    assert len(actions) == 3


def test_system_actor_never_approves(database, world):
    from app.policy.api import Subject

    item = uuid.UUID(upload(database, world, s.png(), "a.png")["id"])
    run(database, world["svc"].submit, person(world["org"], Role.EVIDENCE_CONTRIBUTOR), item)
    system = Subject.for_system(world["org"].id, person(world["org"], None).license_state)
    with pytest.raises(PermissionDenied):
        run(database, world["svc"].approve, system, item)


def test_database_refuses_approval_paths_the_code_would_never_take(database, world):
    item = uuid.UUID(upload(database, world, s.png(), "a.png")["id"])
    with database.app_scope(world["org"].id) as conn:
        uploader = conn.execute(
            "SELECT submitted_by FROM evidence.items WHERE id = %s", (item,)
        ).fetchone()[0]
    bad = [
        (
            "UPDATE evidence.items SET status = 'approved', submitted_at = now(), decided_by = %s,"
            " decided_at = now() WHERE id = %s",
            (uuid.uuid4(), item),
            psycopg.errors.RestrictViolation,
        ),
        (
            "UPDATE evidence.items SET status = 'submitted', submitted_at = now(), decided_by = %s"
            " WHERE id = %s",
            (uploader, item),
            psycopg.errors.CheckViolation,
        ),
        (
            "UPDATE evidence.items SET title_enc = title_enc WHERE id = %s",
            (item,),
            psycopg.errors.InsufficientPrivilege,
        ),
        ("DELETE FROM evidence.items WHERE id = %s", (item,), psycopg.errors.InsufficientPrivilege),
    ]
    for sql, params, error in bad:
        with pytest.raises(error), database.app_scope(world["org"].id) as conn:
            conn.execute(sql, params)
    with database.app_scope(world["org"].id) as conn:
        conn.execute(
            "UPDATE evidence.items SET status = 'submitted', submitted_at = now() WHERE id = %s",
            (item,),
        )
    for decider in (uploader, uuid.UUID(int=0)):
        with pytest.raises(psycopg.errors.CheckViolation), database.app_scope(world["org"].id) as c:
            c.execute(
                "UPDATE evidence.items SET status = 'approved', decided_by = %s,"
                " decided_at = now() WHERE id = %s",
                (decider, item),
            )


def test_evidence_links_only_published_nodes_and_known_requirements(database, world):
    with pytest.raises(EvidenceNotFound):
        run(
            database,
            world["svc"].create,
            person(world["org"], Role.EVIDENCE_CONTRIBUTOR),
            s.png(),
            "a.png",
            {"subcriterion_id": str(uuid.uuid4()), "title_ar": "x"},
        )
    with pytest.raises(EvidenceInvalid) as err:
        upload(database, world, s.png(), "a.png", requirement_id=str(uuid.uuid4()))
    assert err.value.code == "invalid_requirement"
    req = node(world, "1.1.1").requirements[0].id
    created = upload(
        database,
        world,
        s.png(),
        "a.png",
        requirement_id=str(req),
        evidence_date="2025-02-01",
        description_ar="نص مرافق يدخله الرافع",
    )
    got = run(
        database, world["svc"].get, person(world["org"], Role.REVIEWER), uuid.UUID(created["id"])
    )
    assert got["evidence"]["requirement_id"] == str(req)
    assert got["evidence"]["description_ar"] == "نص مرافق يدخله الرافع"
    for bad in ({"title_ar": ""}, {"evidence_date": "2025-13-01"}, {"unit_id": str(uuid.uuid4())}):
        with pytest.raises(EvidenceInvalid):
            upload(database, world, s.png(), "a.png", **bad)


def test_department_scope_follows_the_unit_of_the_evidence(database, world, tmp_path):
    org = world["org"]
    org_service = OrgService(files(tmp_path), OrgSettings.from_defaults())
    run(database, org_service.import_file, org.admin(), org_xlsx(org_rows(1, 2, 1)), "u.xlsx")
    with database.app_scope(org.id) as conn:
        units = dict(conn.execute("SELECT code, id FROM organization.units").fetchall())
    dept = person(org, Role.EVIDENCE_CONTRIBUTOR, f"unit:{units['S1.D1']}")
    created = upload(database, world, s.png(), "a.png", who=dept, unit_id=str(units["S1.D1"]))
    with pytest.raises(PermissionDenied):
        upload(database, world, s.png(), "a.png", who=dept, unit_id=str(units["S1.D2"]))
    with pytest.raises(PermissionDenied):
        upload(database, world, s.png(), "a.png", who=dept)
    sector = person(org, Role.REVIEWER, f"unit:{units['S1']}")
    assert run(database, world["svc"].list_items, sector, {})["total"] == 1
    assert run(database, world["svc"].get, dept, uuid.UUID(created["id"]))["evidence"][
        "unit_id"
    ] == str(units["S1.D1"])


def test_a_department_reads_readiness_of_its_own_evidence(database, world, tmp_path):
    """T-117 (Q-318): بنود الإطار ليختار منها، والأعداد من وحداته وحدها؛ وما عداها لا يظهر."""
    svc, org, fid = world["svc"], world["org"], world["framework_id"]
    org_service = OrgService(files(tmp_path), OrgSettings.from_defaults())
    run(database, org_service.import_file, org.admin(), org_xlsx(org_rows(1, 2, 1)), "u.xlsx")
    with database.app_scope(org.id) as conn:
        units = dict(conn.execute("SELECT code, id::text FROM organization.units").fetchall())
    req = str(node(world, "1.1.1").requirements[0].id)
    for unit in ("S1.D1", "S1.D2"):
        upload(database, world, s.png(), "a.png", requirement_id=req, unit_id=units[unit])
    upload(database, world, s.png(), "a.png", requirement_id=req)  # بلا وحدة

    def seen(who):
        out = run(database, svc.readiness, who, fid)
        first = next(n for n in out["nodes"] if n["code"] == "1.1.1")
        return first["scope"], first["requirements"][0]["pending"], out["total"]

    everything = seen(person(org, Role.CRITERION_OWNER))
    assert everything[:2] == ("criterion", 3)
    for role in (Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER, Role.CRITERION_OWNER):
        assert seen(person(org, role, f"unit:{units['S1.D1']}")) == ("units", 1, everything[2])
        assert seen(person(org, role, f"unit:{units['S1']}")) == ("units", 2, everything[2])
    outsider = person(org, Role.EVIDENCE_CONTRIBUTOR, f"unit:{uuid.uuid4()}")
    admin = person(org, Role.SYSTEM_ADMIN, f"unit:{units['S1']}")
    for who in (outsider, admin, person(world["other"], Role.EVIDENCE_CONTRIBUTOR)):
        with pytest.raises((PermissionDenied, EvidenceNotFound)):
            run(database, svc.readiness, who, fid)
    both = Subject(uuid.uuid4(), org.id, frozenset({
        Grant(Role.EVIDENCE_CONTRIBUTOR, Scope(ScopeKind.CRITERION, KEY)),
        Grant(Role.EVIDENCE_CONTRIBUTOR, Scope(ScopeKind.DEPARTMENT, units["S1.D1"])),
    }), LicenseState.ACTIVE)  # fmt: skip
    assert seen(both) == ("criterion", 3, everything[2])
    scopes = {n["criterion_key"]: n["scope"]
              for n in run(database, svc.readiness, both, fid)["nodes"]}  # fmt: skip
    assert scopes.pop(KEY) == "criterion" and set(scopes.values()) == {"units"}


def test_unit_reads_cost_one_decision_per_grant(database, world, tmp_path, monkeypatch):
    """T-117: عدد القرارات لا يتبع عدد الوحدات التي لها أدلة، والمقروء هو نفسه؛ والأحدث أولاً."""
    svc, org, fid = world["svc"], world["org"], world["framework_id"]
    org_service = OrgService(files(tmp_path), OrgSettings.from_defaults())
    run(database, org_service.import_file, org.admin(), org_xlsx(org_rows(1, 3, 2)), "u.xlsx")
    with database.app_scope(org.id) as conn:
        units = dict(conn.execute("SELECT code, id::text FROM organization.units").fetchall())
    ids = {}
    for day, (code, unit) in enumerate(sorted(units.items())):
        monkeypatch.setattr(svc, "_clock", lambda day=day: T0 + timedelta(days=day))
        ids[code] = upload(database, world, s.png(), "a.png", unit_id=unit)["id"]
    dept = person(org, Role.REVIEWER, f"unit:{units['S1.D2']}")
    asked = []
    for module in ("app.evidence.reads", "app.organization.reach"):
        monkeypatch.setattr(f"{module}.authorize", lambda *a: asked.append(a) or authorize(*a))
    page = run(database, svc.list_items, dept, {})
    seen = [e["evidence"]["id"] for e in page["items"]]
    assert seen == [ids[c] for c in sorted(units, reverse=True) if c.startswith("S1.D2")]
    listed, asked[:] = len(asked), []
    run(database, svc.readiness, dept, fid)
    keys = {n.criterion_key for n in world["nodes"].values()}
    assert listed == 4 and len(asked) == len(keys) + 1  # معيار ووحدة، قراءةً وكشفاً


# --- القفل والبديل (X-11) ---


def test_lock_and_replace_need_their_audit_actions_in_the_contract(database, world):
    """فشل مغلق: لو غاب الحدثان عن العقد (audit-event 1.19.0 يضمهما) لا قفل ولا استبدال."""
    enum = load_schema("audit-event")["properties"]["action"]["enum"]
    removed = [a for a in ("evidence.locked", "evidence.replaced") if a in enum]
    for action in removed:
        enum.remove(action)
    try:
        body = {"framework_id": str(world["framework_id"]), "criterion": "1.1", "period": "2025"}
        owner = person(world["org"], Role.CRITERION_OWNER, KEY)
        with pytest.raises(EvidenceConflict) as err:
            run(database, world["svc"].lock, owner, body)
        assert err.value.code == "lock_unaudited"
        item = approved(database, world)
        with pytest.raises(EvidenceConflict) as err:
            run(database, world["svc"].replace, owner, item, s.jpeg(), "b.jpg",
                {"title_ar": "بديل"})  # fmt: skip
        assert err.value.code == "replacement_unaudited"
    finally:
        enum.extend(removed)


def test_locked_period_is_replaced_only_through_an_audited_event(
    database, world, proposed_evidence_audit
):
    svc, org = world["svc"], world["org"]
    old = approved(
        database,
        world,
        s.eml([("r.png", s.png(), "image/png")]),
        "m.eml",
        evidence_date="2025-05-01",
    )
    children = run(database, svc.get, person(org, Role.REVIEWER), old)["sub_evidence"]
    child = uuid.UUID(children[0]["evidence"]["id"])
    run(database, svc.submit, person(org, Role.EVIDENCE_CONTRIBUTOR), child)
    pending = uuid.UUID(upload(database, world, s.png(), "p.png", evidence_date="2025-06-01")["id"])
    run(database, svc.submit, person(org, Role.EVIDENCE_CONTRIBUTOR), pending)
    owner = person(org, Role.CRITERION_OWNER, KEY)
    body = {"framework_id": str(world["framework_id"]), "criterion": "1.1", "period": "2025"}
    assert run(database, svc.lock, owner, body)["created"] is True
    assert run(database, svc.lock, owner, body)["created"] is False
    with pytest.raises(PermissionDenied):
        run(database, svc.lock, person(org, Role.CRITERION_OWNER, OTHER_KEY), body)
    with pytest.raises(EvidenceConflict) as err:
        upload(database, world, s.png(), "n.png", evidence_date="2025-07-01")
    assert err.value.code == "period_locked"
    upload(database, world, s.png(), "n.png", evidence_date="2024-07-01")  # خارج الفترة
    with pytest.raises(EvidenceConflict):
        run(database, svc.approve, person(org, Role.REVIEWER), pending)
    with pytest.raises(EvidenceConflict):  # المرفق المعلّق في الفترة المقفلة لا يُعتمد أيضاً
        run(database, svc.approve, person(org, Role.REVIEWER), child)
    with database.app_scope(org.id) as conn:  # القاعدة ترفض ولو تجاوزها الكود
        with pytest.raises(psycopg.errors.RestrictViolation):
            conn.execute(
                "UPDATE evidence.items SET status = 'approved', decided_by = %s,"
                " decided_at = now() WHERE id = %s",
                (uuid.uuid4(), pending),
            )
    new = run(database, svc.replace, owner, old, s.jpeg(), "b.jpg", {"title_ar": "نسخة موقعة"})
    assert new["replaces_id"] == str(old)
    new_id = uuid.UUID(new["id"])
    run(database, svc.submit, owner, new_id)
    with pytest.raises(PermissionDenied):  # من رفع البديل لا يعتمده
        run(database, svc.approve, person(org, Role.REVIEWER, user=owner.user_id), new_id)
    done = run(database, svc.approve, person(org, Role.REVIEWER), new_id)
    assert set(done["superseded"]) == {str(old)}
    got = run(database, svc.get, person(org, Role.REVIEWER), old)
    assert (
        got["evidence"]["superseded_by"] == str(new_id)
        and got["counted"] is False
        and got["locked"]
    )
    details = audits(database, org, "evidence.replaced")[0][1]
    assert details["replaces"] == str(old) and details["criterion_key"] == KEY
    assert audits(database, org, "evidence.locked")[0][1] == {
        "criterion_key": KEY,
        "period": "2025",
    }
    with pytest.raises(EvidenceConflict) as err:
        run(database, svc.replace, owner, old, s.png(), "c.png", {"title_ar": "ثالث"})
    assert err.value.code == "not_replaceable"


# --- المؤشرات ---


def test_kpi_series_values_need_approved_sources_in_the_same_tenant(database, world, tmp_path):
    svc, org = world["svc"], world["org"]
    source = approved(database, world, code="3.1")
    contributor = person(org, Role.EVIDENCE_CONTRIBUTOR, f"{world['nodes']['3.1'].criterion_key}")
    body = {
        "subcriterion_id": str(node(world, "3.1").id),
        "name_ar": "رضا المتعاملين",
        "unit": "percent",
        "direction": "higher_is_better",
        "target": "90",
        "baseline": {"period": "2023", "value": "71.50", "source_evidence_item_id": str(source)},
        "requirement_id": str(node(world, "3.1").requirements[0].id),
    }
    series = run(database, svc.create_series, contributor, body)
    sid = uuid.UUID(series["id"])
    draft = uuid.UUID(upload(database, world, s.png(), "d.png", code="3.1")["id"])
    for bad in (draft, uuid.uuid4()):
        with pytest.raises(EvidenceInvalid):
            run(
                database,
                svc.add_values,
                contributor,
                sid,
                {
                    "values": [
                        {"period": "2024", "value": "80", "source_evidence_item_id": str(bad)}
                    ]
                },
            )
    foreign = approved(database, {**world, "svc": svc}, code="1.2.1")
    with pytest.raises(PermissionDenied):  # مصدر خارج نطاق قراءة الفاعل
        run(
            database,
            svc.add_values,
            contributor,
            sid,
            {"values": [{"period": "2024", "value": "8", "source_evidence_item_id": str(foreign)}]},
        )
    run(
        database,
        svc.add_values,
        contributor,
        sid,
        {"values": [{"period": "2024", "value": "80.0", "source_evidence_item_id": str(source)}]},
    )
    csv = s.csv_file([["الفترة", "القيمة", "الدليل"], ["2025-Q1", "82", str(source)]])
    assert run(database, svc.import_values, contributor, sid, csv, "v.csv")["added"] == 1
    bad_csv = s.csv_file([["period", "value", "source_evidence_item_id"], ["2025-Q5", "x", "y"]])
    with pytest.raises(EvidenceInvalid) as err:
        run(database, svc.import_values, contributor, sid, bad_csv, "v.csv")
    assert err.value.code == "invalid_rows" and err.value.errors[0]["line"] == 2
    with pytest.raises(EvidenceConflict):
        run(
            database,
            svc.add_values,
            contributor,
            sid,
            {"values": [{"period": "2024", "value": "1", "source_evidence_item_id": str(source)}]},
        )
    got = run(database, svc.series, contributor, sid)
    validate("kpi-series", got["series"])
    assert [v["period"] for v in got["series"]["values"]] == ["2024", "2025-Q1"]
    assert got["counted"] is False
    evidence = uuid.UUID(series["evidence_id"])
    run(database, svc.submit, contributor, evidence)
    with pytest.raises(EvidenceConflict) as err:
        run(
            database,
            svc.add_values,
            contributor,
            sid,
            {"values": [{"period": "2026", "value": "1", "source_evidence_item_id": str(source)}]},
        )
    assert err.value.code == "series_fixed"
    with database.app_scope(org.id) as conn, pytest.raises(psycopg.errors.RestrictViolation):
        conn.execute(
            "INSERT INTO evidence.kpi_values VALUES (%s, %s, '2027', '1', %s, %s, now())",
            (org.id, sid, source, uuid.uuid4()),
        )
    assert [r[1]["op"] for r in audits(database, org, "kpi.updated")] == [
        "created",
        "values_added",
        "imported",
    ]


def test_tenants_never_see_each_other(database, world):
    item = approved(database, world)
    stranger = person(world["other"], Role.REVIEWER)
    with pytest.raises(EvidenceNotFound):
        run(database, world["svc"].get, stranger, item)
    assert run(database, world["svc"].list_items, stranger, {})["total"] == 0
    with database.app_scope(world["other"].id) as conn:
        assert conn.execute("SELECT count(*) FROM evidence.items").fetchone()[0] == 0


# --- جاهزية اليوم الأول (X-11) والفهرس ---


def test_readiness_checklist_counts_only_current_approved_evidence(database, world):
    svc, org = world["svc"], world["org"]
    req = str(node(world, "1.1.1").requirements[0].id)
    owner = person(org, Role.CRITERION_OWNER, KEY)
    before = run(database, svc.readiness, owner, world["framework_id"])
    assert {n["criterion_key"] for n in before["nodes"]} == {KEY}
    assert before["ready"] == 0
    upload(database, world, s.png(), "d.png", requirement_id=req)
    approved(database, world, requirement_id=req)
    approved(database, world, code="1.1.2", evidence_date="2024-04-01")
    after = run(database, svc.readiness, owner, world["framework_id"])
    by_code = {n["code"]: n for n in after["nodes"]}
    first = by_code["1.1.1"]["requirements"][0]
    assert (first["approved"], first["pending"], first["ready"]) == (1, 1, True)
    periods = by_code["1.1.2"]["results_periods"]
    assert periods == [{"period": "2024", "covered": True}, {"period": "2025", "covered": False}]
    assert after["ready"] == 1
    with pytest.raises(PermissionDenied):
        run(database, svc.readiness, person(org, Role.SYSTEM_ADMIN), world["framework_id"])
    with pytest.raises(EvidenceNotFound):
        run(database, svc.readiness, owner, uuid.uuid4())
    summary = run(database, svc.summary, owner, KEY)
    assert summary["counted"] == 2 and summary["by_status"] == {"approved": 2, "draft": 1}

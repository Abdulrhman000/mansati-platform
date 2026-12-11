"""T-102d على PostgreSQL حقيقي: استيراد الاختصاصات و SOP و RACI كله أو لا شيء، و"رفض RACI ناقص"،
واستبدال مصفوفة الخطوة، وحدث ``org.graph_changed`` وعلامات المراجعة، والعزل بين المستأجرين
(C2؛ DS-02.R001 البنود 2 إلى 4، Q-240)."""

from __future__ import annotations

import pytest

from app.audit.events import EVENT_PAYLOAD_COLUMN
from app.organization.graph import ENTITY_AR
from app.organization.service import IMPORTED_ACTION, OrgImportInvalid
from app.shared.keyring import decrypt_json
from tests import org_samples as o
from tests.integration.test_organization_pg import audits, do_import, orgs, svc  # noqa: F401

TABLES = ("mandates", "sops", "sop_steps", "raci_assignments")


def counts(database, org):
    with database.app_scope(org.id) as conn:
        return tuple(conn.execute(f"SELECT count(*) FROM organization.{t}").fetchone()[0]  # noqa: S608
                     for t in TABLES)  # fmt: skip


def events(database, org):
    with database.app_scope(org.id) as conn:
        rows = conn.execute(
            "SELECT id, event_type, aggregate_type, actor_type, actor_id, payload_enc"
            " FROM audit.domain_events WHERE event_type = 'org.graph_changed' ORDER BY seq"
        ).fetchall()
        return [(r[1:5], decrypt_json(conn, org.id, EVENT_PAYLOAD_COLUMN, r[0], r[5]))
                for r in rows]  # fmt: skip


def reviews(database, org):
    with database.app_scope(org.id) as conn:
        return conn.execute(
            "SELECT st.step_no, r.role, p.code, r.needs_review, r.review_reason"
            " FROM organization.raci_assignments r"
            " JOIN organization.sop_steps st ON st.id = r.step_id"
            " JOIN organization.positions p ON p.id = r.position_id"
            " ORDER BY st.step_no, r.role, p.code"
        ).fetchall()


def xlsx(sheets):
    return o.org_xlsx(sheets)


def test_full_import_writes_the_matrix_audits_and_publishes(database, svc, orgs):  # noqa: F811
    a, _ = orgs
    result = do_import(database, svc, a.admin(), xlsx(o.full_rows()))
    assert result["mandates"] == {"created": 2, "updated": 0}
    assert result["steps"] == {"created": 2, "updated": 0}
    assert result["raci"] == {"created": 6, "updated": 0}
    assert counts(database, a) == (2, 1, 2, 6)
    [(_, _, _, details)] = audits(database, a, IMPORTED_ACTION)
    assert details["raci"] == {"created": 6, "updated": 0}
    [(envelope, payload)] = events(database, a)
    assert envelope == ("org.graph_changed", "org_graph", "user", str(a.admin_id))
    assert payload["counts"]["units"] == {"created": 5, "updated": 0}
    assert len(payload["units"]) == 5 and len(payload["positions"]) == 5
    assert payload["raci_marked"] == 0 and payload["file_id"] == result["file_id"]
    do_import(database, svc, a.admin(), xlsx(o.full_rows()))  # الملف نفسه: لا تغيّر
    assert len(events(database, a)) == 1


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda r: [x for x in r if x[2] != "R" or x[1] != "1"], "raci_no_r"),
        (lambda r: [*r, ["SOP-1", "1", "R", "P-S1"]], "raci_many_r"),
        (lambda r: [x for x in r if x[2] not in ("A", "معتمد")], "raci_no_a"),
        (lambda r: [*r, ["SOP-1", "2", "A", "P-S1.D1.C1"]], "raci_r_is_a"),
    ],
)
def test_incomplete_raci_rejects_the_whole_file(database, svc, orgs, change, code):  # noqa: F811
    a, _ = orgs
    sheets = o.full_rows()
    header, *rows = sheets["مصفوفة RACI"]
    sheets["مصفوفة RACI"] = [header, *change(rows)]
    with pytest.raises(OrgImportInvalid) as caught:
        do_import(database, svc, a.admin(), xlsx(sheets))
    assert code in {e["code"] for e in caught.value.errors}
    assert all(e["sheet"] == ENTITY_AR["raci"] for e in caught.value.errors)
    assert counts(database, a) == (0, 0, 0, 0)
    with database.app_scope(a.id) as conn:  # ولا وحدة: الملف كله أو لا شيء
        assert conn.execute("SELECT count(*) FROM organization.units").fetchone()[0] == 0
    assert events(database, a) == []


def test_reference_errors_name_sheet_and_line(database, svc, orgs):  # noqa: F811
    a, _ = orgs
    do_import(database, svc, a.admin(), xlsx(o.full_rows()))
    sheets = {"خطوات الإجراءات": [o.STEPS_HEADER, ["SOP-1", "3", "أرشفة", "M9", "مجدولة"]],
              "مصفوفة RACI": [o.RACI_HEADER, ["SOP-1", "3", "R", "P-X"]]}  # fmt: skip
    with pytest.raises(OrgImportInvalid) as caught:
        do_import(database, svc, a.admin(), xlsx(sheets))
    messages = [e["message"] for e in caught.value.errors]
    assert messages == ["خطوات الإجراءات، السطر 2: الاختصاص «M9» غير موجود",
                        "مصفوفة RACI، السطر 2: الوظيفة «P-X» غير موجودة"]  # fmt: skip


def test_structure_change_marks_raci_for_review_and_reimport_clears(database, svc, orgs):  # noqa: F811
    a, _ = orgs
    do_import(database, svc, a.admin(), xlsx(o.full_rows()))
    positions = [list(r) for r in o.org_rows(1, 2, 1)["الوظائف"]]
    positions[3][3] = "P-S1.D2"  # P-S1.D1.C1 يرفع إلى غير مديره
    result = do_import(database, svc, a.admin(), xlsx({"الوظائف": positions}))
    assert result["positions"] == {"created": 0, "updated": 1}
    assert result["raci"] == {"created": 0, "updated": 0} and result["raci_marked"] == 2
    marked = [(n, role, code, why) for n, role, code, flag, why in reviews(database, a) if flag]
    assert marked == [(1, "R", "P-S1.D1.C1", "position_changed"),
                      (2, "R", "P-S1.D1.C1", "position_changed")]  # fmt: skip
    _, payload = events(database, a)[-1]
    assert payload["raci_marked"] == 2 and len(payload["positions"]) == 1
    assert payload["counts"]["positions"] == {"created": 0, "updated": 1}
    raci = o.duty_rows()["مصفوفة RACI"]
    result = do_import(database, svc, a.admin(), xlsx({"مصفوفة RACI": [raci[0], *raci[1:4]]}))
    assert result["raci"] == {"created": 0, "updated": 1}  # علامة الخطوة 1 مُسحت
    still = [(n, role) for n, role, _, flag, _ in reviews(database, a) if flag]
    assert still == [(2, "R")]  # الخطوة 1 أعيدت مصفوفتها فمُسحت علامتها، والخطوة 2 باقية


def test_other_tenant_cannot_reference_or_see_duties(database, svc, orgs):  # noqa: F811
    a, b = orgs
    do_import(database, svc, a.admin(), xlsx(o.full_rows()))
    duties = o.duty_rows()
    with pytest.raises(OrgImportInvalid) as caught:  # رموز المستأجر a غير موجودة عند b
        do_import(database, svc, b.admin(), xlsx(duties))
    assert {e["code"] for e in caught.value.errors} == {"unknown_unit", "unknown_position"}
    assert counts(database, b) == (0, 0, 0, 0)
    assert events(database, b) == []
    with database.app_scope(b.id) as conn:
        for table in TABLES:
            assert conn.execute(f"SELECT count(*) FROM organization.{table}").fetchone()[0] == 0  # noqa: S608

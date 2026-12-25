# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-214: سيناريو القبول الشامل على عمليتي ``api`` و ``worker`` الحقيقيتين (A7، A8؛ ADR-002).

**يثبت:** الخطوات الثماني تنجح وكل اتصال من Python خارج القاعدة و OPA والنموذج المحلي ممنوع، وأي
محاولة تُسقط الاختبار باسم وجهتها؛ وتوقف النموذج في منتصفها يعلق الصياغة وحدها ثم تستأنف.

**لا يثبت:** جودة العربية (النموذج وهمي بقاعدة ثابتة)، ولا شبكة ``backend`` نفسها ولا الصور
(العمليتان على الجهاز لا في Compose)، ولا الواجهة، ولا PDF (غير مبني بعد)."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime

import pytest

from app.audit.export import verify_export
from app.policy.api import Role
from tests import file_samples as s
from tests import framework_samples as f
from tests import hostile_requests as h
from tests import org_samples as o
from tests.evidence_helpers import FW
from tests.model_stub import ModelStub
from tests.site_helpers import EXPORT_KEY, Site, build, wait_for

CRITERIA = ("1.1", "1.2", "1.3")
PAUSED = "معلقة"


@pytest.fixture(scope="module")
def site(database, tmp_path_factory):
    folder = tmp_path_factory.mktemp("site")
    with database.owner_conn() as conn:  # القاعدة مشتركة: مهام الملفات السابقة تسبق مهام السيناريو
        conn.execute("DELETE FROM audit.event_inbox; DELETE FROM audit.event_cursors;"
                     "DELETE FROM audit.domain_events; DELETE FROM audit.jobs")  # fmt: skip
    with ModelStub() as model:
        built = build(database, folder, model)
        try:
            yield built
        finally:
            built.close()
            with database.owner_conn() as conn:  # تثبيت هذا الملف لا يبقى لغيره
                conn.execute("DELETE FROM commercial.licenses")


@pytest.fixture(scope="module")
def entity(site: Site):
    """الخطوات 1 إلى 4 عبر HTTP: الهيكل والملاك، والإطار، والأدلة والمؤشرات، والفجوات."""
    admin = site.boot()
    people = {"admin": admin, "publisher": site.invite(admin, Role.SYSTEM_ADMIN),
              "contributor": site.invite(admin, Role.EVIDENCE_CONTRIBUTOR),
              "reviewer": site.invite(admin, Role.REVIEWER),
              "lead": site.invite(admin, Role.CRITERION_OWNER)}  # fmt: skip
    for code in CRITERIA:
        people[code] = site.invite(admin, Role.CRITERION_OWNER, f"{FW}:{code}")
    admin.upload("/org/import", o.units_csv([["S1", "القطاع 1", "", "قطاع", ""],
                                             ["S1.D1", "الإدارة 1", "", "إدارة", "S1"]]),
                 "units.csv")  # fmt: skip
    assert len(admin.ok("GET", "/org/units")["units"]) == 2
    fid = admin.upload("/frameworks/import", f.xlsx(), "fw.xlsx")["framework_id"]
    people["publisher"].ok("POST", f"/frameworks/{fid}/publish", {"version_no": 1})
    shown = admin.ok("GET", f"/frameworks/{fid}/versions/1")
    nodes = {n["code"]: n["id"] for n in shown["nodes"]}
    contributor, reviewer = people["contributor"], people["reviewer"]

    def approve(item):
        contributor.ok("POST", f"/evidence/{item}/submit")
        reviewer.ok("POST", f"/evidence/{item}/approve")

    for n, code in enumerate(CRITERIA):
        node = nodes[f"{code}.1"]
        file = contributor.evidence(s.png(3 + n), f"{n}.png", subcriterion_id=node,
                                    title_ar="وثيقة")  # fmt: skip
        approve(file["id"])
        series = contributor.ok("POST", "/kpi-series", {
            "subcriterion_id": node, "name_ar": "رضا المتعاملين", "unit": "percent",
            "direction": "higher_is_better"}, 201)  # fmt: skip
        contributor.ok("POST", f"/kpi-series/{series['id']}/values", {"values": [
            {"period": "2024", "value": "82", "source_evidence_item_id": file["id"]},
            {"period": "2025", "value": "85", "source_evidence_item_id": file["id"]}]})  # fmt: skip
        approve(series["evidence_id"])
    gaps = people["lead"].ok("POST", f"/frameworks/{fid}/gaps", status=201)
    assert gaps["coverage"]["criteria"]
    return {"framework": fid, "nodes": nodes, **people}


def ask(entity, code):
    body = {"subcriterion_id": entity["nodes"][f"{code}.1"], "document_type": "award_submission"}
    return entity[code].ok("POST", "/drafts", body, 202)["draft"]["id"]


def finished(site, entity, code, draft, status="awaiting_review"):
    def ready():
        site.alive()
        view = entity[code].ok("GET", f"/drafts/{draft}")
        found = view["draft"]
        assert found["status"] in ("requested", "generating", status), found["gate_findings"]
        return view if found["status"] == status else None

    return wait_for(f"المسودة {code} إلى {status}", ready)


def decide(entity, view):
    draft = view["draft"]

    def attempt():
        body = {"decision": "approve", "revision": draft["revision"]}
        got, _, content = entity["reviewer"].send("POST", f"/drafts/{draft['id']}/review", body)
        assert got in (200, 409), content
        return got == 200  # 409 حتى ينتهي الناقد التحريري من النسخة

    wait_for("اعتماد المسودة", attempt)


def export(entity):
    path = f"/frameworks/{entity['framework']}/exports/drafts"
    got, headers, data = entity["lead"].send("POST", path, {"format": "docx"})
    assert got == 200, data
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return headers, archive.read("word/document.xml").decode()


def chain_is_intact(entity):
    found = entity["admin"].ok("POST", "/audit/verify", {})
    assert found["status"] == "done" and found["intact"], found
    got, _, data = entity["admin"].send("GET", "/audit/export")
    assert got == 200
    assert verify_export(data, [EXPORT_KEY.public_key()])


def rows(site, query, *args):
    with site.database.app_scope(site.tenant_id) as conn:
        return conn.execute(query, args).fetchall()


def test_the_guard_works_inside_a_separate_process(site, tmp_path):
    """ضابط سلبي: محاولة ابتلعها الكود تبقى في سجل العملية باسم وجهتها."""
    env, log = site.env, tmp_path / "probe.log"
    site.env = {**env, "MANSATI_TEST_EGRESS_LOG": str(log)}
    try:
        assert site.start("probe").wait(60) == 0
    finally:
        site.env = env
        del site.processes["probe"]
    assert "192.0.2.1" in log.read_text("utf-8")


def test_the_acceptance_scenario_runs_with_no_outside_connection(site, entity):
    """A7: الخطوات 5 إلى 8 بعد الأربع الأولى، بنموذج محلي وهمي."""
    view = finished(site, entity, "1.1", ask(entity, "1.1"))
    assert "85" in view["draft"]["text_ar"] and view["draft"]["citations"]
    decide(entity, view)
    headers, text = export(entity)
    assert headers["x-content-sha256"] and "EV-" in text
    chain_is_intact(entity)
    calls = rows(site, "SELECT DISTINCT adapter_class, status FROM model_gateway.invocations")
    assert calls == [("local", "success")]
    site.alive()
    assert site.attempts() == ""


def test_a_model_outage_suspends_drafting_alone_then_work_resumes(site, entity):
    """A8: الخدمة تقف في منتصف العمل، ثم تعود معطوبة، ثم سليمة."""
    before = len(site.model.requests)
    site.model.stop()
    draft = ask(entity, "1.2")

    def paused():
        view = entity["1.2"].ok("GET", f"/drafts/{draft}")
        return view if view["pending"] else None

    assert PAUSED in wait_for("تعليق الصياغة", paused)["pending"]["message"]
    # الحساب والتصدير والتدقيق والأدلة تعمل والنموذج متوقف
    lead, contributor = entity["lead"], entity["contributor"]
    assert lead.ok("POST", f"/frameworks/{entity['framework']}/gaps", status=201)["coverage"]
    exported = lead.send("POST", f"/frameworks/{entity['framework']}/exports/gaps",
                         {"format": "xlsx"})  # fmt: skip
    assert exported[0] == 200, exported[2]
    contributor.evidence(s.jpeg(9, 9), "during.jpg", title_ar="أثناء التوقف",
                         subcriterion_id=entity["nodes"]["1.3.1"])  # fmt: skip
    chain_is_intact(entity)

    site.model.mode = "cut_chunk"
    site.model.start()
    wait_for("محاولة على خدمة معطوبة", lambda: len(site.model.requests) > before)
    assert entity["1.2"].ok("GET", f"/drafts/{draft}")["draft"]["status"] != "gate_failed"
    site.model.mode = "ok"
    view = finished(site, entity, "1.2", draft)
    decide(entity, view)
    chain_is_intact(entity)

    # لا ضياع ولا تكرار: مسودة واحدة، ونتيجة واحدة، ونجاح واحد في سجل الاستدعاءات
    assert rows(site, "SELECT count(*) FROM audit.events WHERE action = 'draft.generated'"
                " AND resource->>'id' = %s", draft) == [(1,)]  # fmt: skip
    assert rows(site, "SELECT count(*) FROM drafting.claims WHERE draft_id = %s",
                draft) == [(len(view["claims"]),)]  # fmt: skip
    invocation = view["draft"]["model_invocation_id"]
    assert rows(site, "SELECT status FROM model_gateway.invocations WHERE id = %s",
                invocation) == [("success",)]  # fmt: skip
    codes = {c for (c,) in rows(site, "SELECT error_code FROM model_gateway.invocations"
                                " WHERE status <> 'success'")}  # fmt: skip
    assert "unavailable" in codes
    assert rows(site, "SELECT count(*) FROM audit.jobs WHERE status = 'dead'") == [(0,)]
    assert site.attempts() == ""


@pytest.mark.parametrize(
    ("text", "who"), [(h.NUL, "admin"), (h.SQL, "lead"), (h.SURROGATE, "reviewer")]
)
def test_hostile_text_on_every_route_is_refused_and_never_breaks_the_api(site, entity, text, who):
    """DS-11.R002: لا خطأ داخلي، ولا أمر SQL ينفذ، ولا سطر سجل مزوّر، ولا صف قرار يحبس ما بعده."""
    broken, sent = [], 0
    for method, path, body in h.requests(text):
        headers = {"Content-Type": "application/json"} if body else {}
        status = entity[who].raw(method, path, body, headers)[0]
        sent += 1
        if status >= 500 and status != 503:  # 503 خدمة غير مضبوطة، برسالتها
            broken.append((method, path, status))
    assert sent > 100 and broken == []
    site.alive()
    chain_is_intact(entity)  # الجدول باقٍ وسلسلته سليمة
    output = site.output()
    assert "\nCRITICAL forged" not in output and "Traceback" not in output
    assert "decision_log" not in output

    def flushed():
        """قرار جديد يصل القاعدة: لا صف قبله حبسه في المخزن."""
        with site.database.owner_conn() as conn:
            return conn.execute(
                "SELECT count(*) FROM policy.decision_log WHERE tenant_id = %s AND decided_at > %s",
                (site.tenant_id, last),
            ).fetchone()[0]

    last = datetime.now(UTC)
    entity["admin"].ok("GET", "/org/units")
    wait_for("كتابة سجل القرارات", flushed, 15)

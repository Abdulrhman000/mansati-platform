"""T-205 على PostgreSQL حقيقي: دفتر القياس والعائد من خط الأساس المجمّد وسلاسل المؤشرات إلى المجموع
المعتمد. لا رقم قبل تكلفة ساعة معتمدة، ولا احتساب قبل اعتماد إنسان آخر، ولا على خط أساس أقدم، ولا
مرتين، وإعادة الحساب بالبصمة نفسها (C31؛ DS-07.R003، DS-07.R006 إلى DS-07.R008، Q-328، Q-330)."""

from __future__ import annotations

import itertools
import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.engines.api import v1_hub
from app.measurement import service
from app.measurement.api import LedgerService, RoiSettings
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.zero_bureaucracy.api import BaselineService, TriageService, ZbSettings
from tests import zb_samples as z
from tests import zb_triage_samples as t
from tests.evidence_helpers import ledger, publish_framework
from tests.evidence_helpers import person as licensed
from tests.integration.test_evidence_pg import run, upload
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_organization_pg import service as org_service
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    audits,
    frozen,
    orgs,
    person,
    seeded,
)
from tests.integration.test_zb_baseline_pg import http as zb_http  # noqa: F401
from tests.integration.test_zb_triage_pg import decide, ok, refused, rules
from tests.proposed_contracts import (  # noqa: F401
    roi_contracts,
    without_roi_contracts,
    without_series_contracts,
    zb_contracts,
)

EARLY = datetime(2026, 1, 10, 9, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
FEB, MAR = "2026-02", "2026-03"
OWNER, CONTRIBUTOR, REVIEWER = Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER
FIGURES = ("processing_minutes", "repetitions")
YEAR = {"from": "2026-01-01", "to": "2026-12-31"}


def two_roles(org):
    """من يسجل ويعتمد معاً: فصل المهام وحده يمنعه."""
    grants = (Grant(r, Scope(ScopeKind.TENANT)) for r in (OWNER, REVIEWER))
    return Subject(uuid.uuid4(), org.id, frozenset(grants))


class World:
    """جهة بهيكلها وإجراء مجمّد بخطوة موظف (90 دقيقة × 2) وخطوة متعامل، ومسار معتمد في يناير."""

    def __init__(self, database, http, org, tmp_path):
        self.db, self.http, self.org = database, http, org
        self.svc = ledger(tmp_path)
        self.nodes = publish_framework(database, org, tmp_path)["nodes"]
        self.units = seeded(http, org)
        self.serial = itertools.count(1)
        rules(http, org)
        self.doc = self.approved_output()

    def procedure(self, code, **first):
        steps = [t.counted(1, processing_minutes=z.measured(90), repetitions=z.measured(2),
                           **first), t.counted(2, performer="customer")]  # fmt: skip
        return frozen(self.http, self.org, z.form(code, steps=steps))

    def approved_output(self, code="PR-9", **first):
        doc = self.procedure(code, **first)
        self.triage(doc)
        return doc

    def triage(self, doc):
        _as(self.http, person(self.org, CONTRIBUTOR))
        body = {"version": doc["version"], "steps": [
            {"step_no": 1, **t.BY_PATH["simplify"]}, {"step_no": 2, **t.facts()}]}  # fmt: skip
        made = ok(self.http.post(f"/zb/procedures/{doc['id']}/triage", json=body))
        _as(self.http, person(self.org, REVIEWER))
        ok(decide(self.http, made, 1))

    def evidence(self, approve=True, **fields):
        n = next(self.serial)
        world = {"org": self.org, "nodes": self.nodes, "svc": self.svc}
        data = f"البند,القيمة\nسجل {n},{n}\n".encode()
        item = uuid.UUID(upload(self.db, world, data, f"{n}.csv", **fields)["id"])
        run(self.db, self.svc.submit, licensed(self.org, CONTRIBUTOR), item)
        if approve:
            run(self.db, self.svc.approve, licensed(self.org, REVIEWER), item)
        return str(item)

    def series(self, unit, direction, values):
        source, who = self.evidence(), licensed(self.org, CONTRIBUTOR)
        body = {"subcriterion_id": str(self.nodes["1.1.1"].id), "unit": unit,
                "name_ar": f"مؤشر {next(self.serial)}", "direction": direction}  # fmt: skip
        made = run(self.db, self.svc.create_series, who, body)
        run(self.db, self.svc.add_values, who, uuid.UUID(made["id"]),
            {"values": [{"period": p, "value": v, "source_evidence_item_id": source}
                        for p, v in values.items()]})  # fmt: skip
        item = uuid.UUID(made["evidence_id"])
        run(self.db, self.svc.submit, who, item)
        run(self.db, self.svc.approve, licensed(self.org, REVIEWER), item)
        return made["id"]

    def measured_period(self, hours="2.5", volume="10", doc=None):
        """سلسلتا الزمن والعدد، مربوطتين بالإجراء ربطاً معتمداً."""
        values = {FEB: hours, MAR: hours}, {FEB: volume, MAR: volume}
        duration = self.series("hours", "lower_is_better", values[0])
        count = self.series("count", "higher_is_better", values[1])
        self.link_series(duration, "duration", doc=doc)
        self.link_series(count, "volume", doc=doc)
        return {"duration_series_id": duration, "volume_series_id": count}

    def link_series(self, series, role, doc=None, approve=True, status=200):
        path = f"/measurement/procedures/{(doc or self.doc)['id']}/series"
        _as(self.http, person(self.org, CONTRIBUTOR))
        made = ok(self.http.post(path, json={"series_id": series, "role": role}), status)
        return ok(self.decide_series(made)) if approve and status == 200 else made

    def decide_series(self, link, verdict="approve", who=None, **body):
        _as(self.http, who or person(self.org, REVIEWER))
        return self.http.post(f"/measurement/series-links/{link['id']}/{verdict}", json=body)

    def counted_saving(self):
        entry = ok(self.record(self.ready()))
        return ok(self.decide(entry))

    def link(self, doc=None, status=200, version=None, links=None, evidence=None):
        doc = doc or self.doc
        if links is None:
            item = evidence or self.evidence()
            links = [{"step_no": 1, "metric": m, "evidence_item_id": item} for m in FIGURES]
        _as(self.http, person(self.org, CONTRIBUTOR))
        body = {"version": version or doc["version"], "links": links}
        return ok(self.http.post(f"/measurement/procedures/{doc['id']}/evidence", json=body),
                  status)  # fmt: skip

    def reference(self, approve=True, status=200, **fields):
        body = {"kind": "hour_cost", "name_ar": "تكلفة ساعة العمل", "value": "20.10",
                "currency": "XTS", "source_ar": "لائحة اختبار", "effective_from": "2026-01-01",
                **fields}  # fmt: skip
        body.setdefault("evidence_item_id", self.evidence())
        _as(self.http, person(self.org, OWNER))
        made = ok(self.http.post("/measurement/references", json=body), status)
        if approve and status == 200:
            _as(self.http, person(self.org, REVIEWER))
            made = ok(self.http.post(f"/measurement/references/{made['id']}/approve", json={}))
        return made

    def median(self, **fields):
        return self.reference(**{"kind": "regional_median", "key": "study", "value": "1000",
                                 "name_ar": "دراسة إجراء", **fields})  # fmt: skip

    def body(self, **fields):
        return {"procedure_id": self.doc["id"], "period": FEB, **fields}

    def ready(self):
        """كل ما يلزم الوفر المباشر؛ يعيد طلبه."""
        self.link()
        self.reference()
        return self.body(**self.measured_period())

    def record(self, body, kind="direct-saving", who=None):
        _as(self.http, who or person(self.org, CONTRIBUTOR))
        return self.http.post(f"/measurement/entries/{kind}", json=body)

    def decide(self, entry, verdict="approve", who=None, **body):
        _as(self.http, who or person(self.org, REVIEWER))
        return self.http.post(f"/measurement/entries/{entry['id']}/{verdict}", json=body)

    def summary(self, **params):
        _as(self.http, person(self.org, REVIEWER))
        return ok(self.http.get("/measurement/summary", params={**YEAR, **params}))

    def reject_evidence(self, item):
        with self.db.owner_conn() as conn:
            conn.execute("ALTER TABLE evidence.items DISABLE TRIGGER USER")
            conn.execute(
                "UPDATE evidence.items SET status = 'rejected',"
                " rejection_reason_ar = 'سبب' WHERE id = %s",
                (item,),
            )
            conn.execute("ALTER TABLE evidence.items ENABLE TRIGGER USER")


@pytest.fixture
def http(zb_http, tmp_path):  # noqa: F811
    state = zb_http.app.state
    state.zero_bureaucracy = BaselineService(
        org_service(tmp_path).files, ZbSettings.from_defaults(), clock=lambda: EARLY)  # fmt: skip
    state.zb_triage = TriageService(50, v1_hub(clock=lambda: EARLY), lambda: EARLY)
    state.measurement = LedgerService(RoiSettings.from_defaults(), clock=lambda: NOW)
    return zb_http


@pytest.fixture
def world(database, http, orgs, roi_contracts, tmp_path):  # noqa: F811
    return World(database, http, orgs[0], tmp_path)


# --- الوفر المباشر ---


def test_a_measured_saving_counts_only_after_another_person_approves_it(world):
    entry = ok(world.record(world.ready()))
    assert (entry["amount"], entry["currency"], entry["hours_saved"]) == (
        "100.50", "XTS", "5.0000")  # fmt: skip  # (3 − 2.5) × 10 × 20.10
    assert (entry["basis"], entry["label_ar"], entry["status"]) == ("measured", "مقيس", "pending")
    assert entry["counts"] is False and world.summary()["currencies"] == []
    assert world.summary()["not_counted"] == {"pending": 1, "lapsed": 0, "partial": 0}
    approved = ok(world.decide(entry))
    assert approved["counts"] is True
    [total] = world.summary()["currencies"]
    assert total["direct_saving"]["amount"] == "100.50"
    assert total["direct_saving"]["basis"] == "measured" and "total" not in total
    assert total["direct_saving"]["entry_ids"] == [entry["id"]]
    assert world.summary(to="2026-02-10")["not_counted"]["partial"] == 1
    # كل رقم في درج الإثبات بدليله
    inputs = approved["proof"]["inputs"]
    assert inputs["baseline_version"] == 1 and inputs["steps"][0]["evidence_item_ids"]
    assert len(entry["evidence_item_ids"]) == 6


def test_recomputation_gives_the_same_hash_and_names_the_record(world):
    body = world.ready()
    first, second = ok(world.record(body)), ok(world.record(body))
    _as(world.http, person(world.org, REVIEWER))
    checks = [ok(world.http.get(f"/measurement/entries/{e['id']}/verification"))
              for e in (first, second)]  # fmt: skip
    assert all(c["reproduced"] and c["output_hash"] == c["saved_output_hash"] for c in checks)
    assert checks[0]["output_hash"] == checks[1]["output_hash"]
    assert checks[0]["input_hash"] == checks[1]["input_hash"]
    assert checks[0]["decision_record_id"] == first["decision_record_id"]
    assert checks[0]["engine_id"] == "roi.direct_saving"


def test_before_the_hour_cost_a_saving_is_hours_without_an_amount(world):
    """Q-331 البند 10: ساعات بلا مبلغ ولا صفر مكانه، حتى تعتمد الجهة تكلفة سارية في بدء الفترة."""
    world.link()
    body = world.body(**world.measured_period())
    world.reference(approve=False)
    world.reference(effective_from="2026-02-02")  # بعد بدء الفترة
    entry = ok(world.record(body))
    assert (entry["hours_saved"], entry["basis"]) == ("5.0000", "measured")
    assert (entry["amount"], entry["currency"], entry["reference_id"]) == (None, None, None)
    assert "بلا مبلغ" in entry["label_ar"] and entry["gross_ar"] is None
    assert not {"amount", "currency", "hour_cost"} & set(entry["proof"]["output"])
    ok(world.decide(entry))
    summary = world.summary()
    assert summary["currencies"] == []  # لا مبلغ، ولا صفر في عملة
    assert summary["hours_only"]["hours_saved"] == "5.0000"
    assert summary["hours_only"]["entry_ids"] == [entry["id"]] and "amount" not in str(summary)
    _as(world.http, person(world.org, REVIEWER))
    assert ok(world.http.get(f"/measurement/entries/{entry['id']}/verification"))["reproduced"]


def test_an_hours_entry_is_recorded_anew_once_the_cost_is_approved(world):
    world.link()
    body = world.body(**world.measured_period())
    hours = ok(world.record(body))
    world.reference()
    assert refused(world.decide(hours)) == "inputs_changed"
    priced = ok(world.record(body))
    assert priced["amount"] == "100.50"
    ok(world.decide(priced))
    assert world.summary()["hours_only"] is None


def test_the_cost_in_force_at_the_period_start_is_used(world):
    body = world.ready()
    world.reference(value="30", effective_from="2026-03-01")
    assert ok(world.record(body))["amount"] == "100.50"
    assert ok(world.record({**body, "period": MAR}))["amount"] == "150.00"


def test_every_baseline_figure_needs_approved_evidence(world):
    world.reference()
    body = world.body(**world.measured_period())
    refusal = world.record(body)
    assert refused(refusal) == "baseline_without_evidence"
    assert refusal.json()["detail"]["items"] == ["step:1.processing_minutes", "step:1.repetitions"]
    waiting = world.evidence(approve=False)
    assert world.link(status=409, evidence=waiting)["detail"]["code"] == "evidence_not_approved"
    linked = world.link()
    counts = {(f["step_no"], f["metric"]): f["evidence_counts"] for f in linked["figures"]}
    assert counts == {(n, m): n == 1 and m in FIGURES  # زمن الانتظار يُعرض، ولا يلزم الوفر
                      for n in (1, 2) for m in (*FIGURES, "waiting_minutes")}  # fmt: skip
    ok(world.record(body))


def test_an_estimated_baseline_never_becomes_a_measured_saving(world):
    doc = world.approved_output("PR-10", waiting_minutes=z.stated(5))  # الانتظار ليس تكلفة
    body = z.form("PR-12", steps=[t.counted(1, processing_minutes=z.stated(90))])
    guess = frozen(world.http, world.org, body)
    link = [{"step_no": 1, "metric": "processing_minutes", "evidence_item_id": world.evidence()}]
    assert world.link(guess, 409, links=link)["detail"]["code"] == "not_measured"
    world.link(doc)
    world.reference()
    ok(world.record({**world.body(**world.measured_period(doc=doc)), "procedure_id": doc["id"]}))


@pytest.mark.parametrize(
    ("steps", "code"),
    [([t.counted(1, processing_minutes=z.stated(90))], "baseline_not_measured"),
     ([t.counted(1, performer="unspecified")], "performer_unspecified"),
     ([t.counted(1, performer="customer")], "no_employee_steps")],
)  # fmt: skip
def test_a_baseline_that_does_not_show_employee_time_is_refused(world, steps, code):
    doc = frozen(world.http, world.org, z.form("PR-13", steps=steps))
    _as(world.http, person(world.org, CONTRIBUTOR))
    made = ok(world.http.post(f"/zb/procedures/{doc['id']}/triage", json={
        "version": 1, "steps": [{"step_no": 1, **t.BY_PATH["simplify"]}]}))  # fmt: skip
    _as(world.http, person(world.org, REVIEWER))
    ok(decide(world.http, made, 1))
    world.reference()
    body = {**world.body(**world.measured_period(doc=doc)), "procedure_id": doc["id"]}
    assert refused(world.record(body)) == code


def test_a_saving_needs_an_approved_output_before_the_period(world):
    body = world.ready()
    other = world.procedure("PR-14")
    world.link(other)
    assert refused(world.record({**body, "procedure_id": other["id"]})) == "output_not_approved"
    assert refused(world.record({**body, "period": "2026-01"})) == "output_not_approved"
    assert refused(world.record({**body, "period": "2026-12"})) == "period_open"


def test_a_newer_baseline_stops_what_was_built_on_the_older(world):
    """Q-330: المسارات المعتمدة من خط أقدم لا يُبنى عليها، ولا يُعتمد قيد سُجل عليه."""
    body = world.ready()
    entry = ok(world.record(body))
    newer = world.procedure("PR-9", waiting_minutes=z.measured(3))
    assert newer["version"] == 2
    assert refused(world.record(body)) == "stale_baseline"
    assert refused(world.decide(entry)) == "stale_baseline"
    assert world.link(status=409, version=1)["detail"]["code"] == "stale_baseline"
    world.triage(newer)
    assert refused(world.record(body)) == "baseline_without_evidence"  # الربط لكل نسخة
    world.link(newer)
    assert refused(world.decide(entry)) == "inputs_changed"
    assert ok(world.record(body))["baseline_version"] == 2


def test_a_changed_source_needs_a_new_entry(world):
    entry = ok(world.record(world.ready()))
    world.reference(value="25")
    assert refused(world.decide(entry)) == "inputs_changed"
    ok(world.decide(entry, "reject", note_ar="تغيرت التكلفة"))
    assert refused(world.decide(entry)) == "not_decidable"


def test_the_last_approved_cost_wins_when_the_clock_does_not_move(world):
    """الساعة ثابتة، وتاريخ السريان واحد: الأخير اعتماداً يسري، لا معرّف عشوائي."""
    body = world.ready()
    for value, amount in [("25", "125.00"), ("30", "150.00"), ("22", "110.00"),
                          ("40", "200.00"), ("21", "105.00"), ("35", "175.00")]:  # fmt: skip
        world.reference(value=value)
        assert ok(world.record(body))["amount"] == amount


def test_a_longer_time_is_shown_as_a_loss(world):
    world.link()
    world.reference()
    entry = ok(world.record(world.body(**world.measured_period(hours="4"))))
    ok(world.decide(entry))
    [total] = world.summary()["currencies"]
    assert total["direct_saving"]["amount"] == entry["amount"] == "-201.00"


@pytest.mark.parametrize(
    ("change", "field"),
    [({"period": "فبراير"}, "period"), ({"procedure_id": "x"}, "procedure_id"),
     ({"amount": "5"}, "amount"), ({"period": "2026-04"}, "duration_series_id")],
)  # fmt: skip
def test_a_malformed_request_names_its_field(world, change, field):
    response = world.record({**world.ready(), **change})
    assert ok(response, 422)["detail"]["field"] == field


# --- ربط السلسلة بالإجراء (Q-331 البند 6) ---


def test_a_saving_reads_only_series_linked_to_its_procedure(world):
    body = world.ready()
    loose = world.series("hours", "lower_is_better", {FEB: "1"})
    refusal = world.record({**body, "duration_series_id": loose})
    assert refused(refusal) == "series_not_linked"
    assert refusal.json()["detail"]["items"] == [f"series:{loose}"]
    waiting = world.link_series(loose, "duration", approve=False)
    assert refused(world.record({**body, "duration_series_id": loose})) == "series_not_linked"
    assert refused(world.decide_series(waiting, "reject"), 422) == "invalid_request"
    assert ok(world.decide_series(waiting, "reject", note_ar="لإجراء آخر"))["status"] == "rejected"
    assert refused(world.decide_series(waiting)) == "not_decidable"
    swapped = {"duration_series_id": body["volume_series_id"],
               "volume_series_id": body["duration_series_id"]}  # fmt: skip
    assert refused(world.record({**body, **swapped})) == "series_not_linked"
    other = world.approved_output("PR-15")
    world.link(other)
    assert refused(world.record({**body, "procedure_id": other["id"]})) == "series_not_linked"
    again = world.link_series(body["duration_series_id"], "duration", doc=other, status=409)
    assert again["detail"]["code"] == "series_linked"


def test_a_series_fits_its_role_and_is_approved(world):
    count = world.series("count", "higher_is_better", {FEB: "1"})
    rising = world.series("hours", "higher_is_better", {FEB: "1"})
    for series, role in ((count, "duration"), (rising, "duration"), (rising, "volume")):
        assert world.link_series(series, role, status=422)["detail"]["field"] == "series_id"
    assert world.link_series(count, "cost", status=422)["detail"]["field"] == "role"
    assert world.link_series(str(uuid.uuid4()), "volume", status=422)["detail"]["field"]


def test_waiting_time_is_linked_to_evidence_and_never_enters_a_saving(world):
    entry, item = world.counted_saving(), world.evidence()
    links = [{"step_no": 1, "metric": "waiting_minutes", "evidence_item_id": item}]
    made = world.link(links=links)
    [found] = [f for f in made["figures"] if f["metric"] == "waiting_minutes" and f["step_no"] == 1]
    assert (found["evidence_item_id"], found["evidence_counts"]) == (item, True)
    shown = ok(world.http.get(f"/measurement/entries/{entry['id']}"))
    assert shown["counts"] and item not in shown["evidence_item_ids"]
    doc = world.procedure("PR-19", waiting_minutes=z.stated(5))
    assert world.link(doc, 409, links=links)["detail"]["code"] == "not_measured"


def test_whoever_links_a_series_does_not_approve_it(world):
    both, series = two_roles(world.org), world.series("count", "higher_is_better", {FEB: "1"})
    _as(world.http, both)
    path = f"/measurement/procedures/{world.doc['id']}/series"
    made = ok(world.http.post(path, json={"series_id": series, "role": "volume"}))
    assert world.decide_series(made, who=both).status_code == 403
    ok(world.decide_series(made))
    assert [i["status"] for i in ok(world.http.get(path))["items"]] == ["approved"]
    assert world.decide_series({"id": uuid.uuid4()}).status_code == 404


def test_withdrawing_a_link_stops_what_was_built_on_it(world):
    entry = world.counted_saving()
    path = f"/measurement/procedures/{world.doc['id']}/series"
    link = next(i for i in ok(world.http.get(path))["items"] if i["role"] == "duration")
    ok(world.decide_series(link, "withdraw", note_ar="السلسلة لإجراء آخر"))
    summary = world.summary()
    assert summary["currencies"] == [] and summary["not_counted"]["lapsed"] == 1
    shown = ok(world.http.get(f"/measurement/entries/{entry['id']}"))
    assert shown["lapsed"] == [f"series:{link['series_id']}"]
    ok(world.decide(entry, "withdraw", note_ar="ربط خاطئ"))
    world.link_series(link["series_id"], "duration")  # السحب يحررها لربط جديد


@pytest.mark.parametrize(
    ("role", "scope"),
    list(itertools.product([None, *Role], ["tenant", "department", "other_department"])),
)
def test_series_permission_matrix(world, role, scope):
    series = world.series("count", "higher_is_better", {FEB: "1"})
    link = world.link_series(series, "volume", approve=False)
    who, covered = person(world.org, role, scope, world.units), scope != "other_department"
    path = f"/measurement/procedures/{world.doc['id']}/series"
    _as(world.http, who)
    reads = role in (OWNER, CONTRIBUTOR, REVIEWER) and covered
    assert world.http.get(path).status_code == (200 if reads else 403)
    writes = role in (OWNER, CONTRIBUTOR) and covered
    assert world.http.post(path, json={}).status_code == (422 if writes else 403)
    verdict = world.decide_series(link, "reject", who=who, note_ar="سبب").status_code
    assert verdict == (200 if role is REVIEWER and covered else 403)


def test_series_links_wait_for_their_contract_alone(world, without_series_contracts):  # noqa: F811
    _as(world.http, person(world.org, CONTRIBUTOR))
    path = f"/measurement/procedures/{world.doc['id']}/series"
    assert refused(world.http.get(path)) == "contract_pending"
    assert refused(world.http.post(path, json={})) == "contract_pending"
    assert ok(world.http.get("/measurement/entries"))["total"] == 0


def test_the_database_keeps_series_links(world, database):
    series = world.series("count", "higher_is_better", {FEB: "1"})
    link = world.link_series(series, "volume")
    statements = [
        "UPDATE measurement.series_links SET role = 'duration' WHERE id = %s",
        "UPDATE measurement.series_links SET status = 'pending' WHERE id = %s",
        "DELETE FROM measurement.series_links WHERE id = %s",
    ]
    for sql in statements:
        with database.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(sql, (link["id"],))


# --- المساهمون في وفر واحد (DS-07.R008) ---


def shared_by_two(world, first="2", second="1", **fields):
    item = world.evidence()
    return {
        "contributors": [{"key": "form", "name_ar": "نموذج موحد"},
                         {"key": "agent", "name_ar": "مدقق آلي"}],
        "coalitions": [
            {"members": ["form"], "value": first, "evidence_item_ids": [item]},
            {"members": ["agent"], "value": second, "evidence_item_ids": [item]}], **fields,
    }  # fmt: skip


def test_two_contributors_share_one_saving_and_never_exceed_it(world):
    entry = ok(world.record({**world.ready(), **shared_by_two(world)}))
    # التحالف الكامل 5 ساعات مقيسة: النموذج (2 + 4)/2 = 3، والمدقق (1 + 3)/2 = 2
    found = {c["key"]: (c["hours"], c["share"], c["amount"]) for c in entry["contributors"]}
    assert found == {"form": ("3.0000", 6000, "60.30"), "agent": ("2.0000", 4000, "40.20")}
    ok(world.decide(entry))
    [total] = world.summary()["currencies"]
    assert total["direct_saving"]["amount"] == "100.50"  # الوفر مرة واحدة
    _as(world.http, person(world.org, REVIEWER))
    check = ok(world.http.get(f"/measurement/entries/{entry['id']}/verification"))
    assert check["reproduced"] and check["attribution"]["engine_id"] == "attribution.shapley"
    assert check["attribution"]["output_hash"] == check["attribution"]["saved_output_hash"]


def test_hours_can_be_shared_before_a_cost(world):
    world.link()
    body = world.body(**world.measured_period())
    entry = ok(world.record({**body, **shared_by_two(world)}))
    assert [c["amount"] for c in entry["contributors"]] == [None, None]
    ok(world.decide(entry))


def test_shares_that_do_not_match_the_saving_are_refused(world, monkeypatch):
    """لو أخطأ حساب التوزيع أو عُبث به، ترفضه القاعدة قبل الحفظ."""
    body, real = {**world.ready(), **shared_by_two(world)}, service._splits
    for change, code in ((1, "shares_exceed_saving"), (-1, "shares_incomplete")):

        def wrong(made, shared, change=change):
            first, *rest = real(made, shared)
            shares = (first.shares[0] + change, *first.shares[1:])
            return [service.Split(first.saving, shares), *rest]

        monkeypatch.setattr(service, "_splits", wrong)
        assert refused(world.record(body)) == code
    _as(world.http, person(world.org, REVIEWER))
    assert ok(world.http.get("/measurement/entries"))["total"] == 0


def test_a_split_needs_every_coalition_and_a_gain(world):
    body = world.ready()
    split = shared_by_two(world)
    missing = {**split, "coalitions": split["coalitions"][:1]}
    assert refused(world.record({**body, **missing}), 422) == "invalid_inputs"
    more = shared_by_two(world, first="6")  # أكبر من الوفر المقيس كله
    assert refused(world.record({**body, **more}), 422) == "invalid_inputs"
    assert refused(world.record({**body, "contributors": split["contributors"]}), 422)
    nameless = {**split, "contributors": [{"key": "form"}, {"key": "agent"}]}
    assert ok(world.record({**body, **nameless}), 422)["detail"]["field"] == "name_ar"
    waiting = shared_by_two(world)
    waiting["coalitions"][0]["evidence_item_ids"] = [world.evidence(approve=False)]
    assert refused(world.record({**body, **waiting})) == "evidence_not_approved"
    slower = world.series("hours", "lower_is_better", {FEB: "4"})
    world.link_series(slower, "duration")
    loss = {**body, **split, "duration_series_id": slower}
    assert refused(world.record(loss)) == "nothing_to_share"


# --- الأثر المتتابع (DS-07.R007) ---


def cascade_of(world, source, *targets, **fields):
    """من الإجراء المصدر إلى كل هدف على التوالي، بنصف الأثر."""
    chain = [world.doc, *targets]
    edges = [{"source_procedure_id": a["id"], "target_procedure_id": b["id"],
              "coefficient": "0.5", "confidence": c, "source_ar": "سجل الربط، ص 3",
              "evidence_item_ids": [world.evidence()], **fields}
             for a, b, c in zip(chain, targets, ("high", "low"), strict=False)]  # fmt: skip
    return {"source_entry_id": source["id"], "edges": edges}


def test_a_cascade_is_an_estimate_with_its_own_approval(world):
    source = world.counted_saving()
    second, third = world.procedure("PR-20"), world.procedure("PR-21")
    entry = ok(world.record(cascade_of(world, source, second, third), "cascade"))
    assert entry["amount"] == "75.38"  # 50.25 + 25.125
    assert (entry["basis"], entry["confidence"]) == ("estimated", "low")  # أضعف حلقة
    assert "تقدير" in entry["label_ar"] and "ثقة منخفضة" in entry["label_ar"]
    assert [e["confidence"] for e in entry["cascade_links"]] == ["high", "low"]
    nodes = entry["proof"]["output"]["nodes"]
    assert [n["confidence"] for n in nodes] == ["high", "low"]
    [before] = world.summary()["currencies"]
    assert before["cascade"]["entry_ids"] == [] and world.summary()["not_counted"]["pending"] == 1
    ok(world.decide(entry))
    [after] = world.summary()["currencies"]
    assert after["cascade"]["amount"] == "75.38" and after["cascade"]["basis"] == "estimated"
    assert after["direct_saving"]["amount"] == "100.50" and "total" not in after
    # الإجراء الذي بلغه الأثر محتسب في الفترة نفسها
    again = world.record(cascade_of(world, source, third), "cascade")
    assert refused(again) == "double_count"


def test_a_cascade_stops_with_its_source(world, database):
    source = world.counted_saving()
    target = world.procedure("PR-20")
    counted = ok(world.record(cascade_of(world, source, target), "cascade"))
    waiting = ok(world.record(cascade_of(world, source, target), "cascade"))
    ok(world.decide(counted))
    ok(world.decide(source, "withdraw", note_ar="خطأ"))
    assert world.summary()["not_counted"]["lapsed"] == 1
    shown = ok(world.http.get(f"/measurement/entries/{counted['id']}"))
    assert shown["counts"] is False and shown["lapsed"] == [f"entry:{source['id']}"]
    ok(world.decide(counted, "withdraw", note_ar="سُحب المصدر"))
    assert refused(world.decide(waiting)) == "source_not_counted"
    by = uuid.uuid4()
    with database.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation, match="sour"):
        conn.execute("UPDATE measurement.roi_entries SET status = 'approved', decided_by = %s,"
                     " decided_at = now() WHERE id = %s", (by, waiting["id"]))  # fmt: skip


def test_a_link_without_a_documented_coefficient_is_refused(world):
    source = world.counted_saving()
    target, idle = world.procedure("PR-20"), world.procedure("PR-21")
    good = cascade_of(world, source, target)
    for change, field in (({"coefficient": None}, "edges"), ({"confidence": None}, "edges"),
                          ({"source_ar": ""}, "source_ar"),
                          ({"evidence_item_ids": []}, "evidence_item_ids")):  # fmt: skip
        body = {**good, "edges": [{**good["edges"][0], **change}]}
        assert ok(world.record(body, "cascade"), 422)["detail"]["field"] == field
    above = {**good, "edges": [{**good["edges"][0], "coefficient": "1.1"}]}
    assert refused(world.record(above, "cascade"), 422) == "invalid_inputs"
    zero = {**good, "edges": [{**good["edges"][0], "coefficient": "0"}]}
    assert refused(world.record(zero, "cascade")) == "no_impact"
    waiting = cascade_of(world, source, target, evidence_item_ids=[world.evidence(approve=False)])
    assert refused(world.record(waiting, "cascade")) == "evidence_not_approved"
    aside = {**good["edges"][0], "source_procedure_id": idle["id"]}
    apart = {**good, "edges": [*good["edges"], aside]}
    assert refused(world.record(apart, "cascade")) == "not_reached"


def test_a_cascade_starts_from_a_counted_amount(world):
    target = world.procedure("PR-20")
    pending = ok(world.record(world.ready()))
    body = cascade_of(world, pending, target)
    assert refused(world.record(body, "cascade")) == "source_not_counted"
    assert (
        world.record({**body, "source_entry_id": str(uuid.uuid4())}, "cascade").status_code == 404
    )


def test_whoever_records_a_cascade_does_not_approve_it(world):
    source, both = world.counted_saving(), two_roles(world.org)
    body = cascade_of(world, source, world.procedure("PR-20"))
    entry = ok(world.record(body, "cascade", who=both))
    assert world.decide(entry, who=both).status_code == 403


@pytest.mark.parametrize("scope", ["tenant", "department", "other_department"])
@pytest.mark.parametrize("role", [None, *Role])
def test_cascade_permission_matrix(world, role, scope):
    """على كل وحدة في السلسلة؛ والمساهم المقيد بإدارة لا يقرأ أدلة المعيار كله، فيُرفض أيضاً."""
    body = cascade_of(world, world.counted_saving(), world.procedure("PR-20"))
    entry = ok(world.record(body, "cascade"))
    who = person(world.org, role, scope, world.units)
    made = world.record(body, "cascade", who=who).status_code
    assert made == (200 if role in (OWNER, CONTRIBUTOR) and scope == "tenant" else 403)
    verdict = world.decide(entry, "reject", who=who, note_ar="سبب").status_code
    assert verdict == (200 if role is REVIEWER and scope != "other_department" else 403)


# --- منع الازدواج ---


def test_the_same_saving_is_refused_twice(world, database):
    body = world.ready()
    first, twin = ok(world.record(body)), ok(world.record(body))
    ok(world.decide(first))
    again = world.record(body)
    assert refused(again) == "double_count"
    assert f"procedure:{world.doc['id']}" in again.json()["detail"]["items"]
    assert refused(world.decide(twin)) == "double_count"
    ok(world.record({**body, "period": MAR}))
    # والقاعدة ترفضه ولو كُتب من غير الخدمة
    with database.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation, match="twice"):
        conn.execute("UPDATE measurement.roi_entries SET status = 'approved', decided_by = %s,"
                     " decided_at = now() WHERE id = %s", (uuid.uuid4(), twin["id"]))  # fmt: skip
    ok(world.decide(first, "withdraw", note_ar="خطأ في الفترة"))
    ok(world.decide(twin))
    assert world.summary()["currencies"][0]["direct_saving"]["amount"] == "100.50"


# --- تجنب التكلفة ---


def test_cost_avoidance_stays_an_estimate_with_its_range(world):
    world.reference()
    world.median(tolerance="0.2")
    output = world.evidence()
    body = {"reference_key": "study", "output_evidence_id": output}
    entry = ok(world.record(body, "cost-avoidance"))
    assert (entry["amount"], entry["low"], entry["high"]) == ("1000.00", "800.00", "1200.00")
    assert (entry["basis"], entry["label_ar"]) == ("estimated", "تقدير بوسيط إقليمي موثّق")
    ok(world.decide(entry))
    [total] = world.summary()["currencies"]
    assert total["cost_avoidance"]["basis"] == "estimated" and "total" not in total
    assert total["direct_saving"]["amount"] == "0.00"
    assert total["cost_avoidance"]["low"] == "800.00"
    assert refused(world.record(body, "cost-avoidance")) == "double_count"
    other = {**body, "output_evidence_id": world.evidence()}  # الوسيط نفسه في السنة نفسها
    assert refused(world.record(other, "cost-avoidance")) == "double_count"


def test_avoidance_needs_an_approved_output_and_an_approved_median(world):
    """ولا ينتظر تكلفة الساعة: لا تكلفة هنا (Q-331 البند 2)."""
    output = world.evidence()
    body = {"reference_key": "study", "output_evidence_id": output}
    assert refused(world.record(body, "cost-avoidance")) == "median_unset"
    world.median(approve=False)
    assert refused(world.record(body, "cost-avoidance")) == "median_unset"
    made = world.median()
    assert made["tolerance"] == "0.1000"  # الافتراضي [تقدير]
    waiting = {**body, "output_evidence_id": world.evidence(approve=False)}
    assert refused(world.record(waiting, "cost-avoidance")) == "output_not_approved"
    ok(world.record(body, "cost-avoidance"))


# --- المراجع ---


@pytest.mark.parametrize(
    ("fields", "field"),
    [({"value": "0"}, "value"), ({"value": "1.234"}, "value"), ({"value": True}, "value"),
     ({"value": "-1"}, "value"), ({"currency": "xts"}, "currency"),
     ({"source_ar": " "}, "source_ar"), ({"effective_from": "2026"}, "effective_from"),
     ({"tolerance": "0.1"}, "key"),
     ({"kind": "other"}, "kind"), ({"extra": 1}, "extra"),
     ({"kind": "regional_median", "key": "Study"}, "key"),
     ({"kind": "regional_median", "key": "study", "tolerance": "1"}, "tolerance")],
)  # fmt: skip
def test_a_reference_without_a_clear_source_is_refused(world, fields, field):
    assert world.reference(status=422, **fields)["detail"]["field"] == field


def test_a_reference_is_decided_once_by_another_person(world):
    both = two_roles(world.org)
    body = {"kind": "hour_cost", "name_ar": "تكلفة", "value": "20", "currency": "XTS",
            "source_ar": "لائحة", "effective_from": "2026-01-01",
            "evidence_item_id": world.evidence()}  # fmt: skip
    _as(world.http, both)
    made = ok(world.http.post("/measurement/references", json=body))
    path = f"/measurement/references/{made['id']}"
    assert world.http.post(f"{path}/approve", json={}).status_code == 403
    _as(world.http, person(world.org, REVIEWER))
    assert refused(world.http.post(f"{path}/reject", json={}), 422) == "invalid_request"
    assert ok(world.http.post(f"{path}/reject", json={"note_ar": "سند قديم"}))["note_ar"]
    assert refused(world.http.post(f"{path}/approve", json={})) == "already_decided"
    missing = world.http.post(f"/measurement/references/{uuid.uuid4()}/approve", json={})
    assert missing.status_code == 404


# --- بعد الاعتماد ---


def test_an_entry_stops_counting_when_its_evidence_does(world):
    entry = ok(world.record(world.ready()))
    ok(world.decide(entry))
    lost = entry["proof"]["inputs"]["hour_cost"]["evidence_item_ids"][0]
    world.reject_evidence(lost)
    summary = world.summary()
    assert summary["currencies"] == [] and summary["not_counted"]["lapsed"] == 1
    shown = ok(world.http.get(f"/measurement/entries/{entry['id']}"))
    assert shown["counts"] is False and shown["lapsed"] == [f"evidence:{lost}"]


def test_the_database_keeps_the_ledger_even_from_its_owner(world, database):
    entry = ok(world.record(world.ready()))
    by = uuid.uuid4()
    statements = [
        ("UPDATE measurement.roi_entries SET amount = 1", ()),
        ("DELETE FROM measurement.roi_entries", ()),
        ("TRUNCATE measurement.roi_claims", ()),
        ("UPDATE measurement.roi_claims SET to_date = from_date", ()),
        ("DELETE FROM measurement.figure_evidence", ()),
        ("UPDATE measurement.reference_values SET value = 1", ()),
        ("UPDATE measurement.roi_entries SET status = 'approved', decided_by = created_by,"
         " decided_at = now() WHERE id = %s", (entry["id"],)),
        ("UPDATE measurement.roi_entries SET status = 'withdrawn', withdrawn_by = %s,"
         " withdrawn_at = now(), withdrawn_note_ar = 'x' WHERE id = %s", (by, entry["id"])),
    ]  # fmt: skip
    for sql, args in statements:
        with database.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(sql, args)
    world.reject_evidence(entry["evidence_item_ids"][0])
    with database.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation, match="evid"):
        conn.execute("UPDATE measurement.roi_entries SET status = 'approved', decided_by = %s,"
                     " decided_at = now() WHERE id = %s", (by, entry["id"]))  # fmt: skip


# --- الصلاحيات والعزل والتدقيق ---


@pytest.mark.parametrize(
    ("role", "scope"),
    list(itertools.product([None, *Role], ["tenant", "department", "other_department"])),
)
def test_permission_matrix(world, role, scope):
    entry = ok(world.record(world.ready()))
    who = person(world.org, role, scope, world.units)
    _as(world.http, who)
    covered = scope != "other_department"
    reads = role in (OWNER, CONTRIBUTOR, REVIEWER)
    get, post = world.http.get, world.http.post
    entry_path = f"/measurement/entries/{entry['id']}"
    expected = 200 if reads and covered else 403
    for path in (entry_path, f"{entry_path}/verification",
                 f"/measurement/procedures/{world.doc['id']}/evidence"):  # fmt: skip
        assert get(path).status_code == expected, path
    listed = get("/measurement/entries")
    assert listed.status_code == (200 if reads else 403)
    if reads:
        assert listed.json()["total"] == (1 if covered else 0)
    tenant = scope == "tenant"
    assert get("/measurement/references").status_code == (200 if reads and tenant else 403)
    propose = post("/measurement/references", json={}).status_code
    assert propose == (422 if role is OWNER and tenant else 403)
    links = post(f"/measurement/procedures/{world.doc['id']}/evidence", json={}).status_code
    assert links == (409 if role in (OWNER, CONTRIBUTOR) and covered else 403)
    verdict = post(f"{entry_path}/reject", json={"note_ar": "سبب"}).status_code
    assert verdict == (200 if role is REVIEWER and covered else 403)


def test_the_recorder_does_not_approve(world):
    both = two_roles(world.org)
    entry = ok(world.record(world.ready(), who=both))
    assert world.decide(entry, who=both).status_code == 403


def test_another_tenant_sees_nothing(world, orgs):  # noqa: F811
    entry = ok(world.record(world.ready()))
    _as(world.http, person(orgs[1], REVIEWER))
    assert world.http.get(f"/measurement/entries/{entry['id']}").status_code == 404
    assert ok(world.http.get("/measurement/entries"))["total"] == 0
    assert ok(world.http.get("/measurement/references"))["items"] == []
    assert world.decide(entry, who=person(orgs[1], REVIEWER)).status_code == 404


def test_every_write_is_audited_without_amounts_or_text(world, database):
    entry = ok(world.record(world.ready()))
    ok(world.decide(entry))
    ok(world.decide(entry, "withdraw", note_ar="سبب سري"))
    world.decide(entry)
    names = ("series_linked", "series_approved", "reference_saved", "reference_approved",
             "evidence_linked", "entry_recorded", "entry_approved", "entry_withdrawn",
             "write_rejected")  # fmt: skip
    found = {n: audits(database, world.org, f"roi.{n}") for n in names}
    assert all(found.values()), found
    assert found["entry_approved"][0]["details"] == {
        "kind": "direct_saving", "decision_record_id": entry["decision_record_id"],
        "baseline_version": 1, "evidence": 6}  # fmt: skip
    assert found["write_rejected"][-1]["details"] == {
        "operation": "entry_approved", "code": "not_decidable"}  # fmt: skip
    assert "100.50" not in str(found) and "سري" not in str(found)


def test_the_list_filters_and_bounds_its_pages(world):
    ok(world.record(world.ready()))
    get = world.http.get
    assert ok(get("/measurement/entries", params={"kind": "cost_avoidance"}))["total"] == 0
    assert ok(get("/measurement/entries", params={"status": "pending", "limit": 1}))["total"] == 1
    assert get("/measurement/entries", params={"limit": 0}).status_code == 422
    assert get("/measurement/entries", params={"limit": 201}).status_code == 422
    backwards = {"from": "2026-02-01", "to": "2026-01-01"}
    assert get("/measurement/summary", params=backwards).status_code == 422
    assert get(f"/measurement/entries/{uuid.uuid4()}").status_code == 404


def test_nothing_works_before_the_contract_is_merged(http, orgs, without_roi_contracts):  # noqa: F811
    _as(http, person(orgs[0], REVIEWER))
    paths = ("references", "entries", f"entries/{uuid.uuid4()}")
    assert {refused(http.get(f"/measurement/{p}")) for p in paths} == {"contract_pending"}
    _as(http, person(orgs[0], OWNER))
    assert refused(http.post("/measurement/references", json={})) == "contract_pending"
    http.app.state.measurement = None
    assert http.get("/measurement/references").status_code == 503

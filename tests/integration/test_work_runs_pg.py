# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-421 على PostgreSQL حقيقي: التشغيل من الواجهة إلى العامل، على مسودة وكيل ووكيل منشور."""

import json
import threading
import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import jsonschema
import pytest

from app.agents.api import AgentRegistry, LoaderSettings, SkillCatalog, SkillManifest
from app.audit.jobs import REGISTRY, JobRunner, JobSettings
from app.commercial.licensing.state import LicenseState
from app.model_gateway.api import RoutingConfigError, load_routing
from app.policy.api import Grant, Role
from app.shared.contracts import load_schema, validate
from app.studio.api import StudioAgents
from app.work.api import (
    Pipeline,
    Pipelines,
    Reference,
    RunPorts,
    Step,
    StepFailed,
    StepPorts,
    StepResult,
    configure,
)
from app.work.levels import MEANING
from app.work.snapshots import PARTS, SOURCE_PARTS
from tests.integration.test_audit_api_pg import States
from tests.integration.test_auth_pg import _member, _org
from tests.integration.test_studio_pg import accepted, make, run, subject
from tests.integration.test_work_api_pg import Api, code
from tests.proposed_contracts import run_contracts, without_run_contracts, work_contracts  # noqa: F401

PROMPT = "اكتب ملخصاً من مدخلات الخطوة السابقة وحدها"
PRIVATE = "نص خاص من الخطوة"


def clock():
    return datetime.now(UTC)


def read(ctx):
    return StepResult(data={"length": len(ctx.task["request"]), "by": ctx.snapshot["charter"]
                            ["goal_ar"]})  # fmt: skip


def write(ctx):
    skills = {s["id"]: s["version"] for s in ctx.snapshot["skills"]}
    ctx.heartbeat()
    return StepResult(
        outputs=(Reference("draft", ctx.step_id, "a" * 64),),
        data={"prompt": ctx.prompt("write"), "skills": skills, "before": ctx.previous,
              "autonomy": ctx.autonomy})  # fmt: skip


def sample(name="sample", version="1.0.0", first=read, second=write, needs=("L0", "L1")):
    return Pipeline(name, version, (
        Step("read", "deterministic", first, needs=needs[0]),
        Step("write", "model", second, needs=needs[1], prompt=PROMPT,
             task_type="draft_subcriterion")))  # fmt: skip


class Fixed:
    """مصدر الوكيل الحقيقي بقيم تُستبدل في ما يعيده."""

    def __init__(self, real, parts=None, **changes):
        self.real, self.parts, self.changes = real, parts or {}, changes

    def capture(self, *args):
        found = self.real.capture(*args)
        return replace(found, parts={**found.parts, **self.parts}, **self.changes)

    def stopped(self, *args):
        return self.real.stopped(*args)

    def ceiling(self, *args):
        found = self.real.ceiling(*args)
        return self.changes.get("ceiling", found)


class Bench(Api):
    def __init__(self, database, tmp_path):
        super().__init__(database, _org(database, "work-runs"))
        self.owner = self.user()
        self.supervisor = self.user(Role.REVIEWER)
        self.studio = make(database, self.org, tmp_path)
        self.designer = subject(self.org, self.owner, Role.CRITERION_OWNER)
        self.licences, self.pipelines = States(), Pipelines()
        self.pipelines.register(sample())
        self.use(StudioAgents(self.studio.registry, lambda: load_routing("test")))

    def use(self, agents):
        """المسودة ``L0``، ومهارات الكتالوج لا تتجاوز ``L1``. فمستوى الوكيل هنا ``L2`` مخترع كي تعمل
        خطوات المسارات كلها؛ والمستويات نفسها في ``test_work_levels_pg.py`` بلا اختراع."""
        if isinstance(agents, StudioAgents):
            agents = Fixed(agents, autonomy="L2", ceiling="L2")
        self.agents = agents
        self.app.state.runs = RunPorts(agents, self.pipelines)
        configure(lambda: StepPorts(self.app.state.runs, self.licences))

    def build(self, goal="متابعة أدلة المعيار الأول"):
        view = run(self.db, self.studio.create_from_goal, self.designer, goal, self.supervisor)
        return uuid.UUID(view["id"])

    def assigned(self, agent, owner=None, project=None):
        owner = owner or self.owner
        project = project or self.project(owner)
        task = self.task(owner, project, executor={"kind": "agent", "agent_id": str(agent)})
        assert self.move(owner, task, "assigned").status_code == 200
        return task

    def start(self, task, who=None, role=Role.CRITERION_OWNER, **body):
        body = {"request_id": str(uuid.uuid4()), "pipeline": "sample"} | body
        return self.call(who or self.owner, "POST", f"/tasks/{task['id']}/runs", json=body,
                         role=role)  # fmt: skip

    def started(self, task, **body):
        found = self.start(task, **body)
        assert found.status_code == 201, found.text
        return found.json()

    def read(self, item, who=None):
        return self.ok(who or self.owner, "GET", f"/runs/{item['id']}")

    def step(self, ahead=0):
        """مهمة واحدة من الطابور، والساعة متقدمة ``ahead`` ثانية."""
        runner = JobRunner(REGISTRY, JobSettings.from_defaults(), worker_id="t421",
                           licensing=self.licences,
                           clock=lambda: clock() + timedelta(seconds=ahead))  # fmt: skip
        with self.db.app_conn() as conn:
            found = runner.run_once(conn)
        return None if found is None else found.outcome

    def finish(self, item):
        while self.step() is not None:
            pass
        return self.read(item)

    def rows(self, query, *params):
        with self.db.app_scope(self.org.id) as conn:
            return conn.execute(query, params).fetchall()

    def count(self):
        return self.rows(
            "SELECT (SELECT count(*) FROM work.agent_snapshots),"
            " (SELECT count(*) FROM work.runs), (SELECT count(*) FROM audit.jobs)"
        )[0]

    def outputs(self, item):
        """ما حفظته الخطوات مشفراً."""
        from app.work import store

        with self.db.app_scope(self.org.id) as conn:
            return [store.step_data(conn, self.org.id, r)
                    for r in store.step_rows(conn, uuid.UUID(item["id"]))]  # fmt: skip


@pytest.fixture
def bench(database, tmp_path, run_contracts):
    made = Bench(database, tmp_path)
    yield made
    configure(None)
    with database.owner_conn() as conn:  # لا مهمة باقية لعامل ملف آخر
        conn.execute("DELETE FROM audit.jobs WHERE tenant_id = %s", (made.org.id,))


# --- القبول ---


def test_two_versions_of_an_unpublished_agent_work_side_by_side(bench):
    """المعيار 1: مسودة تُشغّل ثم تُعدّل وتُشغّل ثانية، والتشغيلان قائمان معاً بلا صف في السجل."""
    build = bench.build()
    first = bench.started(bench.assigned(build))
    run(bench.db, bench.studio.update, bench.designer, build, adopt_recommended=True)
    second = bench.started(bench.assigned(build))
    assert first["status"] == second["status"] == "running"
    assert first["agent"]["id"] == second["agent"]["id"] == str(build)
    assert first["agent"]["kind"] == "draft"
    assert first["snapshot"]["sha256"] != second["snapshot"]["sha256"]
    done = [bench.finish(first), bench.read(second)]
    assert [d["status"] for d in done] == ["succeeded", "succeeded"]
    assert [d["snapshot"] for d in done] == [first["snapshot"], second["snapshot"]]
    assert bench.rows("SELECT count(*) FROM agents.agent_definitions") == [(0,)]


def test_a_run_above_l2_is_refused_and_the_level_used_is_recorded(bench):
    """المعيار 2: لا لقطة ولا تشغيل ولا مهمة، والسبب مدقق. والمقبول يسجل المطلوب والفعلي."""
    task = bench.assigned(bench.build())
    real, before = bench.agents, bench.count()
    assert code(bench.start(task, autonomy="L3")) == (409, "autonomy_above_limit")
    bench.use(Fixed(real, autonomy="L4", ceiling="L4"))  # وكيل أُعلن له L4
    assert code(bench.start(task)) == (409, "autonomy_above_limit")
    assert bench.count() == before
    refused = [d for a, d, who in bench.events(task["id"]) if a == "run.refused"]
    assert {d["code"] for d in refused} == {"autonomy_above_limit"}
    assert [d["level"] for d in refused] == ["L3", "L4"]
    bench.use(Fixed(real, autonomy="L2", ceiling="L1"))
    item = bench.started(task)
    assert item["autonomy"] == {
        "requested": "L2", "effective": "L1", "meaning_ar": MEANING["L1"]}  # fmt: skip
    assert bench.finish(item)["status"] == "succeeded"
    assert bench.outputs(item)[1]["autonomy"] == "L1"
    started = [d for a, d, _ in bench.events(item["id"]) if a == "run.started"]
    assert started[0]["autonomy_effective"] == "L1"


def test_a_finished_run_does_not_change(bench):
    """المعيار 3: لا بالواجهة ولا بالعامل."""
    task = bench.assigned(bench.build())
    request = str(uuid.uuid4())
    item = bench.started(task, request_id=request)
    done = bench.finish(item)
    assert done["status"] == "succeeded" and done["finished_at"]
    assert bench.started(task, request_id=request) == done  # الطلب نفسه يعيد المنتهي ولا يبدأ آخر
    again = bench.started(task)  # تشغيل جديد لا يمس القديم
    assert again["id"] != item["id"]
    assert bench.finish(again)["status"] == "succeeded" and bench.read(item) == done


# --- الحالتان المطلوبتان ---


def test_two_simultaneous_start_clicks_make_one_run(bench):
    task = bench.assigned(bench.build())
    barrier, answers = threading.Barrier(2), []

    def click():
        barrier.wait()
        answers.append(bench.start(task))

    threads = [threading.Thread(target=click) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(a.status_code for a in answers) == [201, 409]
    [lost] = [a for a in answers if a.status_code == 409]
    assert code(lost) == (409, "run_active")
    assert bench.count()[1:] == (1, 1)


def test_a_repeated_request_returns_the_same_run(bench):
    task, request = bench.assigned(bench.build()), str(uuid.uuid4())
    first = bench.started(task, request_id=request)
    assert bench.started(task, request_id=request) == first and bench.count()[1:] == (1, 1)
    reused = bench.start(task, request_id=request, autonomy="L1")
    assert code(reused) == (409, "request_reused")
    other = bench.start(task, request_id=request, member="another_member")
    assert code(other) == (409, "request_reused")
    assert code(bench.start(task)) == (409, "run_active")


# --- النسخ المثبتة ---


def test_run_step_and_snapshot_match_their_contracts(bench):
    item = bench.started(bench.assigned(bench.build()))
    done = bench.finish(item)
    for found in (item, done):
        validate("run", found)
        for step in found["steps"]:
            validate("run-step", step)
            assert step["snapshot_id"] == found["snapshot"]["id"]  # النسخة مع كل نتيجة
    assert [s["status"] for s in item["steps"]] == ["pending", "pending"]
    first, second = done["steps"]
    assert [r["type"] for r in first["inputs"]] == ["task"] and second["attempt"] == 1
    assert second["inputs"] == first["outputs"] and first["outputs"][0]["type"] == "work_step"
    assert [r["type"] for r in second["outputs"]] == ["draft", "work_step"]
    shape = load_schema("run")["$defs"]["snapshot_document"]
    assert set(shape["required"]) == set(PARTS)
    document = stored(bench, item)
    jsonschema.Draft202012Validator(shape).validate(document)
    assert document["prompts"][0]["text"] == PROMPT
    assert document["models"][0]["chain"] and document["engines"]
    written = bench.outputs(item)[1]
    assert written["prompt"] == PROMPT and written["before"]["by"] == document["charter"]["goal_ar"]


def stored(bench, item):
    from app.work import store

    with bench.db.app_scope(bench.org.id) as conn:
        return store.snapshot(conn, bench.org.id, uuid.UUID(item["snapshot"]["id"]))[1]


def test_a_skill_changed_during_work_does_not_reach_the_run(bench):
    task = bench.assigned(bench.build())
    item = bench.started(task)
    assert bench.step() == "succeeded"
    changed = item["snapshot"]["skills"][0]
    catalog = SkillCatalog.load()
    docs = [dict(s.document) | ({"version": "9.9.9"} if s.id == changed["id"] else {})
            for s in catalog.values()]  # fmt: skip
    changed_catalog = SkillCatalog([SkillManifest.from_document(d) for d in docs])
    registry = AgentRegistry(
        changed_catalog, bench.studio.registry._caps, LoaderSettings.from_defaults()
    )
    bench.use(StudioAgents(registry, lambda: load_routing("test")))
    done = bench.finish(item)
    assert done["status"] == "succeeded" and done["snapshot"] == item["snapshot"]
    assert bench.outputs(item)[1]["skills"][changed["id"]] == changed["version"] != "9.9.9"
    later = bench.started(task)
    assert "9.9.9" in {s["version"] for s in later["snapshot"]["skills"]}


def test_identical_definitions_share_one_snapshot(bench):
    one, two = (bench.started(bench.assigned(bench.build())) for _ in range(2))
    assert one["agent"]["id"] != two["agent"]["id"]
    assert one["snapshot"] == two["snapshot"] and bench.count()[0] == 1


@pytest.mark.parametrize("part", SOURCE_PARTS)
def test_a_missing_part_refuses_the_run_by_name(bench, part):
    task = bench.assigned(bench.build())
    before = bench.count()
    bench.use(Fixed(bench.agents, {part: None}))
    found = bench.start(task)
    assert code(found) == (409, "snapshot_incomplete")
    assert part in found.json()["detail"]["message"] and bench.count() == before
    assert bench.events(task["id"])[-1][1]["code"] == "snapshot_incomplete"


def test_a_model_without_a_route_is_a_missing_part(bench):
    task = bench.assigned(bench.build())

    def broken():
        raise RoutingConfigError("x")

    bench.use(StudioAgents(bench.studio.registry, broken))
    found = bench.start(task)
    assert code(found) == (409, "snapshot_incomplete")
    assert "models" in found.json()["detail"]["message"]


def test_texts_are_encrypted_and_absent_from_audit(bench):
    mark = f"علامة {uuid.uuid4()}"
    bench.pipelines.register(sample("marked", second=lambda ctx: StepResult(data={"t": mark})))
    task = bench.assigned(bench.build(f"متابعة أدلة المعيار الأول {mark}"))
    item = bench.finish(bench.started(task, pipeline="marked"))
    assert item["status"] == "succeeded" and mark not in json.dumps(item, ensure_ascii=False)
    raw = bench.rows("SELECT s::text FROM work.agent_snapshots s UNION ALL SELECT r::text FROM"
                     " work.runs r UNION ALL SELECT s::text FROM work.steps s")  # fmt: skip
    blobs = b"".join(bytes(r[0]) for r in bench.rows(
        "SELECT document_enc FROM work.agent_snapshots UNION ALL"
        " SELECT output_enc FROM work.steps WHERE output_enc IS NOT NULL"))  # fmt: skip
    assert mark not in str(raw) and mark.encode() not in blobs
    assert mark not in str(bench.events(task["id"], item["id"]))
    assert mark in str(stored(bench, item)) and mark in str(bench.outputs(item))


# --- الوكيل المنشور ---


@pytest.fixture
def deployed(bench):
    """وكيل نشره المصنع باعتماداته، ومعرّف مسودته."""
    from types import SimpleNamespace

    reviewer = subject(bench.org, bench.supervisor, Role.REVIEWER)
    cast = SimpleNamespace(studio=bench.studio, designer=bench.designer, admin=bench.org.admin(),
                           org=bench.org, supervisor=reviewer)  # fmt: skip
    build = accepted(bench.db, cast, bench.build())
    view = run(bench.db, bench.studio.deploy, cast.admin, build)
    return uuid.UUID(view["members"][0]["agent_id"]), build


def test_a_published_agent_runs_by_its_id_or_by_its_build(bench, deployed):
    agent, build = deployed
    by_agent, by_build = (bench.started(bench.assigned(i)) for i in (agent, build))
    assert by_agent["agent"] == by_build["agent"]
    assert (by_agent["agent"]["kind"], by_agent["agent"]["id"]) == ("registered", str(agent))
    assert by_agent["snapshot"] == by_build["snapshot"] and by_agent["agent"]["revision"] == 1
    assert bench.finish(by_agent)["status"] == "succeeded"


def test_a_suspended_agent_neither_starts_nor_continues(bench, deployed):
    agent, _ = deployed
    item = bench.started(bench.assigned(agent))
    assert bench.step() == "succeeded"
    run(bench.db, bench.studio.registry.suspend, bench.org.admin(), agent)
    done = bench.finish(item)
    assert (done["status"], done["reason"]) == ("failed", "agent_suspended")
    assert [s["status"] for s in done["steps"]] == ["succeeded", "pending"]
    task = bench.assigned(agent)
    assert code(bench.start(task)) == (409, "agent_suspended")
    assert bench.events(task["id"])[-1][1]["code"] == "agent_suspended"


def test_an_agent_with_no_charter_or_no_record_is_refused(bench):
    from tests.agent_helpers import agent_template

    with bench.db.app_conn() as conn:
        template = agent_template(bench.org.admin_id) | known(bench)
        plain = bench.studio.registry.register(conn, bench.org.admin(), template)
    assert code(bench.start(bench.assigned(plain.id))) == (409, "snapshot_incomplete")
    assert code(bench.start(bench.assigned(uuid.uuid4()))) == (409, "unknown_agent")
    task = bench.assigned(bench.build())
    assert code(bench.start(task, member="nobody")) == (409, "unknown_member")


def known(bench):
    """مهارات فريق مقبول في الكتالوج الحقيقي."""
    build = bench.build()
    body = bench.rows("SELECT body FROM studio.builds WHERE id = %s", build)[0][0]
    [member] = body["members"]
    return {n: member[n] for n in ("skills", "pack", "lens")}


# --- الصلاحية قبل كل خطوة ---


def _disable(bench, user, task):
    with bench.db.owner_conn() as conn:
        conn.execute("UPDATE identity.users SET status = 'disabled' WHERE id = %s", (user,))


def _leave(bench, user, task):
    out = bench.call(bench.owner, "DELETE", f"/projects/{task['project_id']}/members/{user}")
    assert out.status_code == 204


def _demote(bench, user, task):
    with bench.db.owner_conn() as conn:
        conn.execute("UPDATE identity.role_assignments SET role = 'reviewer' WHERE user_id = %s",
                     (user,))  # fmt: skip


def _close(bench, user, task):
    assert bench.move(bench.owner, task, "cancelled").status_code == 200


@pytest.mark.parametrize(("change", "reason"), [
    (_disable, "account_inactive"), (_leave, "membership_lost"), (_demote, "role_lost"),
    (_close, "task_closed")])  # fmt: skip
def test_losing_the_right_stops_the_next_step(bench, change, reason):
    """يعمل التشغيل بصلاحية من بدأه: زوالها يوقف الخطوة التالية ولا يمس ما تم."""
    starter = _member(bench.db, bench.org, Grant(Role.CRITERION_OWNER))[0]
    project = bench.project(bench.owner)
    assert bench.join(bench.owner, project, starter, "owner").status_code == 200
    task = bench.assigned(bench.build(), project=project)
    found = bench.start(task, who=starter)
    assert found.status_code == 201, found.text
    assert bench.step() == "succeeded"
    change(bench, starter, task)
    done = bench.finish(found.json())
    assert (done["status"], done["reason"]) == ("failed", reason)
    assert [s["status"] for s in done["steps"]] == ["succeeded", "pending"]
    [last] = [d for a, d, _ in bench.events(done["id"]) if a == "run.finished"]
    assert last == {"task_id": task["id"], "status": "failed", "reason": reason,
                    "started_by": str(starter)}  # fmt: skip


def test_an_expired_licence_holds_the_run_until_it_is_renewed(bench):
    item = bench.started(bench.assigned(bench.build()))
    assert bench.step() == "succeeded"
    bench.licences.state = LicenseState.EXPIRED
    assert bench.step() == "deferred" and bench.read(item)["status"] == "running"
    bench.licences.state = LicenseState.ACTIVE
    assert bench.step(ahead=86400) == "succeeded" and bench.read(item)["status"] == "succeeded"


def test_an_undecided_policy_postpones_the_step_and_fails_nothing(bench, monkeypatch):
    from app.policy.api import FAILURE_REASONS, Decision
    from app.work import steps

    item = bench.started(bench.assigned(bench.build()))
    down = Decision(False, next(iter(FAILURE_REASONS.values())))
    with monkeypatch.context() as patched:
        patched.setattr(steps, "authorize", lambda *a, **k: down)
        assert bench.step() == "retry"
    assert bench.read(item)["status"] == "running"
    assert bench.step(ahead=86400) == "succeeded"


# --- الفشل ---


def test_a_step_fails_by_its_code_and_its_writes_are_undone(bench):
    def fails(ctx):
        ctx.conn.execute("UPDATE work.tasks SET owner_id = owner_id WHERE id = %s", (ctx.task_id,))
        raise StepFailed("source_unreadable")

    def revision():
        return bench.rows("SELECT revision FROM work.projects WHERE id = %s",
                          uuid.UUID(task["project_id"]))  # fmt: skip

    bench.pipelines.register(sample("fails", first=fails))
    task = bench.assigned(bench.build())
    item = bench.started(task, pipeline="fails")
    before = revision()
    done = bench.finish(item)
    assert (done["status"], done["reason"]) == ("failed", "source_unreadable")
    assert [s["reason"] for s in done["steps"]] == ["source_unreadable", None]
    assert revision() == before
    validate("run-step", done["steps"][0])
    assert bench.started(task)["status"] == "running"  # الفاشل لا يمنع تشغيلاً جديداً


def test_a_step_that_dies_closes_the_run_without_its_text(bench):
    calls = []

    def crashes(ctx):
        calls.append(ctx.attempt)
        raise RuntimeError(PRIVATE)

    bench.pipelines.register(sample("dies", first=crashes))
    task = bench.assigned(bench.build())
    item = bench.started(task, pipeline="dies")
    outcomes = [bench.step(ahead=86400 * (n + 1)) for n in range(20)]
    seen = [o for o in outcomes if o is not None]
    assert seen[-1] == "dead" and set(seen[:-1]) == {"retry"} and calls == list(
        range(1, len(seen) + 1))  # fmt: skip
    done = bench.read(item)
    assert (done["status"], done["reason"]) == ("failed", "step_error")
    assert done["steps"][0]["reason"] == "step_error"
    validate("run-step", done["steps"][0])
    everything = bench.rows("SELECT r::text FROM work.runs r UNION ALL SELECT s::text FROM"
                            " work.steps s UNION ALL SELECT e::text FROM audit.events e"
                            " UNION ALL SELECT last_error FROM audit.jobs")  # fmt: skip
    assert PRIVATE not in str(everything)


def test_a_pipeline_changed_under_its_version_stops_the_run(bench):
    item = bench.started(bench.assigned(bench.build()))
    bench.pipelines = Pipelines()
    bench.pipelines.register(
        Pipeline("sample", "1.0.0", (Step("read", "deterministic", read, needs="L0"),))
    )
    bench.use(bench.agents)
    done = bench.finish(item)
    assert (done["status"], done["reason"]) == ("failed", "pipeline_changed")


def test_a_repeated_job_changes_nothing(bench):
    from app.work import steps

    item = bench.started(bench.assigned(bench.build()))
    run_id, first = uuid.UUID(item["id"]), uuid.UUID(item["steps"][0]["id"])
    done = None
    for at in ("running", "finished"):
        bench.step() if at == "running" else (done := bench.finish(item))
        with bench.db.app_scope(bench.org.id) as conn:
            steps.enqueue(conn, bench.org.id, run_id, first, clock())
            steps.enqueue(conn, bench.org.id, uuid.uuid4(), first, clock())
    assert bench.finish(item) == done and done["status"] == "succeeded"


def test_an_unconfigured_worker_keeps_the_run(bench):
    item = bench.started(bench.assigned(bench.build()))
    configure(None)
    assert bench.step() == "retry" and bench.read(item)["status"] == "running"


# --- من يبدأ ومن يرى ---


def test_members_read_a_run_and_only_an_owner_with_the_role_starts_it(bench):
    task = bench.assigned(bench.build())
    stranger, member = bench.user(), bench.user(Role.REVIEWER)
    assert code(bench.start(task, who=stranger)) == (404, "unknown_task")
    assert bench.join(bench.owner, {"id": task["project_id"]}, member).status_code == 200
    assert bench.start(task, who=member, role=Role.REVIEWER).status_code == 403
    item = bench.started(task)
    assert bench.call(member, "GET", f"/runs/{item['id']}", role=Role.REVIEWER).json() == item
    for path in (f"/runs/{item['id']}", f"/runs/{uuid.uuid4()}"):
        assert code(bench.call(stranger, "GET", path)) == (404, "unknown_run")


def test_a_draft_is_run_by_who_may_read_it(bench):
    from app.work.snapshots import AgentRefused

    build = bench.build()
    reader = subject(bench.org, bench.owner, Role.EVIDENCE_CONTRIBUTOR)
    with bench.db.app_scope(bench.org.id) as conn, pytest.raises(AgentRefused) as refused:
        bench.agents.capture(conn, reader, build, None, ())
    assert refused.value.code == "draft_not_readable"


def test_a_task_runs_when_an_agent_is_assigned(bench):
    project = bench.project(bench.owner)
    human = bench.task(bench.owner, project)
    assert bench.move(bench.owner, human, "assigned").status_code == 200
    waiting = bench.task(bench.owner, project,
                         executor={"kind": "agent", "agent_id": str(uuid.uuid4())})  # fmt: skip
    for task in (human, waiting):
        assert code(bench.start(task)) == (409, "task_not_runnable")
    task = bench.assigned(bench.build())
    assert code(bench.start(task, pipeline="nothing")) == (422, "unknown_pipeline")


def test_runs_wait_for_their_contracts(bench, without_run_contracts):
    task = bench.assigned(uuid.uuid4())
    assert code(bench.start(task)) == (409, "contract_pending")
    found = bench.call(bench.owner, "GET", f"/runs/{uuid.uuid4()}")
    assert code(found) == (409, "contract_pending")


def test_a_run_starts_in_under_a_second(bench):
    build = bench.build()
    tasks, spent = [bench.assigned(build) for _ in range(5)], []
    for task in tasks:
        began = time.perf_counter()
        bench.started(task)
        spent.append(time.perf_counter() - began)
    assert sorted(spent)[2] < 1, spent


def test_a_draft_whose_supervisor_left_is_refused(bench):
    """فحوص التسجيل نفسها: لا وكيل بلا مشرف نشط، ولو مسودة."""
    task = bench.assigned(bench.build())
    _disable(bench, bench.supervisor, task)
    assert code(bench.start(task)) == (409, "supervisor_inactive")
    assert bench.count()[1:] == (0, 0)


def test_run_steps_are_jobs_of_the_main_queue(bench):
    """قد تستدعي الخطوة نموذجاً، فعاملها عامل النماذج لا عامل المجلدات (T-410)."""
    bench.started(bench.assigned(bench.build()))
    assert bench.rows("SELECT job_type, queue FROM audit.jobs") == [("work.run_step", "main")]

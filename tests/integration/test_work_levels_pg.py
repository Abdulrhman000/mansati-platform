# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-435 على PostgreSQL حقيقي: المستوى يغيّر ما يفعله التشغيل، وسقوطه يوقفه قبل الخطوة التالية.

الوكيل منشور من المصنع، ومستواه محسوب بالمحمّل نفسه. والمخترع اثنان: المسار، وسقف المهارات ``L4`` في
الكتالوج (لا مهارة فوق ``L1`` اليوم). ومستوى الوكيل يُكتب في صفه مكان بوابة النضج، بتعطيل حارسها."""

import json
import uuid
from types import SimpleNamespace

import pytest
from psycopg.errors import CheckViolation

from app.agents.api import AgentRegistry, LoaderSettings, SkillCatalog, SkillManifest
from app.model_gateway.api import load_routing
from app.policy.api import Role
from app.shared.contracts import validate
from app.studio.api import StudioAgents
from app.work import levels, steps
from app.work.api import Block, Pipeline, Step, StepResult, configure, write_artifact
from tests.integration.test_studio_pg import accepted, run, subject
from tests.integration.test_work_api_pg import code
from tests.integration.test_work_runs_pg import Fixed, clock, read, sample
from tests.proposed_contracts import (  # noqa: F401
    artifact_contracts,
    control_contracts,
    level_contracts,
    run_contracts,
    without_level_contracts,
    work_contracts,
)
from tests.work_control_helpers import ControlBench, Held, asks

SOURCE = {"type": "file_segment", "id": str(uuid.uuid4()), "sha256": "a" * 64, "place": "صفحة 3"}
FACTS, PROPOSAL = {"found": 3, "missing": 1}, "أضف محضر الاعتماد إلى البند 1.2"


def facts(ctx):
    return StepResult(data=FACTS)


def propose(ctx):
    """ناتج نموذج يدّعي لنفسه مستوى أعلى: لا يقرؤه أحد."""
    return StepResult(data={"proposal": PROPOSAL, "autonomy": "L2", "basis": ctx.previous})


def prepare(ctx):
    content = {"subject": "البند 1.1", "text": "الإجراء موثق", "status": "met", "basis": "source",
               "sources": [SOURCE], "numbers": []}  # fmt: skip
    gap = {"subject": "البند 1.2", "text": ctx.previous["proposal"], "numbers": []}
    blocks = [Block("met", "finding", content), Block("missing", "gap", gap)]
    return StepResult(outputs=(write_artifact(ctx, "review", "مراجعة المعيار", blocks),))


class LevelBench(ControlBench):
    """وكيل منشور يُكتب مستواه في صفه."""

    lapsed = None

    def deploy(self):
        docs = [dict(s.document) | {"autonomy_max": "L4"} for s in SkillCatalog.load().values()]
        catalog = SkillCatalog([SkillManifest.from_document(d) for d in docs])
        caps = self.studio.registry._caps
        registry = AgentRegistry(catalog, caps, LoaderSettings.from_defaults())
        cast = SimpleNamespace(studio=self.studio, designer=self.designer, admin=self.org.admin(),
                               org=self.org, supervisor=subject(self.org, self.supervisor,
                                                                Role.REVIEWER))  # fmt: skip
        view = run(self.db, self.studio.deploy, cast.admin, accepted(self.db, cast, self.build()))
        self.agent = uuid.UUID(view["members"][0]["agent_id"])
        self.agents = StudioAgents(registry, lambda: load_routing("test"),
                                   lapse=lambda conn, agent: self.lapsed)  # fmt: skip
        self.use(Fixed(self.agents))

    def level(self, value):
        with self.db.owner_conn() as conn, conn.transaction():
            put_level(conn, self.agent, value)

    def review(self, name="review", first=facts, second=propose, third=prepare, **body):
        """المسار المخترع: يعرض، ثم يقترح، ثم يجهز المخرج."""
        if self.pipelines.latest(name) is None:
            self.pipelines.register(Pipeline(name, "1.0.0", (
                Step("facts", "deterministic", first, needs="L0"),
                Step("propose", "model", second, needs="L1", prompt="اقترح", task_type=
                     "draft_subcriterion"),
                Step("prepare", "deterministic", third, needs="L2"))))  # fmt: skip
        return self.started(self.assigned(self.agent), pipeline=name, **body)


def put_level(conn, agent, value):
    """بتعطيل حارس بوابة النضج في هذه المعاملة: القاعدة ترفض تغيير المستوى من غيرها."""
    conn.execute("SET LOCAL session_replication_role = replica")
    mandate = str(uuid.uuid4()) if value == "L3" else None
    conn.execute("UPDATE agents.agent_definitions SET maturity_level = %s, autonomy_level = %s,"
                 " autonomy_mandate_ref = %s WHERE id = %s",
                 (value, value, mandate, agent))  # fmt: skip


@pytest.fixture
def bench(database, tmp_path, level_contracts):
    made = LevelBench(database, tmp_path)
    made.deploy()
    yield made
    configure(None)
    with database.owner_conn() as conn:  # لا مهمة باقية لعامل ملف آخر
        conn.execute("DELETE FROM audit.jobs WHERE tenant_id = %s", (made.org.id,))


# --- القبول ---


def test_the_same_task_at_three_levels_gives_three_results(bench):
    """المعيار 1: حقائق معروضة، ثم اقتراح، ثم مخرج كامل ينتظر الاعتماد."""
    seen = {}
    for level in levels.LEVELS:
        bench.level(level)
        item = bench.finish(bench.review())
        validate("run", item)
        [validate("run-step", s) for s in item["steps"]]
        assert (item["status"], item["autonomy"]) == ("succeeded", {
            "requested": level, "effective": level,
            "meaning_ar": levels.MEANING[level]})  # fmt: skip
        seen[level] = item, bench.outputs(item)
        print("RUN", json.dumps({
            "level": level, "steps": [(s["name"], s["needs"], s["status"], s["reason"])
                                      for s in item["steps"]],
            "outputs": [[o["type"] for o in s["outputs"]] for s in item["steps"]]}))  # fmt: skip
    statuses = {k: [s["status"] for s in item["steps"]] for k, (item, _) in seen.items()}
    assert statuses == {"L0": ["succeeded", "skipped", "skipped"],
                        "L1": ["succeeded", "succeeded", "skipped"],
                        "L2": ["succeeded", "succeeded", "succeeded"]}  # fmt: skip
    assert seen["L0"][1] == [FACTS, None, None]
    assert seen["L1"][1][1]["proposal"] == PROPOSAL and seen["L1"][1][2] is None
    for level in ("L0", "L1"):
        left = seen[level][0]["steps"][-1]
        assert left["reason"] == "above_level" and left["finished_at"]
        assert (left["attempt"], left["started_at"], left["outputs"]) == (None, None, [])
    # المخرج واحد، من تشغيل L2 وحده، وهو مسودة لا أثر لها قبل اعتماد إنسان
    [(artifact, status, by)] = bench.rows(
        "SELECT v.artifact_id, v.status, s.run_id FROM work.artifact_versions v"
        " JOIN work.steps s ON s.id = v.step_id")  # fmt: skip
    assert (status, str(by)) == ("draft", seen["L2"][0]["id"])
    view = bench.ok(bench.owner, "GET", f"/artifacts/{artifact}")
    assert [b["type"] for b in view["blocks"]] == ["finding", "gap"]
    assert view["version"]["status"] == "draft"


def test_a_level_lowered_during_work_stops_before_the_next_step(bench):
    """المعيار 2: يؤثر خلال خطوة، وما تم باقٍ."""
    bench.level("L2")
    item = bench.review()
    assert bench.step() == "succeeded"
    bench.level("L1")
    assert bench.step() == "succeeded"  # المهمة تنتهي، والخطوة لم تعمل
    assert bench.statuses(item) == (
        "failed", "autonomy_lowered", ["succeeded", "pending", "pending"])  # fmt: skip
    ended = [d for a, d, _ in bench.events(item["id"]) if a == "run.finished"]
    assert ended[0]["reason"] == "autonomy_lowered" and bench.step() is None


def test_a_raised_level_never_widens_a_run(bench):
    bench.level("L1")
    item = bench.review()
    assert bench.step() == "succeeded"
    bench.level("L2")
    done = bench.finish(item)
    assert done["autonomy"]["effective"] == "L1"
    assert [s["status"] for s in done["steps"]] == ["succeeded", "succeeded", "skipped"]


def test_a_level_lowered_but_still_enough_does_not_stop_the_run(bench):
    bench.level("L2")
    item = bench.review(autonomy="L1")
    assert bench.step() == "succeeded"
    bench.level("L1")
    assert bench.finish(item)["status"] == "succeeded"


def test_nothing_but_the_gate_raises_a_level(bench):
    """حتى مالك القاعدة: لا يرتفع مستوى بتشغيل ناجح ولا بكتابة مباشرة."""
    assert bench.finish(bench.review())["status"] == "succeeded"
    query = "SELECT maturity_level, autonomy_level FROM agents.agent_definitions"
    assert bench.rows(query) == [("L0", "L0")]
    with bench.db.owner_conn() as conn, pytest.raises(CheckViolation, match="through the gate"):
        conn.execute("UPDATE agents.agent_definitions SET maturity_level = 'L1' WHERE id = %s",
                     (bench.agent,))  # fmt: skip


# --- السباق بين السحب وتثبيت الخطوة ---


@pytest.mark.parametrize("position", [0, 1, 2])
def test_a_withdrawal_while_a_step_works_lets_it_end_and_nothing_after_it(bench, position):
    """سحب ثبت بعد بدء الخطوة: الجارية تكمل، والتالية لا تبدأ. وبعد الأخيرة لا تالية."""
    bench.level("L2")
    handlers = [facts, propose, prepare]
    held = handlers[position] = Held(handlers[position])
    item = bench.review("race", *handlers)
    for _ in range(position):
        assert bench.step() == "succeeded"
    with bench.working(held):
        bench.level("L0")
    done = bench.finish(item)
    ran = ["succeeded"] * (position + 1)
    assert [s["status"] for s in done["steps"]] == ran + ["pending"] * (2 - position)
    expected = ("succeeded", None) if position == 2 else ("failed", "autonomy_lowered")
    assert (done["status"], done["reason"]) == expected and held.calls == 1


def test_a_withdrawal_that_is_not_committed_yet_neither_blocks_nor_stops_a_step(bench):
    """السحب معاملة مفتوحة والعامل يفحص: لا ينتظرها ولا يرى نصفها. وأول فحص بعد تثبيتها يوقف."""
    bench.level("L2")
    item = bench.review()
    with bench.db.owner_conn() as conn, conn.transaction():
        put_level(conn, bench.agent, "L0")
        assert bench.step() == "succeeded"
    assert bench.finish(item)["reason"] == "autonomy_lowered"
    assert bench.statuses(item)[2] == ["succeeded", "pending", "pending"]


# --- التفويض ---


@pytest.mark.parametrize("reason", ["delegation_withdrawn", "delegation_expired"])
def test_a_lapsed_delegation_stops_the_run_and_starts_none(bench, reason):
    """وكيل على L3 بتفويضه يعمل تشغيله على L2 المطلوب، ويقف حين يسقط التفويض."""
    bench.level("L3")
    assert code(bench.start(bench.assigned(bench.agent))) == (409, "autonomy_above_limit")
    item = bench.review(autonomy="L2")
    assert bench.step() == "succeeded"
    bench.lapsed = reason
    assert bench.finish(item)["reason"] == reason
    task = bench.assigned(bench.agent)
    assert code(bench.start(task, pipeline="review", autonomy="L2")) == (409, reason)
    assert bench.events(task["id"])[-1][1]["code"] == reason


def test_a_delegated_level_nobody_can_check_is_refused(bench):
    bench.level("L3")
    bench.agents.real._lapse = None
    found = bench.start(bench.assigned(bench.agent), autonomy="L2")
    assert code(found) == (409, "delegation_unknown")


def test_a_paused_run_does_not_resume_after_its_level_fell(bench):
    bench.level("L2")
    item = bench.review()
    assert bench.step() == "succeeded"
    assert bench.pressed(item, "pause")["code"] == "paused"
    bench.level("L1")
    refused = bench.press(item, "resume")
    assert code(refused) == (409, "autonomy_lowered")
    assert "مستوى الوكيل" in refused.json()["detail"]["message"]
    bench.level("L3")
    bench.lapsed = "delegation_expired"
    refused = bench.press(item, "resume")
    assert code(refused) == (409, "delegation_expired")
    assert "تفويض" in refused.json()["detail"]["message"]
    assert bench.statuses(item)[:2] == ("waiting", "paused")


def test_an_answer_does_not_carry_a_run_past_its_level(bench):
    bench.level("L1")
    item = bench.review("asking", second=asks)
    assert [bench.step(), bench.step()] == ["succeeded", "succeeded"]
    assert bench.answer(item).status_code == 200
    assert bench.finish(item)["status"] == "succeeded"
    assert bench.statuses(item)[2] == ["succeeded", "succeeded", "skipped"]


# --- ما لا يُقرأ، وما يلتف ---


def test_an_unreadable_level_refuses_or_stops(bench):
    bench.level("L2")
    task, real = bench.assigned(bench.agent), bench.agents.real
    for changes in ({"ceiling": "عالٍ"}, {"ceiling": None}, {"autonomy": "x"}):
        bench.use(Fixed(real, **changes))
        assert code(bench.start(task)) == (409, "level_unreadable")
    bench.use(Fixed(real))
    item = bench.review()
    bench.use(Fixed(real, ceiling="عالٍ"))
    assert bench.finish(item)["reason"] == "autonomy_lowered"


def test_an_agent_whose_supervisor_left_does_not_continue(bench):
    """المستوى لا يُحسب لوكيل لم تعد فحوصه تصح."""
    bench.level("L2")
    item = bench.review()
    with bench.db.owner_conn() as conn:
        conn.execute("UPDATE identity.users SET status = 'disabled' WHERE id = %s",
                     (bench.supervisor,))  # fmt: skip
    assert bench.finish(item)["reason"] == "supervisor_inactive"


def test_a_pipeline_with_nothing_for_the_level_does_not_start(bench):
    bench.level("L0")
    bench.pipelines.register(Pipeline("only", "1.0.0", (
        Step("prepare", "deterministic", prepare, needs="L2"),)))  # fmt: skip
    task, before = bench.assigned(bench.agent), bench.count()
    assert code(bench.start(task, pipeline="only")) == (409, "level_too_low")
    assert bench.count() == before


def test_a_step_that_writes_an_artifact_under_a_lower_need_fails(bench):
    """خطوة أعلنت أنها تقترح ثم كتبت مخرجاً: ترفضها القاعدة، في تشغيل L1 وفي L2."""
    bench.level("L2")
    for level in ("L1", "L2"):
        item = bench.review("sly", second=lambda ctx: prepare_from(ctx), autonomy=level)
        assert bench.finish(item)["reason"] == "artifact_level"
    assert bench.rows("SELECT count(*) FROM work.artifacts") == [(0,)]


def prepare_from(ctx):
    gap = {"subject": "البند", "text": "نقص", "numbers": []}
    return StepResult(outputs=(write_artifact(ctx, "x", "عنوان", [Block("g", "gap", gap)]),))


def test_a_job_for_a_step_above_the_level_does_not_run_it(bench):
    bench.level("L1")
    held = Held(prepare)
    item = bench.review("forged", third=held)
    with bench.db.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs WHERE tenant_id = %s", (bench.org.id,))
    with bench.db.app_scope(bench.org.id) as conn:
        steps.enqueue(conn, bench.org.id, uuid.UUID(item["id"]),
                      uuid.UUID(item["steps"][2]["id"]), clock())  # fmt: skip
    assert bench.finish(item)["reason"] == "step_above_level" and held.calls == 0


def test_a_cancel_during_the_last_allowed_step_leaves_the_rest_pending(bench):
    """المتروك بمستواه غير ما لم يُنفذ لأن إنساناً ألغى."""
    bench.level("L0")
    held = Held(facts)
    item = bench.review("cancelled", first=held)
    with bench.working(held):
        assert bench.pressed(item, "cancel")["code"] == "cancel_requested"
    assert bench.statuses(item) == ("stopped", "cancelled", ["succeeded", "pending", "pending"])


def test_a_draft_runs_at_its_starting_level_and_survives_its_members_removal(bench):
    """المسودة L0 دائماً، فعضو حُذف منها لا مستوى أدنى يهبط إليه."""
    bench.pipelines.register(sample("draft", second=read))
    build = bench.build()
    item = bench.started(bench.assigned(build), pipeline="draft")
    assert item["autonomy"]["effective"] == "L0"
    owner = subject(bench.org, bench.owner, Role.CRITERION_OWNER)
    with bench.db.app_scope(bench.org.id) as conn:
        assert bench.agents.ceiling(conn, owner, "draft", build, "gone") == "L0"
        assert bench.agents.ceiling(conn, owner, "draft", build, None) == "L0"
    done = bench.finish(item)
    assert [s["status"] for s in done["steps"]] == ["succeeded", "skipped"]


# --- قبل ضم العقد ---


def test_before_the_contract_a_run_that_would_skip_waits(bench, without_level_contracts):
    bench.level("L2")
    done = bench.finish(bench.review())
    validate("run", done)
    [validate("run-step", s) for s in done["steps"]]
    assert done["status"] == "succeeded" and "meaning_ar" not in done["autonomy"]
    bench.level("L1")
    found = bench.start(bench.assigned(bench.agent), pipeline="review")
    assert code(found) == (409, "contract_pending")

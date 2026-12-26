# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-437 على PostgreSQL حقيقي: الإيقاف وانتظار إنسان والاستئناف والإلغاء من الواجهة إلى العامل."""

import threading
import time
import uuid

import pytest

from app.audit.api import Actor, append
from app.commercial.licensing.state import LicenseState
from app.policy.api import FAILURE_REASONS, Decision, PermissionDenied, Role
from app.shared.contracts import validate
from app.work.api import PersonNeeded, Pipeline, Pipelines, RunPorts, Step, StepFailed
from tests.integration.test_studio_pg import subject
from tests.integration.test_work_api_pg import code
from tests.integration.test_work_runs_pg import _close, _demote, _disable, _leave, clock, read
from tests.proposed_contracts import (  # noqa: F401
    control_contracts,
    run_contracts,
    without_control_contracts,
    work_contracts,
)
from tests.work_control_helpers import ANSWER, QUESTION, Held, asks, bench  # noqa: F401

DAY = 86400


# --- الإيقاف ---


def test_a_pause_stops_before_the_next_step_and_resume_completes(bench):
    """المعيار 2: ما تم باقٍ، وما بعده لا يبدأ، ثم يكمل من حيث وقف."""
    item = bench.run("plain")
    assert bench.step() == "succeeded"
    said = bench.pressed(item, "pause")
    assert said["code"] == "paused" and said["run"]["stop_request"]["kind"] == "pause"
    validate("run", said["run"])
    assert bench.step() == "succeeded"  # مهمة الخطوة الثانية، ولم تنفذ شيئاً
    assert bench.statuses(item) == ("waiting", "paused", ["succeeded", "pending"])
    assert bench.live_jobs() == []
    said = bench.pressed(item, "resume")
    assert said["code"] == "resumed" and said["run"]["stop_request"] is None
    before = said["run"]["steps"][0]
    done = bench.finish(item)
    assert done["status"] == "succeeded" and done["steps"][0] == before
    assert bench.names(item) == ["run.started", "run.paused", "run.resumed", "run.finished"]


def test_a_pause_during_a_step_is_confirmed_at_once_and_nothing_starts_after(bench):
    held = Held()
    item = bench.run("held", first=held)
    with bench.working(held) as outcome:
        began = time.perf_counter()
        said = bench.pressed(item, "pause")
        spent = time.perf_counter() - began
        assert said["code"] == "pause_requested" and said["run"]["status"] == "running"
        validate("run", said["run"])
        assert bench.pressed(item, "pause")["run"] == said["run"]  # الضغطة الثانية لا تغير شيئاً
        assert code(bench.press(item, "resume")) == (409, "pause_pending")
        assert spent < 5 and outcome == []
    assert outcome == ["succeeded"]
    assert bench.statuses(item) == ("waiting", "paused", ["succeeded", "pending"])
    assert bench.live_jobs() == []
    [paused] = [d for a, d, _ in bench.events(item["id"]) if a == "run.paused"]
    assert paused["requested_by"] == str(bench.owner)


def test_a_pause_does_not_wait_for_a_step_that_holds_the_audit_chain(bench):
    """خطوة دققت ثم أطالت تقفل سلسلة تدقيق الجهة، والطلب يُكتب بلا حدث فلا ينتظرها."""
    held = Held()

    def audits(ctx):
        append(ctx.conn, tenant_id=bench.org.id, actor=Actor(type="system", id="work.runs"),
               action="run.paused", resource_type="step")  # fmt: skip
        return held(ctx)

    item = bench.run("chain", first=audits)
    with bench.working(held) as outcome:
        assert bench.pressed(item, "pause")["code"] == "pause_requested" and outcome == []
    assert outcome == ["succeeded"] and bench.read(item)["reason"] == "paused"


def test_a_pause_during_the_last_step_leaves_a_finished_run(bench):
    held = Held()
    item = bench.run("last", second=held)
    bench.step()
    with bench.working(held):
        bench.pressed(item, "pause")
    done = bench.read(item)
    assert done["status"] == "succeeded" and done["stop_request"]["kind"] == "pause"
    for verb in ("pause", "resume", "cancel"):
        assert code(bench.press(item, verb)) == (409, "run_finished")


def test_a_quick_pause_and_resume_leave_one_working_job(bench):
    """المهمة القديمة باقية في الطابور بدور سابق، فلا تنفذ الخطوة مرة ثانية."""
    held = Held()
    item = bench.run("quick", first=held)
    held.release.set()
    for _ in range(3):
        bench.pressed(item, "pause")
        bench.pressed(item, "resume")
    assert code(bench.press(item, "resume")) == (409, "run_not_paused")
    assert len(bench.live_jobs()) == 4
    assert bench.finish(item)["status"] == "succeeded" and held.calls == 1


def test_a_request_whose_step_died_is_kept_by_the_next_worker(bench):
    """العامل مات بعد الطلب: الخطوة تراجعت، والمحاولة التالية تقف بدل أن تعيدها."""
    held = Held(then=lambda ctx: 1 / 0)
    item = bench.run("dying", first=held)
    with bench.working(held) as outcome:
        bench.pressed(item, "pause")
    assert outcome == ["retry"] and bench.read(item)["status"] == "running"
    assert bench.step(ahead=DAY) == "succeeded" and held.calls == 1
    assert bench.statuses(item) == ("waiting", "paused", ["pending", "pending"])


def test_a_second_press_ends_a_request_whose_step_died(bench):
    """بلا انتظار العامل: الخطوة لا تعمل، فينفذ الطلب نفسه."""
    held = Held(then=lambda ctx: 1 / 0)
    item = bench.run("again", first=held)
    with bench.working(held):
        bench.pressed(item, "cancel")
    said = bench.pressed(item, "pause")  # الإلغاء يعلو على الإيقاف
    assert said["code"] == "cancelled" and said["run"]["status"] == "stopped"


# --- الإلغاء ---


def test_a_cancel_keeps_what_finished_and_says_so(bench):
    item = bench.run("cancelled")
    bench.step()
    before = bench.read(item)["steps"][0]
    said = bench.pressed(item, "cancel")
    assert said["code"] == "cancelled"
    assert "لا يتراجع" in said["message"] and "(1)" in said["message"]
    validate("run", said["run"])
    assert bench.pressed(item, "cancel") == said
    assert bench.step() == "succeeded" and bench.step() is None
    assert bench.statuses(item) == ("stopped", "cancelled", ["succeeded", "pending"])
    assert bench.read(item)["steps"][0] == before
    assert code(bench.press(item, "resume")) == (409, "run_finished")
    last = bench.events(item["id"])[-1]
    assert last[0] == "run.finished" and last[2] == str(bench.owner)
    assert last[1] == {"task_id": item["task_id"], "status": "stopped", "reason": "cancelled",
                       "started_by": str(bench.owner),
                       "requested_by": str(bench.owner)}  # fmt: skip
    again = bench.started({"id": item["task_id"]}, pipeline="cancelled")  # الملغى لا يمنع تشغيلاً
    assert again["id"] != item["id"]


@pytest.mark.parametrize("position", [0, 1])
def test_a_cancel_during_a_step_lets_it_finish_then_ends_the_run(bench, position):
    held = Held()
    item = bench.run(f"cancel{position}", **{("first", "second")[position]: held})
    [bench.step() for _ in range(position)]
    with bench.working(held):
        bench.pressed(item, "pause")
        assert bench.pressed(item, "cancel")["code"] == "cancel_requested"
        assert bench.pressed(item, "pause")["code"] == "cancel_requested"  # لا رجوع عن الإلغاء
    status, reason, steps = bench.statuses(item)
    assert (status, reason) == ("stopped", "cancelled")
    assert steps == ["succeeded"] * (position + 1) + ["pending"] * (1 - position)


# --- متاح دائماً ---


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.INVALID, None])
@pytest.mark.parametrize("verb", ["pause", "cancel"])
def test_stopping_works_without_a_licence_and_resuming_does_not(bench, state, verb):
    item = bench.run("licence")
    bench.app.state.licensing.state = state
    assert bench.press(item, verb).json()["code"] in ("paused", "cancelled")
    if verb == "pause":
        assert bench.press(item, "resume").status_code == 403
    bench.app.state.licensing.state = LicenseState.ACTIVE
    assert bench.read(item)["status"] == ("waiting" if verb == "pause" else "stopped")


def test_an_undecided_policy_refuses_the_pause_by_name_and_starts_no_step(bench, monkeypatch):
    """فشل مغلق كإيقاف الوكيل (Q-220)، والخطوة التالية لا تبدأ لأن قرارها متعذر أيضاً."""
    from app.audit.jobs import licence
    from app.work import service

    item = bench.run("undecided")
    down = Decision(False, next(iter(FAILURE_REASONS.values())))
    with monkeypatch.context() as patched:
        patched.setattr(service, "authorize", lambda *a, **k: down)
        patched.setattr(licence, "authorize", lambda *a, **k: down)
        for verb in ("pause", "cancel", "resume"):
            assert code(bench.press(item, verb)) == (503, "decision_unavailable")
        assert bench.step() == "deferred"
    assert bench.statuses(item) == ("running", None, ["pending", "pending"])
    assert bench.pressed(item, "pause")["code"] == "paused"


# --- من يوقف ومن يستأنف ---


def test_the_starter_and_the_owners_control_a_run_and_a_member_does_not(bench):
    project = bench.project(bench.owner)
    starter, member, reviewer = bench.user(), bench.user(), bench.user(Role.REVIEWER)
    for user, role in ((starter, "owner"), (member, "member"), (reviewer, "owner")):
        assert bench.join(bench.owner, project, user, role).status_code == 200
    bench.pipelines.register(
        Pipeline("who", "1.0.0", (Step("read", "deterministic", read, needs="L0"),))
    )
    task = bench.assigned(bench.build(), project=project)
    item = bench.start(task, who=starter, pipeline="who").json()
    assert bench.join(bench.owner, project, starter, "member").status_code == 200
    assert bench.read(item, who=starter)["id"] == item["id"]
    for verb in ("pause", "cancel", "resume"):
        assert bench.press(item, verb, who=member).status_code == 403
        assert code(bench.press(item, verb, who=bench.user())) == (404, "unknown_run")
    # من بدأه ثم فقد ملكية المشروع يوقفه، ولا يعود به لأن الخطوة نفسها سترفض.
    assert bench.pressed(item, "pause", who=starter)["code"] == "paused"
    assert code(bench.press(item, "resume", who=starter)) == (409, "role_lost")
    assert bench.press(item, "resume", who=reviewer, role=Role.REVIEWER).status_code == 403
    assert bench.pressed(item, "cancel", who=reviewer, role=Role.REVIEWER)["code"] == "cancelled"


@pytest.mark.parametrize(("change", "reason"), [
    (_disable, "account_inactive"), (_leave, "membership_lost"), (_demote, "role_lost"),
    (_close, "task_closed")])  # fmt: skip
def test_resume_checks_the_right_of_the_starter_as_a_step_does(bench, change, reason):
    project = bench.project(bench.owner)
    starter = bench.user()
    assert bench.join(bench.owner, project, starter, "owner").status_code == 200
    bench.pipelines.register(
        Pipeline("rights", "1.0.0", (Step("read", "deterministic", read, needs="L0"),))
    )
    task = bench.assigned(bench.build(), project=project)
    item = bench.start(task, who=starter, pipeline="rights").json()
    bench.pressed(item, "pause")
    change(bench, starter, task)
    before = bench.read(item)
    assert code(bench.press(item, "resume")) == (409, reason)
    assert bench.read(item) == before and before["status"] == "waiting"
    assert bench.events(item["id"])[-1][:2] == ("run.refused", {"code": reason, "level": None})


def test_resume_refuses_a_changed_pipeline_and_a_cancel_still_works(bench):
    item = bench.run("sample2")
    bench.step()
    bench.pressed(item, "pause")
    bench.pipelines = Pipelines()
    bench.pipelines.register(
        Pipeline("sample2", "1.0.0", (Step("read", "deterministic", read, needs="L0"),))
    )
    bench.use(bench.agents)
    found = bench.press(item, "resume")
    assert code(found) == (409, "pipeline_changed") and "ألغه" in found.json()["detail"]["message"]
    assert bench.pressed(item, "cancel")["code"] == "cancelled"


# --- انتظار إنسان ---


def test_a_step_asks_and_the_answer_resumes_it_once(bench):
    item = bench.run("asks", second=asks)
    assert [bench.step(), bench.step()] == ["succeeded", "succeeded"]
    waiting = bench.read(item)
    validate("run", waiting)
    assert bench.statuses(item) == ("waiting", "person", ["succeeded", "pending"])
    [wait] = waiting["waits"]
    assert (wait["question"], wait["answer"], wait["for_user"]) == (QUESTION, None, None)
    assert wait["step_id"] == waiting["steps"][1]["id"]
    # لا حجز ولا معاملة: الباقي في الطابور تذكير بموعده وحده.
    assert bench.live_jobs() == [("work.wait_reminder", "queued")]
    assert bench.rows("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                      " AND state LIKE 'idle in transaction%%'") == [(0,)]  # fmt: skip
    assert code(bench.press(item, "resume")) == (409, "answer_needed")
    found = bench.answer(item).json()
    assert found["code"] == "answered" and found["run"]["status"] == "running"
    assert code(bench.answer(item, "جواب آخر")) == (409, "already_answered")
    done = bench.finish(item)
    validate("run", done)
    assert done["status"] == "succeeded" and bench.outputs(item)[1] == {"answer": ANSWER}
    [wait] = done["waits"]
    assert (wait["answer"], wait["answered_by"]) == (ANSWER, str(bench.owner))
    assert bench.names(item) == ["run.started", "run.wait_opened", "run.wait_answered",
                                 "run.finished"]  # fmt: skip


def test_two_simultaneous_answers_give_one(bench):
    item = bench.run("race", first=asks)
    bench.step()
    wait, barrier, answers = bench.read(item)["waits"][0]["id"], threading.Barrier(2), []

    def click(text):
        barrier.wait()
        answers.append((text, bench.answer(item, text, wait=wait)))

    threads = [threading.Thread(target=click, args=(t,)) for t in ("الأول", "الثاني")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    [won] = [t for t, a in answers if a.status_code == 200]
    [lost] = [a for _, a in answers if a.status_code != 200]
    assert code(lost) == (409, "already_answered")
    assert [j for j in bench.live_jobs() if j[0] == "work.run_step"] == [
        ("work.run_step", "queued")]  # fmt: skip
    assert bench.finish(item)["status"] == "succeeded"
    assert bench.outputs(item)[0] == {"answer": won}


def test_the_question_and_the_answer_are_encrypted_and_absent_from_audit(bench):
    mark = f"علامة {uuid.uuid4()}"

    def secret(ctx):
        if not ctx.answers:
            raise PersonNeeded("source", mark)
        return read(ctx)

    item = bench.run("secret", first=secret)
    bench.step()
    assert bench.answer(item, mark).status_code == 200
    raw = bench.rows("SELECT w::text FROM work.run_waits w UNION ALL SELECT e::text FROM"
                     " audit.events e UNION ALL SELECT last_error FROM audit.jobs")  # fmt: skip
    blobs = b"".join(bytes(b) for r in bench.rows(
        "SELECT question_enc, answer_enc FROM work.run_waits") for b in r)  # fmt: skip
    assert mark not in str(raw) and mark.encode() not in blobs
    [wait] = bench.read(item)["waits"]
    assert wait["question"] == wait["answer"] == mark


def test_a_named_member_answers_and_nobody_else(bench):
    project = bench.project(bench.owner)
    named, member = bench.user(Role.EVIDENCE_CONTRIBUTOR), bench.user()
    for user in (named, member):
        assert bench.join(bench.owner, project, user).status_code == 200
    item = bench.run("named", first=lambda ctx: asks(ctx, for_user=named), project=project)
    bench.step()
    assert bench.read(item)["waits"][0]["for_user"] == str(named)
    for other in (bench.owner, member):
        assert bench.answer(item, who=other).status_code == 403
    assert code(bench.answer(item, who=bench.user(), wait=uuid.uuid4())) == (404, "unknown_run")
    assert code(bench.answer(item, wait=uuid.uuid4())) == (404, "unknown_wait")
    assert bench.answer(item, who=named, role=Role.EVIDENCE_CONTRIBUTOR).status_code == 200
    assert bench.finish(item)["status"] == "succeeded"


def test_an_unnamed_question_is_for_who_controls_the_run(bench):
    project, member = bench.project(bench.owner), bench.user()
    assert bench.join(bench.owner, project, member).status_code == 200
    item = bench.run("unnamed", first=asks, project=project)
    bench.step()
    assert bench.answer(item, who=member).status_code == 403
    assert bench.answer(item, " ").status_code == 422
    assert bench.answer(item).status_code == 200


def test_an_overdue_wait_reminds_once_and_cancels_nothing(bench):
    """«استئناف بعد يوم»: التذكير حدث، والتشغيل ينتظر حتى يجيب إنسان."""
    item = bench.run("overdue", first=asks)
    bench.step()
    assert bench.step() is None  # لا تذكير قبل موعده
    assert bench.step(ahead=DAY + 60) == "succeeded" and bench.step(ahead=9 * DAY) is None
    waiting = bench.read(item)
    assert waiting["status"] == "waiting" and waiting["waits"][0]["reminded_at"]
    validate("run", waiting)
    assert bench.names(item).count("run.wait_overdue") == 1
    assert bench.answer(item).status_code == 200
    assert bench.step(ahead=9 * DAY) == bench.step(ahead=9 * DAY) == "succeeded"
    assert bench.read(item)["status"] == "succeeded"


@pytest.mark.parametrize("end", ["answer", "cancel"])
def test_a_settled_wait_is_not_reminded(bench, end):
    item = bench.run(f"settled_{end}", first=asks)
    bench.step()
    assert (bench.answer(item) if end == "answer" else bench.press(item, end)).status_code == 200
    while bench.step(ahead=2 * DAY) is not None:
        pass
    assert "run.wait_overdue" not in bench.names(item)
    assert bench.read(item)["status"] == ("succeeded" if end == "answer" else "stopped")


def test_a_paused_question_keeps_its_answer_for_the_resume(bench):
    item = bench.run("both", first=asks)
    bench.step()
    assert bench.pressed(item, "pause")["run"]["reason"] == "paused"
    said = bench.pressed(item, "resume")  # السؤال ما زال مفتوحاً
    assert said["code"] == "waiting" and said["run"]["reason"] == "person"
    bench.pressed(item, "pause")
    assert bench.answer(item).json()["code"] == "answer_kept"
    assert bench.statuses(item)[:2] == ("waiting", "paused") and bench.step() is None
    assert bench.pressed(item, "resume")["code"] == "resumed"
    assert bench.finish(item)["status"] == "succeeded"
    assert bench.outputs(item)[0] == {"answer": ANSWER}


@pytest.mark.parametrize(("verb", "after"), [
    ("pause", ("waiting", "paused", 1)), ("cancel", ("stopped", "cancelled", 0))])  # fmt: skip
def test_a_stop_requested_before_the_question(bench, verb, after):
    held = Held(then=asks)
    item = bench.run(f"before_{verb}", first=held)
    with bench.working(held):
        bench.pressed(item, verb)
    found = bench.read(item)
    assert (found["status"], found["reason"], len(found["waits"])) == after


def test_an_answer_does_not_resume_a_run_that_may_not_continue(bench):
    item = bench.run("closed", first=asks)
    bench.step()
    _close(bench, bench.owner, {"id": item["task_id"]})
    assert code(bench.answer(item)) == (409, "task_closed")
    assert bench.read(item)["waits"][0]["answer"] is None
    assert bench.pressed(item, "cancel")["code"] == "cancelled"
    assert code(bench.answer(item)) == (409, "run_finished")


@pytest.mark.parametrize(("wrong", "reason"), [
    (lambda ctx: asks(ctx, for_user=uuid.uuid4()), "answerer_not_member"),
    (lambda ctx: (_ for _ in ()).throw(PersonNeeded("source", QUESTION)),
     "question_repeated")])  # fmt: skip
def test_a_question_that_cannot_be_asked_fails_the_step_by_name(bench, wrong, reason):
    item = bench.run(reason, first=wrong)
    bench.step()
    if reason == "question_repeated":
        assert bench.answer(item).status_code == 200
        bench.step()
    assert bench.statuses(item) == ("failed", reason, ["failed", "pending"])


def test_what_a_step_wrote_before_asking_is_undone(bench):
    def writes(ctx):
        ctx.conn.execute("UPDATE work.tasks SET owner_id = owner_id WHERE id = %s", (ctx.task_id,))
        return asks(ctx)

    def revision():
        return bench.rows("SELECT sum(revision) FROM work.projects")

    item = bench.run("writes", first=writes)
    before = revision()
    bench.step()
    assert revision() == before and bench.read(item)["reason"] == "person"


# --- قبل ضم العقود، وما لا يتغير ---


def test_control_waits_for_its_contracts(bench, without_control_contracts):
    item = bench.run("pending", first=asks)
    assert not {"waits", "stop_request"} & set(item)
    for verb in ("pause", "resume", "cancel"):
        assert code(bench.press(item, verb)) == (409, "contract_pending")
    assert code(bench.answer(item, wait=uuid.uuid4())) == (409, "contract_pending")
    bench.step()
    assert bench.statuses(item) == ("failed", "contract_pending", ["failed", "pending"])


def test_a_waiting_run_is_the_one_active_run_of_its_task(bench):
    item = bench.run("one")
    bench.pressed(item, "pause")
    found = bench.start({"id": item["task_id"]}, pipeline="one")
    assert code(found) == (409, "run_active") and "ألغه" in found.json()["detail"]["message"]


def test_an_old_job_of_a_paused_run_does_not_fail_it_when_it_dies(bench):
    from app.audit.api import DeadJob
    from app.work import steps

    item = bench.run("dead")
    bench.pressed(item, "pause")
    bench.pressed(item, "resume")
    payload = {"run_id": item["id"], "step_id": item["steps"][0]["id"]}
    with bench.db.app_scope(bench.org.id) as conn:
        steps.dead(DeadJob(conn, bench.org.id, uuid.uuid4(), payload, clock()))
    assert bench.finish(item)["status"] == "succeeded"


def test_a_failure_during_a_requested_stop_stays_a_failure(bench):
    def fails(ctx):
        raise StepFailed("source_unreadable")

    held = Held(then=fails)
    item = bench.run("failing", first=held)
    with bench.working(held):
        bench.pressed(item, "cancel")
    assert bench.statuses(item) == ("failed", "source_unreadable", ["failed", "pending"])
    assert bench.events(item["id"])[-1][1]["requested_by"] == str(bench.owner)


def test_a_denied_action_keeps_its_own_answer(bench):
    """رفض الصلاحية يبقى 403؛ التعذّر وحده 503."""
    from app.work.control import Control

    outsider = subject(bench.org, bench.owner, Role.SYSTEM_ADMIN)
    item = bench.run("denied")
    names, ports = bench.app.state.source_names, RunPorts(bench.agents, bench.pipelines)
    with bench.db.app_conn() as conn, pytest.raises(PermissionDenied):
        Control(conn, outsider, clock, names, ports=ports).pause(uuid.UUID(item["id"]))

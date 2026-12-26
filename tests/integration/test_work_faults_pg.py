# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-437 الشريحة 2: موت العامل في ست نقاط بخطوات مخترعة، وكل مرة النتيجة كتشغيل لم ينقطع.

الموت هنا إنهاء اتصال العامل من خادم PostgreSQL نفسه: لا يصل بعده أمر، وهو ما يبقى من عملية قُتلت.
وسطر ``FAULT`` من كل اختبار يُنسخ في تقرير الأعطال (``.pr/m1-run-control.md``)."""

import time
import uuid
from datetime import timedelta

import psycopg
import pytest

from app.audit.jobs import REGISTRY, JobRunner, JobSettings
from app.work import routes, steps
from app.work.api import PersonNeeded, Pipeline, Step, StepResult
from tests.integration.test_work_runs_pg import clock
from tests.proposed_contracts import control_contracts, run_contracts, work_contracts  # noqa: F401
from tests.work_control_helpers import ANSWER, QUESTION, Held, bench  # noqa: F401

DAY, NAMES = 86400, ("collect", "decide", "conclude")
AFTER_LEASE = JobSettings.from_defaults().lease_seconds + 1


class Receiver:
    """نظام خارج القاعدة: ما وصله لا يتراجع. ``honours`` يرفض مفتاحاً سبق."""

    def __init__(self, honours=True):
        self.honours, self.calls, self.effects = honours, 0, []

    def receive(self, key, name):
        self.calls += 1
        if not (self.honours and key in [k for k, _ in self.effects]):
            self.effects.append((key, name))


class Scenario:
    """ثلاث خطوات: الأولى تجمع، والثانية تسأل إنساناً، ثم إيقاف واستئناف، ثم الثالثة. ولكل خطوة
    أثر في القاعدة وأثر خارجها. و ``kill`` نقطة موت واحدة تقع مرة."""

    def __init__(self, bench, kill=None, receiver=None):
        self.bench, self.kill, self.attempts = bench, kill, []
        self.receiver = receiver or Receiver()
        name = f"faults_{uuid.uuid4().hex[:8]}"
        bench.pipelines.register(Pipeline(name, "1.0.0", tuple(
            Step(n, "deterministic", self.handler(n), needs="L0") for n in NAMES)))  # fmt: skip
        self.item = bench.started(bench.assigned(bench.build()), pipeline=name)
        self.before = self.revision()

    def revision(self):
        """عداد يزيد مع كل كتابة على مهام المشروع: أثر الخطوة في القاعدة."""
        return self.bench.rows("SELECT revision FROM work.projects WHERE id = %s",
                               uuid.UUID(self.item["project_id"]))[0][0]  # fmt: skip

    def due(self, *point):
        if self.kill != point:
            return False
        self.kill = None
        return True

    def handler(self, name):
        def run(ctx):
            self.attempts.append((name, ctx.attempt))
            if name == "decide" and not ctx.answers:
                raise PersonNeeded("source", QUESTION)
            if self.due("during", name):
                end(ctx.conn)
            ctx.conn.execute("UPDATE work.tasks SET owner_id = owner_id WHERE id = %s",
                             (ctx.task_id,))  # fmt: skip
            self.receiver.receive(ctx.effect_key(), name)
            if self.due("after_effect", name):
                end(ctx.conn)
            seen = (ctx.previous or {}).get("seen", [])
            return StepResult(data={"seen": [*seen, name], "answer": dict(ctx.answers)})

        return run

    def step(self, name, ahead=0):
        """خطوة واحدة، وعامل جديد بعد انتهاء الإيجار إن مات الأول."""
        if self.due("before", name):
            with self.bench.db.app_conn() as conn:
                runner = JobRunner(REGISTRY, JobSettings.from_defaults(), worker_id="doomed",
                                   licensing=self.bench.licences,
                                   clock=lambda: clock() + timedelta(seconds=ahead))  # fmt: skip
                assert runner.claim(conn) is not None
                with pytest.raises(psycopg.OperationalError):
                    end(conn)
        else:
            try:
                assert self.bench.step(ahead) == "succeeded"
                if self.due("after_commit", name):  # العامل مات وقد ثبتت الخطوة ومعها مهمة التالية
                    drop_connections(self.bench)
                return
            except psycopg.OperationalError:
                pass
        assert self.bench.step(ahead) is None  # الإيجار ساري: لا عامل يعيدها قبله
        assert self.bench.step(ahead + AFTER_LEASE) == "succeeded"

    def play(self, monkeypatch, later=0):
        """المشهد كله. ``later`` ثوانٍ تمر بين كل وقوف وعودته."""
        bench, item = self.bench, self.item
        self.step("collect")
        assert self.bench.step() == "succeeded"  # السؤال
        assert bench.read(item)["reason"] == "person"
        if self.due("waiting"):
            drop_connections(bench)
        while later and bench.step(later):
            pass  # تذكير السؤال، ولا يغير غيره
        with monkeypatch.context() as patched:
            patched.setattr(routes, "now", lambda: clock() + timedelta(seconds=later))
            assert bench.answer(item).status_code == 200
            held = [r for r in bench.live_jobs() if r[0] == "work.run_step"]
            assert held == [("work.run_step", "queued")]
            self.step("decide", later)
            bench.pressed(item, "pause")
            bench.step(later)  # مهمة الخطوة الثالثة لا تجد ما تنفذه
            if self.due("resume"):
                self.killed_resume(monkeypatch)
            assert bench.pressed(item, "resume")["code"] == "resumed"
            self.step("conclude", later)
        assert self.kill is None
        return self.result()

    def killed_resume(self, monkeypatch):
        """الخادم مات بعد أن كتب الاستئناف وأدرج مهمته وقبل أن يثبتهما."""
        real, before = steps.enqueue, self.bench.read(self.item)

        def enqueue(conn, *args):
            real(conn, *args)
            end(conn)

        with monkeypatch.context() as patched:
            patched.setattr(steps, "enqueue", enqueue)
            with pytest.raises(psycopg.OperationalError):
                self.bench.press(self.item, "resume")
        assert self.bench.read(self.item) == before
        assert [r for r in self.bench.live_jobs() if r[0] == "work.run_step"] == []

    def result(self):
        """كل ما يبقى من التشغيل، عدا المعرّفات والأوقات وعدد المحاولات."""
        run = self.bench.read(self.item)
        return {
            "run": (run["status"], run["reason"], run["stop_request"]),
            "steps": [(s["name"], s["status"], s["reason"],
                       [r["sha256"] for r in s["inputs"] + s["outputs"]]) for s in run["steps"]],
            "data": self.bench.outputs(self.item),
            "answers": [(w["key"], w["answer"]) for w in run["waits"]],
            "database_effects": self.revision() - self.before,
            "outside_effects": [n for _, n in self.receiver.effects],
            "audit": self.bench.names(self.item),
        }  # fmt: skip


def end(conn):
    conn.execute("SELECT pg_terminate_backend(pg_backend_pid())")


def drop_connections(bench):
    """كل اتصال لدور التطبيق بهذه القاعدة، كأن الخادم والعامل أُعيد تشغيلهما."""
    with bench.db.owner_conn() as conn:
        conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
                     " WHERE datname = current_database() AND pid <> pg_backend_pid()")  # fmt: skip


POINTS = [
    *[(p, n) for p in ("before", "during", "after_effect", "after_commit") for n in NAMES
      if (p, n) != ("after_commit", "conclude")],
    ("waiting",), ("resume",),
]  # fmt: skip


@pytest.mark.parametrize("point", POINTS, ids=lambda p: "-".join(p))
def test_a_killed_worker_leaves_the_result_of_an_undisturbed_run(bench, monkeypatch, point):
    """المعيار 1: قتل في كل نقطة وكل خطوة، ثم النتيجة نفسها، وكل أثر مرة."""
    calm = Scenario(bench).play(monkeypatch)
    assert calm["run"] == ("succeeded", None, None) and calm["database_effects"] == 3
    assert calm["outside_effects"] == list(NAMES)
    assert calm["data"][2] == {"seen": list(NAMES), "answer": {}}
    assert calm["data"][1]["answer"] == {"source": ANSWER}
    struck = Scenario(bench, point)
    assert struck.play(monkeypatch) == calm
    calls, kept = struck.receiver.calls, len(struck.receiver.effects)
    print(f"FAULT {'-'.join(point)}: same result; handler calls {len(struck.attempts)},"
          f" outside calls {calls}, kept {kept}")  # fmt: skip


def test_a_run_resumed_after_a_day_gives_the_same_result(bench, monkeypatch):
    calm = Scenario(bench).play(monkeypatch)
    later = Scenario(bench)
    result = later.play(monkeypatch, later=DAY + 60)
    result["audit"].remove("run.wait_overdue")
    assert result == calm
    found = bench.read(later.item)
    assert found["steps"][2]["started_at"][:10] > found["started_at"][:10]
    print("FAULT day: same result one simulated day after the question and the pause")


def test_an_outside_effect_repeats_when_its_receiver_ignores_the_key(bench, monkeypatch):
    """حد الضمان: المفتاح ثابت، ومن لا يرفض المكرر يستقبله مرتين. وأثر القاعدة مرة في كل حال."""
    struck = Scenario(bench, ("after_effect", "collect"), Receiver(honours=False))
    found = struck.play(monkeypatch)
    assert found["outside_effects"] == ["collect", *NAMES] and found["database_effects"] == 3
    first, second = [k for k, n in struck.receiver.effects if n == "collect"]
    assert first == second


def test_the_coordinator_takes_under_a_second_between_two_steps(bench):
    """الزمن من نهاية معالج خطوة إلى بداية معالج التالية، بلا فاصل استطلاع: العامل يعيد الدورة فوراً
    ما دام في الطابور عمل (``app/worker.py``)."""
    marks = []

    def stamp(ctx):
        marks.append(time.perf_counter())
        return StepResult(data={"n": len(marks)})

    bench.pipelines.register(Pipeline("timed", "1.0.0", tuple(
        Step(f"s{n}", "deterministic", stamp, needs="L0") for n in range(20))))  # fmt: skip
    item = bench.started(bench.assigned(bench.build()), pipeline="timed")
    assert bench.finish(item)["status"] == "succeeded"
    gaps = sorted(b - a for a, b in zip(marks, marks[1:], strict=False))
    print(f"FAULT coordinator: median {gaps[9] * 1000:.0f} ms, worst {gaps[-1] * 1000:.0f} ms")
    assert gaps[9] < 1, gaps


def test_a_pause_is_confirmed_within_seconds_while_a_step_works(bench):
    held, spent = Held(), []
    item = bench.run("confirm", first=held)
    with bench.working(held):
        for _ in range(5):
            began = time.perf_counter()
            bench.pressed(item, "pause")
            spent.append(time.perf_counter() - began)
    print(f"FAULT pause: confirmed in {max(spent) * 1000:.0f} ms at worst")
    assert max(spent) < 5
    assert bench.statuses(item) == ("waiting", "paused", ["succeeded", "pending"])


def test_an_effect_key_is_stable_for_a_step_and_its_effects_differ():
    from app.work.api import StepContext

    def context(step):
        return StepContext(conn=None, subject=None, project_id=None, task_id=None, run_id=None,
                           step_id=step, attempt=1, autonomy="L0", now=None, snapshot={},
                           task={})  # fmt: skip

    step = uuid.uuid4()
    one, other = context(step), context(uuid.uuid4())
    assert one.effect_key() == context(step).effect_key()
    assert len({one.effect_key(), one.effect_key("mail"), other.effect_key()}) == 3

"""منصة اختبار الإيقاف والانتظار والاستئناف (T-437): واجهة وعامل على قاعدة حقيقية."""

import threading
from contextlib import contextmanager

import pytest

from app.work.api import PersonNeeded, StepResult, configure
from tests.integration.test_work_runs_pg import Bench, read, sample

QUESTION, ANSWER = "أي تقرير يُعتمد مصدراً للمؤشر؟", "تقرير الربع الثاني"


def asks(ctx, **who):
    """خطوة تسأل مرة ثم تكمل بالجواب."""
    if "source" not in ctx.answers:
        raise PersonNeeded("source", QUESTION, **who)
    return StepResult(data={"answer": ctx.answers["source"]})


class Held:
    """خطوة تعمل حتى يأذن لها الاختبار."""

    def __init__(self, then=read):
        self.then, self.began, self.release, self.calls = (
            then,
            threading.Event(),
            threading.Event(),
            0,
        )

    def __call__(self, ctx):
        self.calls += 1
        self.began.set()
        assert self.release.wait(30)
        return self.then(ctx)


class ControlBench(Bench):
    needs = ("L0", "L1")

    def press(self, item, verb, who=None, **kw):
        return self.call(who or self.owner, "POST", f"/runs/{item['id']}/{verb}", **kw)

    def pressed(self, item, verb, **kw):
        found = self.press(item, verb, **kw)
        assert found.status_code == 200, found.text
        return found.json()

    def answer(self, item, text=ANSWER, who=None, wait=None, **kw):
        wait = wait or self.read(item)["waits"][-1]["id"]
        return self.call(who or self.owner, "POST", f"/runs/{item['id']}/waits/{wait}/answer",
                         json={"answer": text}, **kw)  # fmt: skip

    def run(self, name, first=read, second=read, **task):
        """تشغيل جديد لمسار بخطوتين مخترعتين."""
        self.pipelines.register(sample(name, first=first, second=second, needs=self.needs))
        return self.started(self.assigned(self.build(), **task), pipeline=name)

    @contextmanager
    def working(self, held):
        """العامل في خيط آخر داخل الخطوة ``held``، وينهيها عند الخروج."""
        outcome = []
        thread = threading.Thread(target=lambda: outcome.append(self.step()))
        thread.start()
        try:
            assert held.began.wait(30)
            yield outcome
        finally:
            held.release.set()
            thread.join()

    def statuses(self, item):
        found = self.read(item)
        return found["status"], found["reason"], [s["status"] for s in found["steps"]]

    def names(self, item):
        return [a for a, _, _ in self.events(item["id"])]

    def live_jobs(self):
        return self.rows("SELECT job_type, status FROM audit.jobs"
                         " WHERE status IN ('queued', 'running') ORDER BY job_type")  # fmt: skip


@pytest.fixture
def bench(database, tmp_path, control_contracts):
    made = ControlBench(database, tmp_path)
    yield made
    configure(None)
    with database.owner_conn() as conn:  # لا مهمة باقية لعامل ملف آخر
        conn.execute("DELETE FROM audit.jobs WHERE tenant_id = %s", (made.org.id,))

"""إيقاف التشغيل واستئنافه وإلغاؤه، والجواب عن سؤاله (T-437؛ DS-10.R007).

- **الإيقاف متاح دائماً:** ``run.stop`` لا تحجبه حالة رخصة، كإيقاف الوكيل (Q-165، Q-209). وإن تعذّر
  قرار السياسة رُفض كغيره (فشل مغلق، Q-220) برمز ``decision_unavailable``؛ والخطوة التالية تحتاج
  المحرك نفسه فلا تبدأ ما دام متوقفاً.
- **خطوة تعمل تكمل:** يُكتب الطلب على التشغيل ويرد فوراً، وينفذه العامل حين تنتهي. وإن لم تكن خطوة
  تعمل وقف التشغيل في الطلب نفسه. وكتابة الطلب بلا حدث تدقيق: الخطوة قد تقفل سلسلة التدقيق حتى
  تنتهي، فينتظرها الإيقاف. والحدث مع الوقف نفسه، وفيه من طلبه.
- **الاستئناف** يعيد فحص الخطوة نفسه (``steps.blocked``)، ويدرج مهمة واحدة بدور جديد.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.policy.api import FAILURE_REASONS, PermissionDenied
from app.work import moves, steps, store
from app.work.runs import RunRefused, Runs
from app.work.service import WorkRefused

ENDED = ("succeeded", "failed", "stopped")
MESSAGES = {
    "paused": "أُوقف التشغيل. استأنفه حين تشاء",
    "pause_requested": "سُجل الإيقاف. الخطوة الجارية تكمل ولا تبدأ بعدها خطوة",
    "resumed": "استُؤنف التشغيل من الخطوة التي وقف عندها",
    "waiting": "التشغيل ينتظر جواباً عن سؤاله قبل أن يكمل",
    "answered": "حُفظ الجواب وأكمل التشغيل",
    "answer_kept": "حُفظ الجواب. التشغيل موقوف، ويُستعمل الجواب حين تستأنفه",
    "cancelled": "أُلغي التشغيل. الإلغاء لا يتراجع عما تم: الخطوات المنتهية باقية ({done})",
    "cancel_requested": "سُجل الإلغاء. الخطوة الجارية تكمل ثم ينتهي التشغيل. والإلغاء لا يتراجع"
                        " عما تم: الخطوات المنتهية باقية ({done})",
}  # fmt: skip
BLOCKED = {
    "pipeline_changed": "تغيّر مسار العمل منذ بدأ التشغيل، فلا يكمل. ألغه وابدأ غيره",
    "account_inactive": "حساب من بدأ التشغيل غير نشط",
    "membership_lost": "من بدأ التشغيل لم يعد عضواً في المشروع",
    "role_lost": "من بدأ التشغيل لم يعد يملك تشغيل هذه المهمة",
    "task_closed": "المهمة أُغلقت، فلا يكمل تشغيلها",
    "autonomy_lowered": "انخفض مستوى الوكيل عما بدأ به التشغيل، فلا يكمل. ألغه وابدأ غيره بمستواه"
                        " الحالي",
}  # fmt: skip
"""ما يمنع الاستئناف برموز ``steps.blocked``؛ وغيرها من مصدر الوكيل."""


@dataclass(frozen=True, kw_only=True)
class Control(Runs):
    @contextmanager
    def _scope(self) -> Iterator[None]:
        if not moves.wired():
            raise WorkRefused(409, "contract_pending", "عقود إيقاف التشغيل لم تُضم بعد")
        try:
            with super()._scope():
                yield
        except steps.DecisionPostponed as exc:
            raise _undecided() from exc
        except PermissionDenied as exc:
            if exc.decision.reason in FAILURE_REASONS.values():
                raise _undecided() from exc
            raise

    def _hold(self, action: str, item: UUID, role: str | None) -> store.Row:
        self._require(action, "run", item, role)
        return store.hold_run(self.conn, item)

    def _said(self, item: UUID, code: str) -> dict[str, Any]:
        row = store.run_row(self.conn, item)
        assert row is not None  # noqa: S101 - قُفل في هذه المعاملة
        run = store.run(self.conn, self.subject.tenant_id, row)
        done = sum(s["status"] == "succeeded" for s in run["steps"])
        return {"code": code, "message": MESSAGES[code].format(done=done), "run": run}

    # --- الوقف ---

    def pause(self, item: UUID) -> dict[str, Any]:
        return self._stop(item, "pause")

    def cancel(self, item: UUID) -> dict[str, Any]:
        return self._stop(item, "cancel")

    def _stop(self, item: UUID, kind: str) -> dict[str, Any]:
        """تكرار الطلب لا يغير شيئاً، والإلغاء يعلو على الإيقاف."""
        user, now = self.subject.user_id, self.clock()
        with self._scope():
            place = store.run_place(self.conn, item, user)
            run = self._hold("run.stop", item, place)
            if run["status"] == "stopped" and kind == "cancel":
                return self._said(item, "cancelled")
            if run["status"] in ENDED:
                raise _ended()
            if run["reason"] == "paused" and kind == "pause":
                return self._said(item, "paused")
            idle = run["status"] == "waiting" or store.idle_step(self.conn, item)
            if run["stop_request"] not in (kind, "cancel"):
                run = run | {"stop_request": kind, "stop_requested_by": user,
                             "stop_requested_at": now}  # fmt: skip
            if not idle:
                moves.request(self.conn, run)
                return self._said(item, f"{run['stop_request']}_requested")
            if run["stop_request"] == "cancel":
                moves.cancel(self.conn, run, now, self._actor())
                return self._said(item, "cancelled")
            moves.pause(self.conn, run, now, self._actor())
            return self._said(item, "paused")

    # --- العودة ---

    def resume(self, item: UUID) -> dict[str, Any]:
        with self._refusals("run", item), self._scope():
            place = store.run_place(self.conn, item, self.subject.user_id)
            run = self._hold("run.resume", item, place)
            if run["status"] in ENDED:
                raise _ended()
            if run["stop_request"] == "pause" and run["status"] == "running":
                raise WorkRefused(
                    409, "pause_pending", "الخطوة الجارية لم تنته بعد. أعد الطلب بعدها"
                )
            if run["reason"] == "person":
                raise WorkRefused(409, "answer_needed", MESSAGES["waiting"])
            if run["reason"] != "paused":
                raise WorkRefused(409, "run_not_paused", "التشغيل غير موقوف")
            self._ready(run)
            asked = any(w["answered_at"] is None for w in store.wait_rows(self.conn, item))
            if asked:
                moves.wait(self.conn, run)
            else:
                self._continue(run)
            self._audit("run.resumed", item, task_id=str(run["task_id"]), asked=asked)
            return self._said(item, "waiting" if asked else "resumed")

    def answer(self, item: UUID, wait: UUID, text: str) -> dict[str, Any]:
        tenant, user, now = self.subject.tenant_id, self.subject.user_id, self.clock()
        with self._refusals("run", item), self._scope():
            found = store.wait_row(self.conn, wait)
            place = store.run_place(self.conn, item, user)
            if place and found and found["for_user"]:
                place = "asked" if found["for_user"] == user else "member"
            run = self._hold("run.answer", item, place)
            found = store.wait_row(self.conn, wait)  # جواب سبقنا إلى القفل
            if found is None or found["run_id"] != item:
                raise WorkRefused(404, "unknown_wait", "لا سؤال بهذا المعرّف في هذا التشغيل")
            if found["answered_at"] is not None:
                raise WorkRefused(409, "already_answered", "أُجيب عن هذا السؤال")
            if run["status"] in ENDED:
                raise _ended()
            goes_on = run["reason"] == "person"
            if goes_on:
                self._ready(run)
            sealed = store.sealed(self.conn, tenant, "run_waits", wait, {"answer": text})
            store.update(self.conn, "run_waits", wait,
                         {"answered_by": user, "answered_at": now, **sealed})  # fmt: skip
            if goes_on:
                self._continue(run)
            self._audit("run.wait_answered", item, task_id=str(run["task_id"]), wait_id=str(wait),
                        step_id=str(found["step_id"]), resumed=goes_on)  # fmt: skip
            return self._said(item, "answered" if goes_on else "answer_kept")

    def _ready(self, run: store.Row) -> None:
        code = steps.blocked(self.conn, self.ports, run, self.subject.license_state)
        if code is not None:
            lapsed = code.startswith("delegation_")
            other = "تفويض مستوى الوكيل غير سارٍ" if lapsed else "الوكيل غير متاح"
            raise RunRefused(code, BLOCKED.get(code, f"{other}، فلا يكمل التشغيل"))

    def _continue(self, run: store.Row) -> None:
        turn = moves.proceed(self.conn, run)
        steps.enqueue(self.conn, run["tenant_id"], run["id"],
                      store.next_step(self.conn, run["id"]), self.clock(), turn)  # fmt: skip


def _ended() -> WorkRefused:
    return WorkRefused(409, "run_finished", "انتهى التشغيل، فلا يتغير")


def _undecided() -> WorkRefused:
    return WorkRefused(503, "decision_unavailable",
                       "تعذّر قرار الصلاحية الآن فلم يتغير التشغيل. أعد الطلب بعد قليل؛ ولا تبدأ"
                       " خطوة قبل أن يعود القرار")  # fmt: skip

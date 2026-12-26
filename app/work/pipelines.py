"""منفذ المسارات: كيف يسجل سياق آخر عملاً ينفذه ``work`` دون أن يعرف ``work`` تخصصه (T-421).

المسار اسم وإصدار وخطوات بترتيبها. الخطوة ``deterministic`` كود، و ``model`` تستدعي نموذجاً
بنص تعليماتها ونوع مهمتها في التوجيه. لا مسار حقيقي هنا؛ أولها مع T-423 و T-425. والتسجيل من
الكود وحده عند الإقلاع، كالمهارات (CLAUDE.md §3.3).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid5

from app.policy.api import Subject
from app.shared.tenancy import Connection
from app.work.levels import LEVELS

QUESTION_MAX = 4000
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_PIPELINE = re.compile(r"^[a-z][a-z0-9_.]{0,63}$")
_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def digest(value: object) -> str:
    """بصمة قيمة JSON بصيغة واحدة: مفاتيح مرتبة، بلا فراغات، UTF-8."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)  # fmt: skip
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class StepFailed(Exception):  # noqa: N818 - نتيجة خطوة لا خطأ
    """فشل لا تصلحه الإعادة، برمز ثابت يُحفظ. لا نص: الرسالة قد تحمل ما في المهمة."""

    def __init__(self, code: str) -> None:
        if not _NAME.match(code):
            raise ValueError("رمز فشل الخطوة: حروف إنجليزية صغيرة وأرقام وشرطة سفلية")
        super().__init__(code)
        self.code = code


class PersonNeeded(Exception):  # noqa: N818 - توقف لا خطأ
    """ترفعه الخطوة حين يلزمها جواب إنسان: يتراجع ما كتبته، ويقف التشغيل بلا حجز ولا معاملة، ثم
    تُنفذ من أولها وجوابها في ``ctx.answers[key]``. السؤال الواحد بالاسم نفسه لا يُسأل مرتين.

    ``for_user`` عضو في المشروع يجيب وحده؛ وبدونه يجيب من يملك إيقاف التشغيل."""

    def __init__(self, key: str, question: str, for_user: UUID | None = None) -> None:
        if not _NAME.match(key) or not 0 < len(question.strip()) <= QUESTION_MAX:
            raise ValueError("السؤال باسم إنجليزي قصير ونص لا يتجاوز السقف")
        super().__init__(key)  # النص لا يدخل رسالة الاستثناء
        self.key, self.question, self.for_user = key, question, for_user


@dataclass(frozen=True)
class Reference:
    """سجل قائم بمعرّفه وبصمة ما قُرئ منه أو كُتب فيه."""

    type: str
    id: UUID
    sha256: str

    def document(self) -> dict[str, str]:
        return {"type": self.type, "id": str(self.id), "sha256": self.sha256}


@dataclass(frozen=True)
class StepResult:
    """``outputs`` لما كُتب في سجل، و ``data`` لما لا سجل له بعد: تُحفظ مشفرة مع الخطوة."""

    outputs: tuple[Reference, ...] = ()
    data: Mapping[str, Any] | None = field(default=None, repr=False)


@dataclass(frozen=True)
class StepContext:
    """ما تتلقاه الخطوة. اللقطة هي المصدر الوحيد لتعريف الوكيل ومهاراته وتعليماته ونماذجه: ما تغير
    في الكتالوج بعد البدء لا يصل إليها. و ``conn`` في معاملة الجهة، بلا ``commit`` يدوي. وحدث
    التدقيق آخر ما تكتبه الخطوة: يقفل سلسلة الجهة حتى تنتهي، فينتظرها كل تدقيق آخر."""

    conn: Connection = field(repr=False)
    subject: Subject
    """من بدأ التشغيل، بصلاحياته الآن."""
    project_id: UUID
    task_id: UUID
    run_id: UUID
    step_id: UUID
    attempt: int
    autonomy: str
    now: datetime
    snapshot: Mapping[str, Any] = field(repr=False)
    task: Mapping[str, Any] = field(repr=False)
    inputs: tuple[Reference, ...] = ()
    previous: Mapping[str, Any] | None = field(default=None, repr=False)
    """``data`` الخطوة السابقة."""
    heartbeat: Callable[[], object] = field(default=lambda: None, repr=False)
    answers: Mapping[str, str] = field(default_factory=dict, repr=False)
    """أجوبة ما سألته هذه الخطوة (``PersonNeeded``) بأسماء أسئلتها."""

    def effect_key(self, name: str = "step") -> UUID:
        """مفتاح أثر سمته الخطوة: ثابت في كل محاولة وبعد كل انتظار أو استئناف، ولا يشاركه أثر آخر.

        ما يُكتب عبر ``conn`` لا يحتاجه: يثبت مع نتيجة الخطوة في معاملة واحدة أو يتراجع معها. وما يقع
        خارجها يقع مرة **إن رفض متلقيه مفتاحاً سبق**؛ وإلا فقد يتكرر إن مات العامل بعد الأثر وقبل
        التثبيت، ولا تكشفه المنصة."""
        return uuid5(self.step_id, name)

    def prompt(self, step: str) -> str:
        return next(str(p["text"]) for p in self.snapshot["prompts"] if p["step"] == step)


Handler = Callable[[StepContext], StepResult]


@dataclass(frozen=True)
class Step:
    name: str
    kind: Literal["deterministic", "model"]
    handler: Handler = field(repr=False, compare=False)
    needs: str | None = None
    """أدنى مستوى تعمل به (``levels``). لا قيمة مفترضة: خطوة لا تعلنه لا تُسجل."""
    prompt: str | None = field(default=None, repr=False)
    task_type: str | None = None

    def __post_init__(self) -> None:
        if not _NAME.match(self.name):
            raise ValueError(f"اسم خطوة غير صالح: {self.name!r}")
        model = self.kind == "model"
        if model != bool(self.prompt) or model != bool(self.task_type):
            raise ValueError(f"خطوة النموذج وحدها بتعليمات ونوع مهمة: {self.name}")
        if self.needs not in LEVELS:
            raise ValueError(f"خطوة لا تعلن مستوى من {', '.join(LEVELS)}: {self.name}")
        if model and self.needs == LEVELS[0]:  # ناتج النموذج احتمالي، فليس حقيقة تُعرض (ADR-004)
            raise ValueError(f"خطوة نموذج لا تعمل بمستوى العرض وحده: {self.name}")


@dataclass(frozen=True)
class Pipeline:
    name: str
    version: str
    steps: tuple[Step, ...]

    def __post_init__(self) -> None:
        if not _PIPELINE.match(self.name) or not _VERSION.match(self.version):
            raise ValueError(f"اسم مسار أو إصداره غير صالح: {self.name!r} {self.version!r}")
        names = [s.name for s in self.steps]
        if not names or len(set(names)) != len(names):
            raise ValueError(f"مسار بلا خطوات أو بخطوة مكررة: {self.name}")
        needs = [str(s.needs) for s in self.steps]
        if needs != sorted(needs):  # كل خطوة تقرأ ناتج سابقتها، فما بعد الاقتراح مبني عليه
            raise ValueError(f"خطوة تحتاج مستوى أدنى مما قبلها: {self.name}")

    @property
    def sha256(self) -> str:
        """بصمة ما يصفه المسار، لا كود معالجاته: تغيير الكود يلزمه إصدار جديد."""
        return digest({"name": self.name, "version": self.version, "steps": [
            {"name": s.name, "kind": s.kind, "needs": s.needs, "prompt": s.prompt,
             "task_type": s.task_type}
            for s in self.steps]})  # fmt: skip

    @property
    def task_types(self) -> tuple[str, ...]:
        return tuple(sorted({s.task_type for s in self.steps if s.task_type}))


class Pipelines:
    """المسارات المسجلة. الإصدار القديم يبقى مسجلاً ما دام له تشغيل قائم."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], Pipeline] = {}

    def register(self, pipeline: Pipeline) -> None:
        key = (pipeline.name, pipeline.version)
        if key in self._items:
            raise ValueError(f"المسار مسجل بهذا الإصدار: {pipeline.name} {pipeline.version}")
        self._items[key] = pipeline

    def latest(self, name: str) -> Pipeline | None:
        found = [p for (n, _), p in self._items.items() if n == name]
        return max(found, key=lambda p: tuple(map(int, p.version.split("."))), default=None)

    def get(self, name: str, version: str) -> Pipeline | None:
        return self._items.get((name, version))


PIPELINES = Pipelines()
"""سجل العمليتين ``api`` و ``worker``."""

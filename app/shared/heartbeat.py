"""نبض حياة عملية عامل وحلقتها (T-002، T-008)، لـ ``app/worker.py`` و ``app/source_worker.py``.

لا استيراد لسياق هنا: فحص الصحة يعمل كل ثوانٍ في الحاوية، وعامل المصادر لا يصل منه إلى غيره.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event


class WorkerConfigError(ValueError):
    """إعداد العامل ناقص أو غير صالح."""


@dataclass(frozen=True)
class WorkerConfig:
    heartbeat_path: Path
    interval_seconds: float
    max_age_seconds: float

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> WorkerConfig:
        def number(name: str) -> float:
            raw = env.get(name)
            if raw is None or not raw.strip():
                raise WorkerConfigError(f"متغير البيئة {name} مطلوب")
            try:
                value = float(raw)
            except ValueError as exc:
                raise WorkerConfigError(f"{name} يجب أن يكون رقماً: {raw!r}") from exc
            if value <= 0:
                raise WorkerConfigError(f"{name} يجب أن يكون موجباً: {raw!r}")
            return value

        path = env.get("WORKER_HEARTBEAT_PATH", "").strip()
        if not path:
            raise WorkerConfigError("متغير البيئة WORKER_HEARTBEAT_PATH مطلوب")
        interval = number("WORKER_HEARTBEAT_INTERVAL_SECONDS")
        max_age = number("WORKER_HEARTBEAT_MAX_AGE_SECONDS")
        if max_age <= interval:
            raise WorkerConfigError(
                "WORKER_HEARTBEAT_MAX_AGE_SECONDS يجب أن يتجاوز WORKER_HEARTBEAT_INTERVAL_SECONDS"
            )
        return cls(Path(path), interval, max_age)


def run(
    config: WorkerConfig,
    stop: Event,
    step: Callable[[], object | None] | None = None,
    poll_seconds: float | None = None,
) -> int:
    """يكتب نبضاً ويستدعي ``step`` كل دورة حتى يُطلب الإيقاف. يعيد عدد الدورات.

    ``step`` يعيد قيمة غير ``None`` إن أنجز عملاً، فتبدأ الدورة التالية دون انتظار.
    """
    wait = config.interval_seconds
    if poll_seconds is not None:
        wait = min(wait, poll_seconds)
    beats = 0
    while not stop.is_set():
        config.heartbeat_path.touch()
        beats += 1
        if step is not None and step() is not None:
            continue
        stop.wait(wait)
    return beats


def is_healthy(config: WorkerConfig, now: float | None = None) -> bool:
    try:
        modified = config.heartbeat_path.stat().st_mtime
    except FileNotFoundError:
        return False
    current = time.time() if now is None else now
    return current - modified <= config.max_age_seconds

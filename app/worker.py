"""عملية العامل (``worker``): هيكل T-002 فقط.

طابور المهام على جدول PostgreSQL والجدولة الدائمة يُبنيان في T-008 (C13).
هنا: نبض حياة دوري في ملف، و ``--check`` لفحص الصحة في الحاوية.
كل المدد من متغيرات البيئة الموثقة في ``.env.example`` (P-01)، لا ثوابت في الكود.
"""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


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


def run(config: WorkerConfig, stop: threading.Event) -> int:
    """يكتب نبضاً كل ``interval_seconds`` حتى يُطلب الإيقاف. يعيد عدد النبضات."""
    beats = 0
    while not stop.is_set():
        config.heartbeat_path.touch()
        beats += 1
        stop.wait(config.interval_seconds)
    return beats


def is_healthy(config: WorkerConfig, now: float | None = None) -> bool:
    try:
        modified = config.heartbeat_path.stat().st_mtime
    except FileNotFoundError:
        return False
    current = time.time() if now is None else now
    return current - modified <= config.max_age_seconds


def main(argv: list[str]) -> int:  # pragma: no cover - غلاف العملية
    config = WorkerConfig.from_env(os.environ)
    if "--check" in argv:
        return 0 if is_healthy(config) else 1
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    run(config, stop)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))

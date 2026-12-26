"""عامل المصادر (``source-worker``، T-410 الشريحة 3): طابور ``sources`` وحده.

عملية منفصلة لأن ما يُقرأ هنا ملفات غير موثوقة، والعامل القائم (``app/worker.py``) يستدعي النموذج.
لا يصل شيء من استيراداتها إلى بوابة النماذج (``tests/unit/test_source_worker.py`` يفرضه)، ولا يدخل
حاويتها عنوان نموذج، ولا تجمعها به شبكة (``compose.yaml``).

لا تقلع بلا ملف الجذور أو مجلد الملفات أو مفتاح التشفير، وتخرج بالرمز 2 ورسالة باسم الناقص.
``--check`` لفحص الصحة في الحاوية.
"""

from __future__ import annotations

import os
import signal
import sys
import threading
from collections.abc import Mapping
from pathlib import Path

from app.shared.heartbeat import WorkerConfig, WorkerConfigError, is_healthy, run


def checked_roots(env: Mapping[str, str]) -> Mapping[str, Path]:
    """جذور المشغّل بعد التحقق مما يلزم الجرد كله، قبل أن تُحجز مهمة واحدة."""
    from app.integration.api import FILES_DIR_ENV, ConnectorError
    from app.integration.sources import roots
    from app.shared.crypto import KeyConfigError, provider_from_env

    try:
        found = roots.load(env)
    except ConnectorError as exc:
        raise WorkerConfigError(str(exc)) from None
    if not found:
        raise WorkerConfigError(f"{roots.ROOTS_FILE_ENV}: لا ملف جذور، أو لا جذر فيه")
    if not any(_has_content(path) for path in found.values()):
        # Docker Desktop ينشئ مجلداً فارغاً لمسار مكتوب خطأ، وجرده يعد كل ما حُفظ من قبل مفقوداً.
        raise WorkerConfigError("SOURCE_DIR: مجلد المصدر فارغ أو غير موجود أو لا يُقرأ")
    location = env.get(FILES_DIR_ENV, "").strip()
    if not location or not os.access(location, os.W_OK | os.X_OK) or not Path(location).is_dir():
        raise WorkerConfigError(f"{FILES_DIR_ENV}: مجلد الملفات غير موجود أو لا يُكتب فيه")
    try:
        provider_from_env(env).current_key_id()
    except (KeyConfigError, OSError) as exc:
        reason = str(exc) if isinstance(exc, KeyConfigError) else "الملف لا يُقرأ"
        raise WorkerConfigError(f"MANSATI_LOCAL_MASTER_FILE: مفتاح التشفير: {reason}") from None
    return found


def _has_content(folder: Path) -> bool:
    try:
        return next(folder.iterdir(), None) is not None
    except OSError:
        return False


def main(argv: list[str]) -> int:
    try:
        config = WorkerConfig.from_env(os.environ)
        if "--check" in argv:
            return 0 if is_healthy(config) else 1
        found = checked_roots(os.environ)
    except WorkerConfigError as exc:
        print(f"عامل المصادر لم يبدأ. {exc}", file=sys.stderr)
        return 2
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    serve(config, found, stop)
    return 0


def serve(config: WorkerConfig, roots: Mapping[str, Path], stop: threading.Event) -> None:
    from app.audit.jobs import REGISTRY, JobSettings, JobWorker
    from app.commercial.api import LicenseService
    from app.integration.api import SOURCES_QUEUE, FileImport, FileStore, ImportLimits
    from app.integration.sources import scan
    from app.integration.sources.reading import ScanLimits
    from app.policy import decision_log
    from app.policy.api import CapabilityService
    from app.shared.db import DbSettings

    settings = JobSettings.from_defaults()
    licensing = LicenseService.from_env()
    files = FileImport(ImportLimits.from_defaults(), FileStore.from_env(),
                       CapabilityService.from_env(licensing))  # fmt: skip
    runner = scan.Runner(files, roots, licensing.state_for, ScanLimits.from_defaults())
    scan.configure(lambda: runner)
    log_settings = decision_log.WriterSettings.from_defaults()
    jobs = JobWorker(DbSettings.from_env("app").connect, REGISTRY, settings, licensing=licensing,
                     queue=SOURCES_QUEUE,
                     pre_steps=[decision_log.flush_step(log_settings)])  # fmt: skip
    try:
        run(config, stop, jobs.step, settings.poll_interval_seconds)
    finally:
        jobs.close()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))

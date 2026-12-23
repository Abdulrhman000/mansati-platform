"""T-002: هيكل العامل (نبض الحياة وفحص الصحة)."""

import os
import threading
from pathlib import Path
from uuid import uuid4

import pytest

from app.worker import WorkerConfig, WorkerConfigError, is_healthy, run

ROOT = Path(__file__).resolve().parents[2]


def _env(tmp_path, **overrides):
    env = {
        "WORKER_HEARTBEAT_PATH": str(tmp_path / "beat"),
        "WORKER_HEARTBEAT_INTERVAL_SECONDS": "0.01",
        "WORKER_HEARTBEAT_MAX_AGE_SECONDS": "30",
    }
    env.update(overrides)
    return env


def test_config_reads_documented_env(tmp_path):
    config = WorkerConfig.from_env(_env(tmp_path))
    assert config.interval_seconds == 0.01
    assert config.max_age_seconds == 30


@pytest.mark.parametrize(
    "overrides",
    [
        {"WORKER_HEARTBEAT_PATH": ""},
        {"WORKER_HEARTBEAT_INTERVAL_SECONDS": ""},
        {"WORKER_HEARTBEAT_INTERVAL_SECONDS": "abc"},
        {"WORKER_HEARTBEAT_INTERVAL_SECONDS": "0"},
        {"WORKER_HEARTBEAT_MAX_AGE_SECONDS": "0.005"},
    ],
)
def test_invalid_or_missing_config_is_rejected(tmp_path, overrides):
    with pytest.raises(WorkerConfigError):
        WorkerConfig.from_env(_env(tmp_path, **overrides))


def test_missing_variable_is_rejected(tmp_path):
    env = _env(tmp_path)
    del env["WORKER_HEARTBEAT_MAX_AGE_SECONDS"]
    with pytest.raises(WorkerConfigError):
        WorkerConfig.from_env(env)


def test_run_writes_heartbeat_until_stopped(tmp_path):
    config = WorkerConfig.from_env(_env(tmp_path))
    stop = threading.Event()
    timer = threading.Timer(0.05, stop.set)
    timer.start()
    beats = run(config, stop)
    timer.join()
    assert beats >= 1
    assert is_healthy(config)


def test_stale_or_missing_heartbeat_is_unhealthy(tmp_path):
    config = WorkerConfig.from_env(_env(tmp_path))
    assert not is_healthy(config)
    config.heartbeat_path.touch()
    mtime = config.heartbeat_path.stat().st_mtime
    assert is_healthy(config, now=mtime + 29)
    assert not is_healthy(config, now=mtime + 31)


@pytest.mark.parametrize("provider", ["_drafting", "_framework_extraction", "_studio_proposals"])
def test_job_services_build_from_the_worker_environment_in_compose(provider, monkeypatch, tmp_path):
    """T-118: خدمات المهام تُبنى بمتغيرات خدمة worker في compose.yaml وحدها. كان بناء الصياغة
    والاستخراج يطلب ``MANSATI_FILES_DIR``، وهو لـ api وحده (Q-239)، فلا تكتمل مسودة في النشر."""
    import yaml

    from app import worker
    from app.policy.capability.catalog import (
        DEV_PUBLIC_KEY_ENV,
        SIGNATURE_FILE_ENV,
        TIERS_DIR,
        read_files,
    )
    from app.policy.capability.devtool import sign_catalog
    from tests.capability_helpers import CATALOG_KEY, dev_env

    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    declared = set(compose["services"]["worker"]["environment"])
    values = {
        "MANSATI_ENVIRONMENT": "test",
        "MANSATI_DB_PORT": "5432",
        "MANSATI_DB_CONNECT_TIMEOUT_SECONDS": "5",
        "MANSATI_OPA_URL": "http://opa:8181",
    }
    for name in [n for n in os.environ if n.startswith("MANSATI_")]:
        monkeypatch.delenv(name)
    for name in declared:
        monkeypatch.setenv(name, values.get(name, "x"))
    signature = tmp_path / "catalog.sig"  # في النشر ملف داخل الصورة
    signature.write_text(sign_catalog(CATALOG_KEY, read_files(TIERS_DIR), "development"), "utf-8")
    monkeypatch.setenv(SIGNATURE_FILE_ENV, str(signature))
    monkeypatch.setenv(DEV_PUBLIC_KEY_ENV, dev_env()[DEV_PUBLIC_KEY_ENV])
    build = getattr(worker, provider)(object())
    assert build() is build()


def test_absent_file_store_refuses_content():
    from app.integration.api import AbsentFileStore, ConnectorError

    store = AbsentFileStore()
    with pytest.raises(ConnectorError):
        store.put(None, uuid4(), "a" * 64, b"x")
    with pytest.raises(ConnectorError):
        store.get(None, uuid4(), "a" * 64)

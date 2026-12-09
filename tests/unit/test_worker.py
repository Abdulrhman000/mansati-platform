"""T-002: هيكل العامل (نبض الحياة وفحص الصحة)."""

import threading

import pytest

from app.worker import WorkerConfig, WorkerConfigError, is_healthy, run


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

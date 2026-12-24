"""جداول بوابة النضج ورصد الإشارات لكل جهة (C24، C13؛ T-208-cont، T-209):
الأسماء والمواعيد. المعالجان في ``jobs.py``."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.audit.api import ensure_schedule
from app.shared.config import load_defaults
from app.shared.tenancy import Connection

WATCH, SCORES = "maturity.watch_delegations", "maturity.score_agents"
SIGNALS = "maturity.scan_signals"


class NoPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


def ensure_schedules(conn: Connection, tenant_id: UUID, now: datetime) -> None:
    """مرة لكل جهة، داخل ``tenant_scope`` وتحت قفل البوابة. جدول عُطّل أو عُدّل موعده يبقى كما هو."""
    defaults = load_defaults()
    every = int(defaults["maturity.schedule.delegation_check_seconds"].value)
    hour = int(defaults["maturity.schedule.score_hour"].value)
    ensure_schedule(conn, tenant_id, WATCH, NoPayload(), now=now, interval_seconds=every)
    ensure_schedule(conn, tenant_id, SCORES, NoPayload(), now=now, cron=f"0 {hour} * * *")


def ensure_rnd_schedule(conn: Connection, tenant_id: UUID, now: datetime) -> None:
    """رصد الإشارات يبدأ مع أول عتبات معتمدة للجهة (T-209)."""
    hour = int(load_defaults()["maturity.schedule.signal_hour"].value)
    ensure_schedule(conn, tenant_id, SIGNALS, NoPayload(), now=now, cron=f"0 {hour} * * *")

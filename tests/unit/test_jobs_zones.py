"""T-024: cron بمنطقة IANA (Q-66): القاهرة بتوقيت صيفي، والرياض ودبي بلا توقيت صيفي (DS-10.R010).

تحويلات القاهرة في 2026 من قاعدة tzdata: بدء الصيفي 24 أبريل 00:00 ← 01:00 (فجوة ساعة)،
ونهايته 29 أكتوبر 24:00 ← 23:00 (الساعة 23 مكررة).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import tzdata

from app.audit.jobs import CronExpression, ZoneError, load_zone
from app.audit.jobs.schedules import missed_slots, next_slot

CAIRO = load_zone("Africa/Cairo")


def at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def slots(expression: str, after: datetime, until: datetime, zone: str) -> list[datetime]:
    return list(CronExpression.parse(expression).slots(after, until, load_zone(zone)))


def test_zone_database_comes_from_the_tzdata_package():
    assert tzdata.IANA_VERSION
    assert str(load_zone("Asia/Riyadh")) == "Asia/Riyadh"


def test_six_am_in_cairo_stays_six_am_local_across_dst():
    winter = slots("0 6 * * *", at(2026, 4, 22, 12), at(2026, 4, 25, 12), "Africa/Cairo")
    assert winter == [at(2026, 4, 23, 4), at(2026, 4, 24, 3), at(2026, 4, 25, 3)]
    autumn = slots("0 6 * * *", at(2026, 10, 28, 12), at(2026, 10, 31, 12), "Africa/Cairo")
    assert autumn == [at(2026, 10, 29, 3), at(2026, 10, 30, 4), at(2026, 10, 31, 4)]


def test_cairo_spring_forward_runs_a_missing_time_at_the_first_valid_instant():
    # 00:30 لا يوجد يوم 24 أبريل: يُنفذ عند 01:00 بالتوقيت الصيفي (22:00 UTC)
    daily = slots("30 0 * * *", at(2026, 4, 22, 12), at(2026, 4, 25, 12), "Africa/Cairo")
    assert daily == [at(2026, 4, 22, 22, 30), at(2026, 4, 23, 22), at(2026, 4, 24, 21, 30)]
    # أربعة مواعيد في الفجوة تصير موعداً واحداً
    quarter = slots("*/15 0 * * *", at(2026, 4, 23, 12), at(2026, 4, 24, 12), "Africa/Cairo")
    assert quarter == [at(2026, 4, 23, 22)]


def test_cairo_fall_back_runs_a_repeated_time_once_at_its_first_occurrence():
    # 23:30 يوم 29 أكتوبر يرد مرتين: 20:30 UTC (+03) ثم 21:30 UTC (+02)؛ الأول وحده
    daily = slots("30 23 * * *", at(2026, 10, 28, 12), at(2026, 10, 31, 0), "Africa/Cairo")
    assert daily == [at(2026, 10, 28, 20, 30), at(2026, 10, 29, 20, 30), at(2026, 10, 30, 21, 30)]
    hour = slots("*/30 23 29 10 *", at(2026, 10, 29, 12), at(2026, 10, 30, 0), "Africa/Cairo")
    assert hour == [at(2026, 10, 29, 20), at(2026, 10, 29, 20, 30)]


@pytest.mark.parametrize(("zone", "utc_hour"), [("Asia/Riyadh", 3), ("Asia/Dubai", 2)])
def test_zones_without_dst_keep_a_fixed_offset_all_year(zone, utc_hour):
    for month in range(1, 13):
        after = at(2026, month, 1)
        expected = at(2026, month, 1, utc_hour)
        assert CronExpression.parse("0 6 * * *").next_after(after, load_zone(zone)) == expected


def test_default_zone_is_utc_and_unchanged():
    assert CronExpression.parse("0 6 * * *").next_after(at(2026, 4, 24)) == at(2026, 4, 24, 6)


def test_schedule_helpers_pass_the_zone_to_cron():
    assert next_slot("0 6 * * *", None, at(2026, 1, 1), at(2026, 1, 1), CAIRO) == at(2026, 1, 1, 4)
    first = at(2026, 4, 23, 4)
    recent = missed_slots("0 6 * * *", None, first, first, at(2026, 4, 26), 3, CAIRO)
    assert recent == [at(2026, 4, 23, 4), at(2026, 4, 24, 3), at(2026, 4, 25, 3)]
    # الفاصل الثابت لا يتأثر بالمنطقة
    assert next_slot(None, 60, at(2026, 1, 1), at(2026, 1, 1), CAIRO) == at(2026, 1, 1, 0, 1)


@pytest.mark.parametrize(
    "name", ["Mars/Olympus", "Cairo", "africa/cairo", "", "../etc/passwd", "UTC+3", None, 3]
)
def test_invalid_zone_names_are_rejected(name):
    with pytest.raises(ZoneError):
        load_zone(name)

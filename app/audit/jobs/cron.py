"""تعبيرات cron بخمسة حقول بمنطقة IANA، حتمية وبلا مكتبة cron (C13، DS-10.R010؛ T-008b، T-024).

لماذا بلا مكتبة: C13 يحتاج "cron مخزن" بالمواعيد اليومية والأسبوعية (M04.L052: "يومياً الساعة 6"،
"كل يوم خميس")؛ مجموعة فرعية صغيرة من الصيغة القياسية تكفيه دون تبعية جديدة (Q-04).

الصيغة: ``دقيقة ساعة يوم_الشهر شهر يوم_الأسبوع``. لكل حقل: ``*`` أو ``N`` أو ``A-B``، مع ``/S``
اختيارياً بعد ``*`` أو المدى، وقوائم بالفاصلة. يوم الأسبوع 0–6 (0 الأحد، و 7 الأحد أيضاً).
لا أسماء (MON/JAN) ولا ``L`` و ``W`` و ``#`` و ``?`` ولا ثوانٍ.

دلالة اليومين كـ Vixie cron: إن قُيّد يوم الشهر ويوم الأسبوع معاً فيكفي تطابق أحدهما، وإلا وجب
تطابق المقيَّد منهما. المواعيد بدقة الدقيقة.

**المنطقة الزمنية (Q-66، T-024):** التعبير يُقيَّم بالوقت المحلي لمنطقة IANA بـ ``zoneinfo``، وبيانات
المناطق من حزمة ``tzdata`` (Q-04) فتعمل على الصورة النحيفة و Windows. ``6 صباحاً`` في القاهرة تبقى
6 صباحاً بالتوقيت المحلي صيفاً وشتاءً. عند تغيير الساعة:
- **وقت غير موجود** (تقديم الساعة، مثل 00:30 في القاهرة يوم بدء الصيفي): يُنفذ عند أول لحظة صالحة
  بعده، أي لحظة التحويل نفسها (01:00 بالتوقيت الجديد). المواعيد المتعددة في الفجوة تصير موعداً واحداً.
- **وقت مكرر** (تأخير الساعة): يُنفذ مرة واحدة عند وروده الأول (``fold=0``)، ويُتخطى تكراره.
المواعيد المعادة دائماً بتوقيت UTC.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from functools import cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

# أطول مدة بين موعدين ممكنين: 29 فبراير قد يغيب ثماني سنوات (2096 ← 2104).
SEARCH_HORIZON_DAYS = 366 * 8 + 2
_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
_NAMES = ("الدقيقة", "الساعة", "يوم الشهر", "الشهر", "يوم الأسبوع")


class CronError(ValueError):
    """تعبير cron غير صالح أو لا يتحقق أبداً."""


class ZoneError(CronError):
    """اسم منطقة زمنية ليس في قاعدة IANA."""


@cache
def _zone_names() -> frozenset[str]:
    return frozenset(available_timezones())


def load_zone(name: str) -> ZoneInfo:
    """منطقة IANA بالاسم (مثل ``Africa/Cairo``)؛ ما ليس في قاعدة المناطق يُرفض."""
    if not isinstance(name, str) or name not in _zone_names():
        raise ZoneError(f"منطقة زمنية غير معروفة في قاعدة IANA: {name!r}")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:  # pragma: no cover - القائمة تسبقه
        raise ZoneError(f"منطقة زمنية غير معروفة في قاعدة IANA: {name!r}") from exc


def _instant(local: datetime, zone: tzinfo) -> datetime:
    """لحظة UTC لوقت محلي بلا منطقة: المكرر عند وروده الأول، وغير الموجود عند أول لحظة صالحة."""
    first = local.replace(tzinfo=zone, fold=0).astimezone(UTC)
    if first.astimezone(zone).replace(tzinfo=None) == local:
        return first
    # فجوة تقديم الساعة: لحظة التحويل بين تفسيري الوقت بالإزاحتين، ببحث ثنائي بالثواني.
    other = local.replace(tzinfo=zone, fold=1).astimezone(UTC)
    low, high = sorted((first, other))
    after_offset = high.astimezone(zone).utcoffset()
    lo, hi = 0, int((high - low).total_seconds())
    while lo < hi:
        mid = (lo + hi) // 2
        if (low + timedelta(seconds=mid)).astimezone(zone).utcoffset() == after_offset:
            hi = mid
        else:
            lo = mid + 1
    return low + timedelta(seconds=lo)


def _number(text: str, low: int, high: int, name: str) -> int:
    if not text.isdigit():
        raise CronError(f"قيمة غير صالحة في حقل {name}: {text!r}")
    value = int(text)
    if not low <= value <= high:
        raise CronError(f"قيمة خارج المدى {low}–{high} في حقل {name}: {value}")
    return value


def _field(text: str, low: int, high: int, name: str) -> frozenset[int]:
    values: set[int] = set()
    for part in text.split(","):
        base, _, step_text = part.partition("/")
        step = _number(step_text, 1, high, name) if step_text else 1
        if base == "*":
            start, end = low, high
        elif "-" in base:
            first, _, last = base.partition("-")
            start, end = _number(first, low, high, name), _number(last, low, high, name)
            if start > end:
                raise CronError(f"مدى معكوس في حقل {name}: {base!r}")
        else:
            start = _number(base, low, high, name)
            end = high if step_text else start
        values.update(range(start, end + 1, step))
    return frozenset(values)


@dataclass(frozen=True)
class CronExpression:
    text: str
    minutes: tuple[int, ...]
    hours: tuple[int, ...]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    day_restricted: bool
    weekday_restricted: bool

    @classmethod
    def parse(cls, text: str) -> CronExpression:
        fields = text.split()
        if len(fields) != 5:
            raise CronError(f"تعبير cron يحتاج خمسة حقول بالضبط: {text!r}")
        parsed = [
            _field(field, low, high, name)
            for field, (low, high), name in zip(fields, _RANGES, _NAMES, strict=True)
        ]
        weekdays = frozenset(day % 7 for day in parsed[4])
        expression = cls(
            text=" ".join(fields),
            minutes=tuple(sorted(parsed[0])),
            hours=tuple(sorted(parsed[1])),
            days=parsed[2],
            months=parsed[3],
            weekdays=weekdays,
            day_restricted=fields[2] != "*",
            weekday_restricted=fields[4] != "*",
        )
        expression.next_after(datetime(2000, 1, 1, tzinfo=UTC))  # يرفض ما لا يتحقق أبداً
        return expression

    def _day_matches(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        in_month = day.day in self.days
        in_week = (day.isoweekday() % 7) in self.weekdays
        if self.day_restricted and self.weekday_restricted:
            return in_month or in_week
        return in_month and in_week

    def slots(self, after: datetime, until: datetime, zone: tzinfo = UTC) -> Iterator[datetime]:
        """المواعيد بالترتيب في المدى (after, until] بتوقيت UTC، والتعبير بالوقت المحلي لـ ``zone``.

        الأوقات المحلية بترتيبها تعطي لحظات غير متناقصة (المكرر بوروده الأول، والفجوة عند نهايتها)،
        فيكفي تخطي ما لا يتقدم على آخر موعد.
        """
        _require_aware(after)
        _require_aware(until)
        after, until = after.astimezone(UTC), until.astimezone(UTC)
        day, last_day = after.astimezone(zone).date(), until.astimezone(zone).date()
        last = after
        while day <= last_day:
            if self._day_matches(day):
                for hour in self.hours:
                    for minute in self.minutes:
                        local = datetime(day.year, day.month, day.day, hour, minute)
                        slot = _instant(local, zone)
                        if slot > until:
                            return
                        if slot > last:
                            last = slot
                            yield slot
            day += timedelta(days=1)

    def next_after(self, after: datetime, zone: tzinfo = UTC) -> datetime:
        """أول موعد بعد ``after`` تماماً."""
        horizon = after + timedelta(days=SEARCH_HORIZON_DAYS)
        for slot in self.slots(after, horizon, zone):
            return slot
        raise CronError(f"تعبير cron لا يتحقق أبداً: {self.text!r}")


def _require_aware(moment: datetime) -> None:
    if moment.tzinfo is None:
        raise ValueError("الوقت يجب أن يحمل منطقة زمنية")

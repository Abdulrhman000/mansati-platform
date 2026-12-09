"""تعبيرات cron بخمسة حقول بتوقيت UTC، حتمية وبلا مكتبة (C13، DS-10.R010؛ T-008b).

لماذا بلا مكتبة: C13 يحتاج "cron مخزن" بالمواعيد اليومية والأسبوعية (M04.L052: "يومياً الساعة 6"،
"كل يوم خميس")؛ مجموعة فرعية صغيرة من الصيغة القياسية تكفيه دون تبعية جديدة (Q-04).

الصيغة: ``دقيقة ساعة يوم_الشهر شهر يوم_الأسبوع``. لكل حقل: ``*`` أو ``N`` أو ``A-B``، مع ``/S``
اختيارياً بعد ``*`` أو المدى، وقوائم بالفاصلة. يوم الأسبوع 0–6 (0 الأحد، و 7 الأحد أيضاً).
لا أسماء (MON/JAN) ولا ``L`` و ``W`` و ``#`` و ``?`` ولا ثوانٍ.

دلالة اليومين كـ Vixie cron: إن قُيّد يوم الشهر ويوم الأسبوع معاً فيكفي تطابق أحدهما، وإلا وجب
تطابق المقيَّد منهما. المواعيد بدقة الدقيقة وبتوقيت UTC (المنطقة الزمنية للمستأجر سؤال مفتوح).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

# أطول مدة بين موعدين ممكنين: 29 فبراير قد يغيب ثماني سنوات (2096 ← 2104).
SEARCH_HORIZON_DAYS = 366 * 8 + 2
_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
_NAMES = ("الدقيقة", "الساعة", "يوم الشهر", "الشهر", "يوم الأسبوع")


class CronError(ValueError):
    """تعبير cron غير صالح أو لا يتحقق أبداً."""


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

    def slots(self, after: datetime, until: datetime) -> Iterator[datetime]:
        """المواعيد بالترتيب في المدى (after, until] بتوقيت UTC."""
        _require_aware(after)
        _require_aware(until)
        after, until = after.astimezone(UTC), until.astimezone(UTC)
        day = after.date()
        while datetime(day.year, day.month, day.day, tzinfo=UTC) <= until:
            if self._day_matches(day):
                for hour in self.hours:
                    for minute in self.minutes:
                        slot = datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)
                        if slot > until:
                            return
                        if slot > after:
                            yield slot
            day += timedelta(days=1)

    def next_after(self, after: datetime) -> datetime:
        """أول موعد بعد ``after`` تماماً."""
        horizon = after + timedelta(days=SEARCH_HORIZON_DAYS)
        for slot in self.slots(after, horizon):
            return slot
        raise CronError(f"تعبير cron لا يتحقق أبداً: {self.text!r}")


def _require_aware(moment: datetime) -> None:
    if moment.tzinfo is None:
        raise ValueError("الوقت يجب أن يحمل منطقة زمنية")

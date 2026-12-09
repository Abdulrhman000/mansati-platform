"""إخفاء البيانات الشخصية قبل أي محول ``hosted_public`` (C9، T-025a؛ DS-11.R003، DS-11.R002).

DS-11.R003: "قبل إرسال أي نص إلى مزود نموذج خارجي، يجب أن يقوم Input Guardrail بتشفير أو حجب أرقام
الهوية الوطنية، الإقامات، الآيبان، وأرقام الجوال"؛ ويضيف T-025 البريد الإلكتروني.

**كواشف حتمية بلا تعلم آلي:**
- ``ID``: الهوية الوطنية السعودية والإقامة (10 أرقام تبدأ بـ 1 أو 2، وخانة تحقق Luhn)، والهوية
  الإماراتية (784-YYYY-NNNNNNN-N، و Luhn على 15 رقماً)، والرقم القومي المصري (14 رقماً: قرن 2 أو 3،
  وتاريخ ميلاد صالح، ورمز محافظة معروف؛ خوارزمية خانة التحقق غير منشورة فلا تُفحص)؛
- ``IBAN``: ISO 13616 (باقي القسمة على 97 يساوي 1)، بطول الدولة للسعودية والإمارات ومصر،
  وبين 15 و 34 لغيرها، مع مسافات اختيارية كل أربعة؛
- ``PHONE``: الجوال السعودي (+966 أو 00966 أو 05) والإماراتي (+971 أو 00971 أو 05) والمصري (+20 أو
  0020 أو 01[0125])، بمسافة أو شرطة اختيارية بين الأرقام؛
- ``EMAIL``.

**الأرقام:** الهندية العربية (٠-٩) والفارسية الشرقية (۰-۹) تُوحَّد إلى 0-9 قبل المطابقة، حرفاً بحرف
فتبقى المواضع كما هي ويُستبدل المقطع في النص الأصلي.

**خانة التحقق شرط:** رقم بشكل الهوية أو IBAN وخانته خاطئة لا يُخفى، لأن إخفاء الأرقام العشوائية يفسد
الأرقام المسندة إلى أدلة (CLAUDE.md §3.1).

**الربط:** كل قيمة تُستبدل بعنصر نائب ثابت داخل الاستدعاء (``[ID_1]``، ``[IBAN_1]``...؛ القيمة نفسها
تأخذ العنصر نفسه). الربط في الذاكرة فقط داخل ``PiiVault``: لا يظهر في ``repr``، ولا يُسجَّل، ولا يُحفظ.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

PiiKind = Literal["ID", "IBAN", "PHONE", "EMAIL"]

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_IBAN_LENGTHS = {"SA": 24, "AE": 23, "EG": 29}
_EG_GOVERNORATES = frozenset(
    {1, 2, 3, 4, 11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 28, 29}
    | {31, 32, 33, 34, 35, 88}
)
_SEP = "[ -]?"


def normalize_digits(text: str) -> str:
    """الأرقام العربية الهندية والشرقية إلى 0-9، حرفاً بحرف (الطول والمواضع ثابتة)."""
    return text.translate(_DIGITS)


def _compact(value: str) -> str:
    return re.sub("[ -]", "", value).upper()


def luhn_valid(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def iban_valid(compact: str) -> bool:
    """ISO 13616: نقل أول أربعة إلى الآخر، وتحويل الحروف إلى 10-35، والباقي على 97 يساوي 1."""
    if not 15 <= len(compact) <= 34 or not re.fullmatch("[A-Z]{2}[0-9]{2}[A-Z0-9]+", compact):
        return False
    expected = _IBAN_LENGTHS.get(compact[:2])
    if expected is not None and len(compact) != expected:
        return False
    rearranged = compact[4:] + compact[:4]
    return int("".join(str(int(c, 36)) for c in rearranged)) % 97 == 1


def egyptian_id_valid(digits: str) -> bool:
    century = {"2": 1900, "3": 2000}.get(digits[0])
    if century is None or int(digits[7:9]) not in _EG_GOVERNORATES:
        return False
    try:
        date(century + int(digits[1:3]), int(digits[3:5]), int(digits[5:7]))
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class _Detector:
    kind: PiiKind
    pattern: re.Pattern[str]
    valid: Callable[[str], bool]


_EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
_DETECTORS = (
    _Detector("EMAIL", re.compile(_EMAIL), lambda _: True),
    _Detector("ID", re.compile(r"(?<![0-9])784[- ]?[0-9]{4}[- ]?[0-9]{7}[- ]?[0-9](?![0-9])"),
              lambda v: luhn_valid(_compact(v))),
    _Detector("ID", re.compile(r"(?<![0-9])[12][0-9]{9}(?![0-9])"), luhn_valid),
    _Detector("ID", re.compile(r"(?<![0-9])[23][0-9]{13}(?![0-9])"), egyptian_id_valid),
    _Detector("PHONE", re.compile(
        rf"(?<![0-9+])(?:(?:\+|00)(?:966|971){_SEP}5(?:{_SEP}[0-9]){{8}}"
        rf"|(?:\+|00)20{_SEP}1[0125](?:{_SEP}[0-9]){{8}}"
        rf"|05[0-9](?:{_SEP}[0-9]){{7}}|01[0125](?:{_SEP}[0-9]){{8}})(?![0-9])"
    ), lambda _: True),
)  # fmt: skip
_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2}[0-9]{2}(?: ?[A-Za-z0-9]){11,30}")


@dataclass(frozen=True)
class PiiMatch:
    kind: PiiKind
    start: int
    end: int
    value: str  # بصيغته الموحدة؛ لا تُسجَّل

    def __repr__(self) -> str:
        return f"PiiMatch({self.kind}, {self.start}, {self.end})"


def _iban_matches(text: str) -> Iterator[PiiMatch]:
    """أطول بادئة صالحة من المرشح، فلا تُبتلع كلمة لاتينية كبيرة بعد IBAN مفصول بمسافات."""
    for found in _IBAN.finditer(text):
        positions = [i for i in range(found.start(), found.end()) if text[i] != " "]
        compact = "".join(text[i] for i in positions).upper()
        for length in range(len(compact), 14, -1):
            if iban_valid(compact[:length]):
                yield PiiMatch("IBAN", found.start(), positions[length - 1] + 1, compact[:length])
                break


def find_pii(text: str) -> list[PiiMatch]:
    """المطابقات غير المتداخلة مرتبة؛ عند التداخل يُقدَّم الأبكر ثم الأطول."""
    normalized = normalize_digits(text)
    found = list(_iban_matches(normalized))
    for detector in _DETECTORS:
        for hit in detector.pattern.finditer(normalized):
            if detector.valid(hit.group()):
                found.append(PiiMatch(detector.kind, hit.start(), hit.end(), _compact(hit.group())))
    found.sort(key=lambda m: (m.start, -(m.end - m.start)))
    chosen: list[PiiMatch] = []
    for match in found:
        if not chosen or match.start >= chosen[-1].end:
            chosen.append(match)
    return chosen


class PiiVault:
    """ربط العناصر النائبة بقيمها لاستدعاء واحد، في الذاكرة فقط (لا ``repr`` ولا حفظ)."""

    __slots__ = ("_by_value", "_counts")

    def __init__(self) -> None:
        self._by_value: dict[tuple[PiiKind, str], str] = {}
        self._counts: dict[PiiKind, int] = {}

    def placeholder(self, kind: PiiKind, value: str) -> str:
        key = (kind, value.lower() if kind == "EMAIL" else value)
        if key not in self._by_value:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            self._by_value[key] = f"[{kind}_{self._counts[kind]}]"
        return self._by_value[key]

    @property
    def counts(self) -> Mapping[PiiKind, int]:
        """عدد القيم المخفاة لكل نوع، بلا القيم."""
        return dict(self._counts)

    def __repr__(self) -> str:
        return f"PiiVault({sum(self._counts.values())} masked)"

    __str__ = __repr__


def mask_text(text: str, vault: PiiVault) -> str:
    parts, cursor = [], 0
    for match in find_pii(text):
        parts += [text[cursor : match.start], vault.placeholder(match.kind, match.value)]
        cursor = match.end
    parts.append(text[cursor:])
    return "".join(parts)


def mask_messages(
    messages: Sequence[Mapping[str, str]],
) -> tuple[list[dict[str, str]], PiiVault]:
    """نسخة مخفاة من الرسائل وربطها؛ الأصل لا يتغير. ربط واحد لكل الرسائل."""
    vault = PiiVault()
    masked = [{**message, "content": mask_text(message["content"], vault)} for message in messages]
    return masked, vault

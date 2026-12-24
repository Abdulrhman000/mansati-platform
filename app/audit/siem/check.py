"""فاحص المستقبل: يقرأ ما وصل SIEM ويقول ما نقص وما تغيّر وما تكرر (C10، T-210؛ CR-003 §6).

ملف واحد بالمكتبة القياسية وحدها، يُنسخ إلى طرف المستقبل ويعمل بلا المنصة:

    python check.py <ملف الأسطر> [--from SEQ] [--head SEQ:HASH]

المدخل سطر لكل رسالة كما حفظها SIEM؛ يُقرأ من ``CEF:0|MANSATI|`` وما قبله يُتجاهل.

**ما يثبته:** تجزئة كل حدث وصل نصه كاملاً تطابق نصه، وحقول البحث تطابقه (إلا عنوان
المصدر)، وكل حدث يشير إلى تجزئة سابقه، ولا تسلسل ناقصاً بين أول ما وصل وآخره.

**ما لا يثبته:**
- ما قبل أول حدث وصل. ``--from`` يذكر التسلسل المتوقع أولاً.
- نقصاً في الذيل بعد آخر ما وصل. ``--head`` يقارن بآخر موضع تعرضه المنصة.
- حدثاً حُذف نصه لطوله (``mansatiCut=event``): رابطه يُفحص، ومحتواه لا.
- أن أحداً لم يعد كتابة كل ما بعد نقطة: التجزئة بلا مفتاح سري. إثبات ذلك في التصدير الموقّع
  (``GET /audit/export``)، وهو المرجع عند الخلاف.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

MARK = "CEF:0|MANSATI|"
HEADER_FIELDS = 7
GENESIS = "0" * 64
_SHORTENED = {"suid", "cs5", "cs6"}
"""الحقول التي قد تقصها المنصة؛ غيرها لا يُعفى ولو ذكره ``mansatiCut``."""
_LINKED = ("cn1", "externalId", "cs1", "cs2", "cs3")


@dataclass
class Report:
    """نتيجة سلسلة مستأجر واحد."""

    received: int = 0
    events: int = 0
    first_seq: int | None = None
    last_seq: int | None = None
    duplicates: list[int] = field(default_factory=list)
    gaps: list[tuple[int, int]] = field(default_factory=list)
    altered: list[tuple[int, str]] = field(default_factory=list)
    link_only: list[int] = field(default_factory=list)

    @property
    def sound(self) -> bool:
        return not self.gaps and not self.altered


def _split(text: str, mark: str) -> list[int]:
    """مواضع ``mark`` غير المهرَّبة."""
    found, skip = [], False
    for index, char in enumerate(text):
        if skip:
            skip = False
        elif char == "\\":
            skip = True
        elif char == mark:
            found.append(index)
    return found


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", lambda m: m[1], text)


def parse(line: str) -> dict[str, str] | None:
    """حقول امتداد CEF، أو ``None`` إن لم يكن السطر رسالة من المنصة."""
    start = line.find(MARK)
    if start < 0:
        return None
    body = line[start:].rstrip("\r\n")
    bars = _split(body, "|")
    if len(bars) < HEADER_FIELDS:
        return None
    text = body[bars[HEADER_FIELDS - 1] + 1 :]
    keys = []
    for at in _split(text, "="):
        start = text.rfind(" ", 0, at) + 1
        if text[start:at].isalnum():
            keys.append((start, at))
    found = {}
    for index, (start, at) in enumerate(keys):
        end = keys[index + 1][0] - 1 if index + 1 < len(keys) else len(text)
        found[text[start:at]] = _unescape(text[at + 1 : end])
    return found if all(name in found for name in _LINKED) and found["cn1"].isdigit() else None


def _canonical(event: object) -> bytes:
    return json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _content(row: dict[str, str]) -> str | None:
    """سبب اختلاف الرسالة عن نفسها، أو ``None``."""
    try:
        event = json.loads(row["mansatiEvent"])
        stated = event.pop("hash")
        actual = hashlib.sha256(event["prev_hash"].encode() + _canonical(event)).hexdigest()
        shown = {
            "cn1": str(event["seq"]), "externalId": event["id"], "cs1": event["prev_hash"],
            "cs2": stated, "cs3": event["tenant_id"], "act": event["action"],
            "outcome": event["outcome"], "suid": event["actor"]["id"],
            "cs4": event["actor"]["type"], "cs6": event["actor"].get("agent_id") or "",
            "cs5": f"{event['resource']['type']}:{event['resource'].get('id') or ''}",
            "rt": str(int(datetime.fromisoformat(event["occurred_at"]).timestamp() * 1000)),
        }  # fmt: skip
    except (ValueError, KeyError, TypeError, AttributeError):
        return "unreadable"
    if actual != stated:
        return "hash"
    cut = _SHORTENED & set(row.get("mansatiCut", "").split(","))
    if any(row.get(name) != value for name, value in shown.items() if name not in cut):
        return "fields"
    return None


def _chain(rows: list[dict[str, str]], first: int | None) -> Report:
    report = Report(received=len(rows))
    by_seq: dict[int, dict[str, str]] = {}
    for row in rows:
        seq = int(row["cn1"])
        reason = _content(row) if "mansatiEvent" in row else None
        if reason is not None:
            report.altered.append((seq, reason))
        known = by_seq.get(seq)
        if known is None:
            by_seq[seq] = row
        elif known == row:
            report.duplicates.append(seq)
        else:
            report.altered.append((seq, "conflict"))
    order = sorted(by_seq)
    report.events, report.first_seq, report.last_seq = len(order), order[0], order[-1]
    report.link_only = [s for s in order if "mansatiEvent" not in by_seq[s]]
    if first is not None and order[0] > first:
        report.gaps.append((first, order[0] - 1))
    if order[0] == 1 and by_seq[1]["cs1"] != GENESIS:
        report.altered.append((1, "link"))
    for before, seq in zip(order, order[1:], strict=False):
        if seq != before + 1:
            report.gaps.append((before + 1, seq - 1))
        elif by_seq[seq]["cs1"] != by_seq[before]["cs2"]:
            report.altered.append((seq, "link"))
    return report


def check(
    lines: Iterable[str], first: int | None = None, head: tuple[int, str] | None = None
) -> tuple[dict[str, Report], int]:
    """تقرير لكل مستأجر، وعدد الأسطر التي ليست رسائل مقروءة."""
    tenants: dict[str, list[dict[str, str]]] = {}
    unread = 0
    for line in lines:
        if not line.strip():
            continue
        row = parse(line)
        if row is None:
            unread += 1
        else:
            tenants.setdefault(row["cs3"], []).append(row)
    reports = {tenant: _chain(rows, first) for tenant, rows in sorted(tenants.items())}
    if head is not None:
        for tenant, report in reports.items():
            hashes = {r["cs2"] for r in tenants[tenant] if int(r["cn1"]) == head[0]}
            last = report.last_seq or 0
            if last < head[0]:
                report.gaps.append((last + 1, head[0]))
            elif hashes and hashes != {head[1]}:
                report.altered.append((head[0], "head"))
    return reports, unread


REASONS = {
    "hash": "النص لا يطابق تجزئته", "fields": "حقول الرسالة تخالف نص الحدث",
    "unreadable": "نص الحدث لا يُقرأ", "conflict": "رسالتان مختلفتان بالتسلسل نفسه",
    "link": "لا يشير إلى تجزئة سابقه", "head": "لا يطابق التجزئة التي تعرضها المنصة",
}  # fmt: skip


def _head(text: str) -> tuple[int, str]:
    seq, _, value = text.partition(":")
    if not seq.isdigit() or not re.fullmatch("[0-9a-f]{64}", value):
        raise argparse.ArgumentTypeError("SEQ:HASH")
    return int(seq), value


def main(argv: list[str]) -> int:
    """0 إن لم يظهر خلل، و 1 إن ظهر أو لم تُقرأ رسالة أو بقي سطر لا يُقرأ."""
    parser = argparse.ArgumentParser(description="فحص أحداث تدقيق منصتي كما وصلت SIEM")
    parser.add_argument("file")
    parser.add_argument("--from", dest="first", type=int)
    parser.add_argument("--head", type=_head)
    options = parser.parse_args(argv)
    with open(options.file, encoding="utf-8", errors="replace", newline="\n") as source:
        reports, unread = check(source, options.first, options.head)
    if not reports:
        print("لا رسالة من المنصة في الملف")
        return 1
    if len(reports) > 1 and (options.first is not None or options.head is not None):
        print("في الملف أكثر من جهة؛ --from و --head لجهة واحدة")
        return 1
    for tenant, r in reports.items():
        print(f"الجهة {tenant}: {r.events} حدثاً من {r.first_seq} إلى {r.last_seq}،"
              f" ومكرر {len(r.duplicates)}")  # fmt: skip
        for low, high in r.gaps:
            print(f"  ناقص: {low} إلى {high}")
        for seq, reason in r.altered:
            print(f"  خلل عند {seq}: {REASONS[reason]}")
        if r.link_only:
            print(f"  فُحص الرابط وحده لا المحتوى: {len(r.link_only)} حدثاً")
    if unread:
        print(f"أسطر لم تُقرأ: {unread}")
    print("الفحص لا يثبت ما قبل أول حدث ولا ما بعد آخره؛ الإثبات الكامل في التصدير الموقّع.")
    return 0 if unread == 0 and all(r.sound for r in reports.values()) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))

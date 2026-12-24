"""فحص A1 على التقرير الناتج نفسه (C27، T-207؛ ADR-004): لكل رقم حاشية تصل إلى سجل قرار.

فوق ``FileCheck`` (معرّف من السجل، أو رقم بدليله): الرقم المحسوب لا يوجد في دليل بعينه، فيُقبل بحاشية
``[F-n]`` وحدها. لكل حاشية صف في درج الإثبات يحمل الرقم نفسه، وسجلات قراره، وأدلة كلها معتمدة الآن؛
والرقم يُعاد جمعه من السجلات كما تُقرأ وقت الفحص. مخالفة واحدة ترفض الملف كله.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any
from uuid import UUID

from app.drafting.api import EvidenceLookup
from app.reports.export.check import FileCheck, Problem, docx_annex, parse_part, styled
from app.reports.export.docx import NOTE_STYLE, W
from app.reports.export.ooxml import digits
from app.reports.premium.story import Figure, at, rounded

DRAWER_HEAD = "الحاشية"
_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_LABEL = re.compile(r"\[(F-[0-9]+)\]")
_EVIDENCE = re.compile(r"\[(EV-[0-9]+)\]")
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
Records = Callable[[UUID], Mapping[str, Any]]
"""سجل القرار من القاعدة: ``inputs`` و ``output``."""


class ReportCheck(FileCheck):
    def __init__(
        self, tenant_id: UUID, lookup: EvidenceLookup, known: set[str],
        figures: Sequence[Figure], records: Records,
    ) -> None:  # fmt: skip
        super().__init__(tenant_id, lookup, known)
        self._figures = {f.label: f for f in figures}
        self._records = records

    def report(self, data: bytes) -> list[Problem]:
        return self.docx(data) + self._drawer(data) + [
            Problem("figure_not_in_record", "الرقم لا يطابق سجل قراره", f.claim_ar)
            for f in self._figures.values() if not self._recorded(f)
        ]  # fmt: skip

    def _own(self, node: Any) -> list[Problem] | None:
        """فقرة فيها حاشية رقم: قبل كل حاشية رقم واحد هو رقمها، ولا رقم بعدها."""
        parts = styled(node)
        if not any(style == NOTE_STYLE for _, style in parts):
            return None
        problems, text = [], ""
        for part, style in parts:
            if style != NOTE_STYLE:
                text += part
                continue
            label = _LABEL.fullmatch(part)
            figure = self._figures.get(label[1]) if label else None
            if figure is None or _numbers(text) != [Decimal(figure.shown)]:
                problems.append(Problem("figure_mismatch", "رقم لا يطابق حاشيته", text + part))
            text = ""
        if _numbers(text):
            problems.append(Problem("number_without_note", "رقم بلا حاشية مصدر", text))
        return problems

    def _drawer(self, data: bytes) -> list[Problem]:
        """صف لكل حاشية: رقمها، وسجلات قرارها، وأدلتها كما في الملحق."""
        with zipfile.ZipFile(BytesIO(data)) as archive:
            document = parse_part(archive, "word/document.xml")
        annex, rows = docx_annex(document), {}
        for table in document.iter(f"{{{W}}}tbl"):
            cells = [["".join(t for t, _ in styled(c)) for c in row.iter(f"{{{W}}}tc")]
                     for row in table.iter(f"{{{W}}}tr")]  # fmt: skip
            if cells and cells[0][0] == DRAWER_HEAD:
                rows = {row[0]: row for row in cells[1:]}
        problems = []
        for label, f in self._figures.items():
            row = rows.pop(label, None)
            cited = [] if row is None else [annex.get(e) for e in _EVIDENCE.findall(row[5])]
            if (
                row is None
                or not f.evidence
                or cited != list(f.evidence)
                or set(_UUID.findall(row[4])) != {str(t.record_id) for t in f.terms}
            ):
                problems.append(Problem("drawer_incomplete", "صف درج الإثبات ناقص", f.claim_ar))
        return problems + [Problem("drawer_unknown", "صف في درج الإثبات بلا رقم", r) for r in rows]

    def _recorded(self, f: Figure) -> bool:
        try:
            values = [rounded(at(self._records(t.record_id), t.path) * f.factor, f.places)
                      for t in f.terms]  # fmt: skip
        except (KeyError, IndexError, TypeError, ValueError, LookupError, InvalidOperation):
            return False
        return bool(values) and sum(values, Decimal(0)) == f.value


def _numbers(text: str) -> list[Decimal]:
    return [Decimal(n) for n in _NUMBER.findall(digits(text, "western"))]

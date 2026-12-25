"""فحص A1 على الملف الناتج نفسه (C8، T-113؛ CLAUDE.md §3.1، DS-10.R018).

يفتح البايتات التي ستُسلَّم ويقرأ نصها من XML، لا من مدخلات الكاتب. كل نص فيه رقم واحد من اثنين:
- **نص حر:** يمر بالمدقق الرقمي نفسه (``NumericAuditor``) بعد رد كل مرجع ``[EV-n]`` إلى معرّف
  دليله من ملحق الملف؛ فرقم بلا دليل معتمد، أو قيمته لا تطابق دليله، يرفض الملف.
- **معرّف من السجل** (``known``: رمز بند، أو عنوانه، أو معرّف، أو بصمة، أو تاريخ، أو استشهاد بمرجع):
  يُقبل إن طابق النص كله حرفياً. رقم داخل جملة لا يُقبل بهذا الطريق [افتراض].

وفي الجداول الحسابية: رقم خلية يلزمه في صفه دليل معتمد، والمعادلة يُعاد حسابها من خلايا الملف. وكل
دليل مذكور في الملحق أو في عمود الأدلة يجب أن يكون معتمداً وصالحاً للإسناد الآن.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from lxml import etree

from app.drafting.api import NOT_USABLE, EvidenceLookup, NumericAuditor, find_numbers
from app.reports.export.docx import REF_STYLE, W
from app.reports.export.ooxml import clean
from app.reports.export.xlsx import S, defuse

ANNEX_HEAD = "المرجع"
EVIDENCE_HEAD = "معرّفات الأدلة المعتمدة"
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_REF = re.compile(r"\[(EV-[0-9]+)\]")
_DIGIT = re.compile(r"[0-9٠-٩۰-۹]")
_COUNT = re.compile(
    r"""(COUNTA|COUNTIF)\('([^']+)'!\$([A-Z])\$([0-9]+):\$\3\$([0-9]+)(?:,"([^"]*)")?\)"""
)
_NUMBER_AR = {
    "PC-003": "الدليل المُسنَد إليه غير موجود",
    "PC-004": "الدليل المُسنَد إليه غير معتمد أو لا يُستخدم الآن",
    "PC-006": "قيمة الرقم لا تطابق قيم الدليل",
}
UNCITED_AR = "رقم في الملف بلا دليل معتمد يسنده"


@dataclass(frozen=True)
class Problem:
    code: str
    message_ar: str
    where: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message_ar": self.message_ar, "text": self.where[:200]}


def parse_part(archive: zipfile.ZipFile, name: str) -> Any:
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    return etree.fromstring(archive.read(name), parser)


def styled(node: Any) -> list[tuple[str, str | None]]:
    """مقاطع الفقرة: (النص، نمط المقطع إن وُجد)."""
    out = []
    for run in node.iter(f"{{{W}}}r"):
        style = run.find(f"{{{W}}}rPr/{{{W}}}rStyle")
        name = None if style is None else style.get(f"{{{W}}}val")
        out.append(("".join(t.text or "" for t in run.iter(f"{{{W}}}t")), name))
    return out


def _paragraph(node: Any) -> list[tuple[str, bool]]:
    """(النص، أهو مرجع دليل بنمطه)."""
    return [(text, style == REF_STYLE) for text, style in styled(node)]


def _joined(node: Any) -> str:
    return "".join(text for text, _ in _paragraph(node))


def docx_annex(document: Any) -> dict[str, str]:
    """مرجع الدليل ← معرّفه، من جدول الملحق في الملف."""
    out = {}
    for table in document.iter(f"{{{W}}}tbl"):
        rows = [[_joined(cell) for cell in row.iter(f"{{{W}}}tc")]
                for row in table.iter(f"{{{W}}}tr")]  # fmt: skip
        if rows and rows[0][0] == ANNEX_HEAD:
            out.update({row[0]: row[1] for row in rows[1:]})
    return out


class FileCheck:
    def __init__(self, tenant_id: UUID, lookup: EvidenceLookup, known: Collection[str]) -> None:
        self._tenant, self._lookup = tenant_id, lookup
        self._known = {clean(k) for k in known}

    def docx(self, data: bytes) -> list[Problem]:
        problems: list[Problem] = []
        free: list[str] = []
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            document = parse_part(archive, "word/document.xml")
            annex = docx_annex(document)
            for name in ("word/document.xml", "word/header1.xml", "word/footer1.xml"):
                for node in parse_part(archive, name).iter(f"{{{W}}}p"):
                    if (own := self._own(node)) is not None:
                        problems += own
                        continue
                    line, missing = self._line(node, annex)
                    problems += [Problem("unknown_evidence_ref", "مرجع دليل ليس في ملحق الملف", m)
                                 for m in missing]  # fmt: skip
                    if line not in self._known:
                        free.append(line)
        return problems + self._usable(annex.values()) + self._audit(free)

    def _own(self, node: Any) -> list[Problem] | None:
        """فقرة يفحصها ملف بقاعدته هو (أرقام محسوبة بحواشيها، T-207)، أو ``None``."""
        return None

    @staticmethod
    def _line(node: Any, annex: dict[str, str]) -> tuple[str, list[str]]:
        line, missing = "", []
        for text, ref in _paragraph(node):
            if not ref:
                line += text
                continue
            match = _REF.fullmatch(text)
            target = annex.get(match[1]) if match else None
            if target is None:
                missing.append(text)
            else:
                line += f"[[EV:{target}]]"
        return line, missing

    def xlsx(self, data: bytes) -> list[Problem]:
        sheets = read_xlsx(data)
        problems: list[Problem] = []
        free: list[str] = []
        cited: list[str] = []
        for name, rows in sheets.items():
            heads: list[int] = []
            for row in rows:
                values = {c.column: c for c in row}
                found = [i for i, c in values.items() if c.text == EVIDENCE_HEAD]
                if found:
                    heads = found
                    continue
                ids = [u for i in heads if i in values for u in _UUID.findall(values[i].text)]
                cited += ids
                for cell in row:
                    where = f"{name}!{cell.ref}"
                    if cell.formula is not None:
                        if _evaluate(cell.formula, sheets) != cell.text:
                            problems.append(Problem("formula_mismatch",
                                "القيمة المخزنة لا تطابق معادلتها", where))  # fmt: skip
                    elif cell.number:
                        if not ids:
                            problems.append(Problem("number_without_evidence", UNCITED_AR, where))
                    elif defuse(cell.raw) != cell.raw:
                        problems.append(Problem("unsafe_cell", "نص يُقرأ معادلة", where))
                    elif cell.text not in self._known and cell.column not in heads:
                        free.append(cell.text)
        return problems + self._usable(cited) + self._audit(free)

    def _usable(self, ids: Iterable[str]) -> list[Problem]:
        wanted = [i for i in dict.fromkeys(ids)]
        facts = self._lookup.facts(self._tenant, [UUID(i) for i in wanted])
        out = []
        for i in wanted:
            fact = facts.get(UUID(i))
            if fact is None or fact.status != "approved":
                message = NOT_USABLE.get(fact.status if fact else "", "الدليل غير معتمد")
                out.append(Problem("evidence_not_approved", message, i))
        return out

    def _audit(self, lines: list[str]) -> list[Problem]:
        text = "\n".join(line for line in lines if _DIGIT.search(line) or find_numbers(line))
        if not text:
            return []
        report = NumericAuditor.from_defaults(self._lookup).audit(self._tenant, text)
        out = []
        for f in report.findings:
            if f.severity != "block":
                continue
            message = NOT_USABLE.get(f.status or "", _NUMBER_AR.get(f.code, UNCITED_AR))
            out.append(Problem("number_without_evidence", message, _around(text, f.start, f.end)))
        return out


def _around(text: str, start: int, end: int) -> str:
    """السطر الذي فيه الرقم، بمرجعه ``[EV]`` لا بمعرّفه الكامل."""
    first = text.rfind("\n", 0, start) + 1
    last = text.find("\n", end)
    line = text[first : last if last >= 0 else len(text)]
    return re.sub(r"\[\[EV:[^\]]*\]\]", "[EV]", line)


@dataclass(frozen=True)
class ReadCell:
    ref: str
    column: int
    raw: str
    number: bool
    formula: str | None

    @property
    def text(self) -> str:
        """النص بلا عوازل اتجاه ولا بادئة الأمان."""
        plain = clean(self.raw)
        bare = plain[1:]
        return bare if plain.startswith("'") and defuse(bare) == plain else plain


def read_xlsx(data: bytes) -> dict[str, list[list[ReadCell]]]:
    """أوراق الملف بصفوفها كما هي مخزنة."""
    out = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        book = parse_part(archive, "xl/workbook.xml")
        for number, sheet in enumerate(book.iter(f"{{{S}}}sheet"), 1):
            root = parse_part(archive, f"xl/worksheets/sheet{number}.xml")
            out[sheet.get("name")] = [[_cell(c) for c in row.iter(f"{{{S}}}c")]
                                      for row in root.iter(f"{{{S}}}row")]  # fmt: skip
    return out


def _cell(node: Any) -> ReadCell:
    formula = node.find(f"{{{S}}}f")
    inline = node.get("t") == "inlineStr"
    raw = "".join(t.text or "" for t in node.iter(f"{{{S}}}{'t' if inline else 'v'}"))
    ref = node.get("r")
    return ReadCell(ref, ord(ref[0]) - ord("A"), raw, not inline,
                    None if formula is None else formula.text)  # fmt: skip


def _evaluate(formula: str, sheets: dict[str, list[list[ReadCell]]]) -> str | None:
    match = _COUNT.fullmatch(formula)
    if match is None or (match[1] == "COUNTIF") != (match[6] is not None):
        return None
    index = ord(match[3]) - ord("A")
    rows = sheets.get(match[2], [])[int(match[4]) - 1 : int(match[5])]
    values = [c.text for row in rows for c in row if c.column == index]
    return str(sum(match[6] is None or v == match[6] for v in values))

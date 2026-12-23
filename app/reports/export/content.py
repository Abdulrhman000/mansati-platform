"""محتوى الملفات الثلاثة (C8، T-113): من سجلات مقروءة إلى مستند، بلا قاعدة بيانات ولا صلاحيات.

كل بانٍ يعيد البايتات ومعها ``known``: المعرّفات والعناوين والتواريخ من السجل التي قد يكون فيها رقم.
نص المسودة وملاحظة المدقق لا يدخلانها أبداً، فأرقامهما يفحصها المدقق الرقمي في الملف الناتج.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.drafting.api import MARKER
from app.engines.api import natural_key
from app.framework.api import NodeRef
from app.reports.export import texts
from app.reports.export.check import ANNEX_HEAD, EVIDENCE_HEAD
from app.reports.export.docx import Document, Inline, Ref, Text
from app.reports.export.xlsx import Cell, Count, Number, Sheet, Value, Workbook


@dataclass(frozen=True)
class Header:
    """ما يعرّف الملف: الجهة والإطار ونسخته والنطاق، وصورة الأرقام، ومراجع الإطار."""

    title: str
    tenant: str
    framework: str
    code: str
    version_no: int
    partial: bool
    digits: str
    references: Sequence[Mapping[str, Any]] = ()

    @property
    def heading(self) -> str:
        return f"{self.title}: {self.framework}"

    def rows(self) -> list[tuple[str, str]]:
        return [("الجهة", self.tenant), ("الإطار", self.framework), ("رمز الإطار", self.code),
                ("نسخة الإطار", str(self.version_no)),
                ("النطاق", texts.PARTIAL if self.partial else texts.WHOLE),
                ("التصنيف", texts.CLASSIFICATION)]  # fmt: skip


class Heading(Protocol):
    """ما تحتاجه الصفحة من ترويسة أي ملف."""

    @property
    def heading(self) -> str: ...
    @property
    def digits(self) -> str: ...
    @property
    def references(self) -> Sequence[Mapping[str, Any]]: ...
    def rows(self) -> list[tuple[str, str]]: ...


@dataclass(frozen=True)
class Annexed:
    """دليل معتمد في الملحق: من سجل الأدلة كما هو."""

    evidence_id: str
    title: str
    date: str
    sha256: str | None
    sources: tuple[str, ...] = ()
    """أدلة الملفات التي جاءت منها قيم مؤشر؛ بصمتها بصمته."""


@dataclass
class Page:
    header: Heading
    annex: Mapping[str, Annexed]
    known: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.out = Document(self.header.heading,
                            texts.CLASSIFICATION, self.header.digits)  # fmt: skip
        self.labels = {i: f"EV-{n}" for n, i in enumerate(self.annex, 1)}

    def record(self, value: str | None) -> list[Inline]:
        """نص من السجل: يُعرض كما هو ويُعرّف للفاحص."""
        shown = value or texts.NONE
        self.known.add(shown)
        return [Text(shown)]

    def prose(self, line: str) -> list[Inline]:
        """نص حر: وسوم الأدلة مراجع مرئية، ووسوم الادعاء والقرار تُحذف مع المسافة قبلها."""
        out: list[Inline] = []
        end = 0
        for match in MARKER.finditer(line):
            before = line[end : match.start()]
            end = match.end()
            label = self.labels.get(match[2]) if match[1] == "EV" else None
            if before:
                out.append(Text(before if label else before.rstrip(" "), verbatim=False))
            if label:
                out.append(Ref(label))
        if line[end:]:
            out.append(Text(line[end:], verbatim=False))
        return out

    def refs(self, ids: Iterable[str]) -> list[Inline]:
        return [part for i in ids for part in (Ref(self.labels[i]), Text(" "))][:-1]

    def heading(self, value: str, style: str = "Heading1") -> None:
        self.out.paragraph(*self.record(value), style=style)

    def note(self, value: str) -> None:
        self.out.paragraph(*self.record(value), style="Notice")

    def opening(self, extra: Iterable[tuple[str, str]], notes: Iterable[str]) -> None:
        self.known.update((self.out.title, f"{self.out.title} · "))
        self.out.paragraph(Text(self.out.title), style="Title")
        rows = [*self.header.rows(), *extra]
        self.out.table([[self.record(a), self.record(b)] for a, b in rows], (3, 7), header=False)
        for note in notes:
            self.note(note)

    def closing(self) -> tuple[bytes, set[str]]:
        self.heading(texts.ANNEX)
        head = [ANNEX_HEAD, "معرّف الدليل", "العنوان", "تاريخ الدليل", "بصمة الملف sha256"]
        rows = [[self.record(h) for h in head]]
        for item in self.annex.values():
            sha = item.sha256
            if sha is None:
                sha = "المصدر: " + "، ".join(self.labels[s] for s in item.sources)
            rows.append([self.record(v) for v in (
                self.labels[item.evidence_id], item.evidence_id, item.title, item.date,
                sha)])  # fmt: skip
        self.out.table(rows, (9, 27, 28, 14, 30))
        if self.header.references:
            self.heading(texts.REFERENCES)
            self.note(texts.REFERENCES_NOTE)
            rows = [[self.record(h) for h in _CITE_HEAD]]
            rows += [[self.record(v) for v in _cited(c)] for c in self.header.references]
            self.out.table(rows, (16, 34, 12, 10, 30))
            for warning in (w for c in self.header.references for w in c["warnings"]):
                self.note(warning["message_ar"])
        return self.out.save(), self.known


_CITE_HEAD = ("معرّف المرجع", "العنوان", "الطبعة", "الصفحة", "رابط الناشر")


def _cited(citation: Mapping[str, Any]) -> list[str]:
    values = [citation[k] for k in ("reference_id", "title_ar", "edition", "page", "source_url")]
    return [texts.NONE if v is None else str(v) for v in values]


def drafts(
    header: Header, nodes: Sequence[NodeRef], sections: Sequence[Mapping[str, Any]],
    annex: Mapping[str, Annexed],
) -> tuple[bytes, set[str]]:  # fmt: skip
    """المسودات المعتمدة بترتيب بنودها، ثم البنود بلا مسودة، ثم الملحق."""
    doc = Page(header, annex)
    doc.opening([], (texts.MODEL_NOTICE, texts.EVIDENCE_NOTICE))
    titles = {n.code: n.title_ar for n in nodes}
    written = {s["node_code"] for s in sections}
    write_sections(doc, titles, sections)
    missing = [n for n in leaves(nodes) if n.code not in written]
    if missing:
        doc.heading(texts.NO_DRAFT)
        doc.note(texts.NO_DRAFT_NOTE)
        for node in missing:
            doc.out.paragraph(*doc.record(f"{node.code} {node.title_ar}"))
    return doc.closing()


def write_sections(
    doc: Page, titles: Mapping[str, str], sections: Sequence[Mapping[str, Any]]
) -> None:
    """نص المسودات كما اعتُمد، بترتيب بنودها. أرقامه يفحصها المدقق الرقمي في الملف الناتج."""
    for section in sorted(sections, key=lambda s: natural_key(s["node_code"])):
        code = section["node_code"]
        doc.heading(f"{code} {titles[code]}")
        doc.note(f"اعتمده إنسان في {section['approved_on'].isoformat()}")
        for line in section["text_ar"].splitlines():
            if not line.strip():
                continue
            title = line.startswith("#")
            doc.out.paragraph(*doc.prose(line.lstrip("#").strip()),
                              style="Heading2" if title else None)  # fmt: skip
        if section["evidence_item_ids"]:
            refs = doc.refs(section["evidence_item_ids"])
            doc.out.paragraph(*doc.record(texts.CLAIM_EVIDENCE), *refs)


def leaves(nodes: Sequence[NodeRef]) -> list[NodeRef]:
    parents = {n.parent_code for n in nodes}
    return sorted((n for n in nodes if n.code not in parents), key=lambda n: natural_key(n.code))


def audit_report(
    header: Header, clauses: Sequence[Mapping[str, Any]], findings: Sequence[Mapping[str, Any]],
    report_date: str, annex: Mapping[str, Annexed],
) -> tuple[bytes, set[str]]:  # fmt: skip
    """تقرير تدقيق أيزو: الملاحظات بترتيب بنودها، بلا درجة (Q-308)."""
    doc = Page(header, annex)
    doc.opening([("تاريخ التقرير", report_date)], (texts.REPORT_NOTE, texts.EVIDENCE_NOTICE))
    doc.heading("فئات الملاحظات")
    doc.out.table([[doc.record(a), doc.record(b)] for a, b in
                   (("الفئة", "معناها"), *texts.CATEGORIES.items())], (2, 8))  # fmt: skip
    titles = {c["code"]: c["title_ar"] for c in clauses}
    doc.heading("الملاحظات بحسب البند")
    if not findings:
        doc.note("لا ملاحظات مسجلة في هذا التقرير.")
    ordered = sorted(findings, key=lambda f: (natural_key(f["clause_code"]), f["category"]))
    for finding in ordered:
        code, category = finding["clause_code"], finding["category"]
        doc.heading(f"{code} {titles[code]}", "Heading2")
        rows = [("الفئة", doc.record(f"{category}: {texts.CATEGORIES[category]}"))]
        rows += [(label, doc.prose(finding[name])) for name, label in FINDING_TEXTS.items()]
        rows.insert(2, ("الدليل", doc.refs(finding["evidence_item_ids"])))
        rows.append(("الموعد", doc.record(finding["due_on"])))
        rows.append(("الإغلاق", doc.record(finding["closed_on"] or texts.OPEN)))
        doc.out.table([[doc.record(a), b] for a, b in rows], (2, 8), header=False)
    found = {f["clause_code"] for f in findings}
    waiting = [c for c in clauses if c["assessment"] and c["code"] not in found
               and c["assessment"]["status"] in ("partial", "not_applied")]  # fmt: skip
    if waiting:
        doc.heading(texts.UNCLASSIFIED)
        doc.note(texts.UNCLASSIFIED_NOTE)
        rows_ = [[doc.record("البند"), doc.record("الحالة"), doc.record("نسخة الحكم")]]
        rows_ += [[doc.record(f"{c['code']} {c['title_ar']}"),
                   doc.record(c["assessment"]["status_ar"]),
                   doc.record(str(c["assessment"]["version_no"]))] for c in waiting]  # fmt: skip
        doc.out.table(rows_, (6, 2, 2))
    return doc.closing()


FINDING_TEXTS = {"statement_ar": "الملاحظة", "cause_ar": "السبب", "correction_ar": "التصحيح",
                 "corrective_action_ar": "الإجراء التصحيحي"}  # fmt: skip


# --- الفجوات والتغطية والأدلة (XLSX) ---


def _head(*names: str) -> list[Value]:
    return [Cell(n, "head") for n in names]


def gaps(
    header: Header, nodes: Sequence[NodeRef], view: Mapping[str, Any],
    places: Sequence[Mapping[str, Any]], evidence: Sequence[Mapping[str, Any]],
    sources: Mapping[str, Sequence[str]], weights: Mapping[str, Mapping[str, Any]],
) -> tuple[bytes, set[str]]:  # fmt: skip
    """``places`` الفجوات بمواضعها المؤكدة، و ``weights`` استشهاد وزن كل بند من دليله."""
    known: set[str] = set()

    def cell(value: str | None, code: bool = False) -> Value:
        if value:
            known.add(value)
        return Cell(value, "code" if code else "text") if value else None

    titles = {n.code: n.title_ar for n in nodes}
    book = Workbook(f"{header.title}: {header.framework}", texts.CLASSIFICATION, header.digits)
    found = Sheet(texts.SHEET_GAPS, (38, 12, 34, 30, 11, 10, 12, 26, 30, 38, 38, 38))
    found.rows.append(_head("معرّف الفجوة", "البند", "عنوان البند", "نوع الفجوة", "الشدة", "مخالفة",
                            "الفترة", "السبب", "الموضوع", EVIDENCE_HEAD, "أدلة موقوف احتسابها",
                            "سجل القرار"))  # fmt: skip
    for g in places:
        found.rows.append([
            cell(g["id"], True), cell(g["node_code"], True), cell(titles.get(g["node_code"] or "")),
            cell(texts.GAP_TYPES[g["type"]]), cell(texts.SEVERITIES[g["severity"]]),
            cell(texts.YES if g["violation"] else texts.NO), cell(g["period"], True),
            cell(texts.GAP_REASONS[g["reason"]] if g["reason"] else None),
            cell(g["subject"], True), cell("\n".join(g["evidence_item_ids"]), True),
            cell("\n".join(g.get("suspended_evidence_ids", ())), True),
            cell(g["decision_record_id"], True),
        ])  # fmt: skip
    summary = view["coverage_summary"]
    covered, uncovered = set(summary["covered_codes"]), set(summary["uncovered_codes"])
    cover = Sheet(texts.SHEET_COVERAGE, (12, 40, 14, 14, 26, 38, 44))
    cover.rows.append(_head("البند", "العنوان", "الحالة", "التغطية", "أساس الرقم", EVIDENCE_HEAD,
                            "مصدر الوزن"))  # fmt: skip
    entries = [e for c in view["coverage"]["criteria"] for e in (c, *c["subcriteria"])]
    for e in sorted(entries, key=lambda e: natural_key(e["code"])):
        code, ids = e["code"], e["evidence_item_ids"]
        state = (texts.COVERED if code in covered else
                 texts.UNCOVERED if code in uncovered else
                 texts.FROM_CHILDREN if e["coverage"] is not None else
                 texts.UNMEASURED)  # fmt: skip
        ratio: Value = Number(e["coverage"]) if e["coverage"] is not None and ids else cell(
            texts.NOT_A_RATIO if e["coverage"] is None else texts.NO_EVIDENCE)  # fmt: skip
        source = weights.get(code)
        cover.rows.append([
            cell(code, True), cell(titles.get(code)), cell(state), ratio,
            cell(texts.BASES.get(e.get("basis") or "")), cell("\n".join(ids), True),
            cell(None if source is None else citation_line(source)),
        ])  # fmt: skip
    proof = Sheet(texts.SHEET_EVIDENCE, (38, 12, 40, 14, 14, 66, 38))
    proof.rows.append(_head(EVIDENCE_HEAD, "البند", "العنوان", "النوع", "تاريخ الدليل",
                            "بصمة الملف sha256", "أدلة مصدر القيم"))  # fmt: skip
    codes = {str(n.id): n.code for n in nodes}
    for item in evidence:
        doc = item["evidence"]
        proof.rows.append([
            cell(doc["id"], True), cell(codes.get(doc["subcriterion_id"]), True),
            cell(doc["title_ar"]), cell(texts.KINDS[doc["kind"]]), cell(doc["evidence_date"], True),
            cell(doc["file"]["sha256"] if doc["file"] else None, True),
            cell("\n".join(sources.get(doc["id"], ())), True),
        ])  # fmt: skip
    first = Sheet(texts.SHEET_SUMMARY, (44, 60, 14, 12, 50), header=None)
    known.add(book.title)
    first.rows += [[Cell(book.title, "title")], []]
    details = [*header.rows(), ("وقت حساب الفجوات (UTC)", view["computed_at"]),
               ("معرّف التشغيل", view["run_id"])]  # fmt: skip
    first.rows += [[Cell(a, "head"), cell(b)] for a, b in details]
    totals: list[tuple[str, Count]] = [
        ("عدد الفجوات", Count(texts.SHEET_GAPS, 0)),
        *((f"فجوات: {label}", Count(texts.SHEET_GAPS, 3, label)) for key, label in
          texts.GAP_TYPES.items() if any(g["type"] == key for g in places)),
        ("بنود مغطاة", Count(texts.SHEET_COVERAGE, 2, texts.COVERED)),
        ("بنود غير مغطاة", Count(texts.SHEET_COVERAGE, 2, texts.UNCOVERED)),
        ("أدلة معتمدة محتسبة", Count(texts.SHEET_EVIDENCE, 0)),
    ]  # fmt: skip
    first.rows.append([])
    first.rows += [[Cell(a, "head"), b] for a, b in totals]
    first.rows.append([])
    first.rows.append(_head(*_CITE_HEAD))
    first.rows += [[cell(v) for v in _cited(c)] for c in header.references]
    first.rows += [[cell(w["message_ar"])] for c in header.references for w in c["warnings"]]
    first.rows.append([cell(texts.REFERENCES_NOTE)])
    book.sheets = [first, found, cover, proof]
    return book.save(), known


def citation_line(citation: Mapping[str, Any]) -> str:
    return (f"{citation['reference_id']}، الطبعة {citation['edition']}، الصفحة {citation['page']}"
            f"، {citation['source_url']}")  # fmt: skip

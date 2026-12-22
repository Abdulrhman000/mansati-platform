"""قراءة ملف الإطار (XLSX بقالب) وفحصه (C3 ``POST /frameworks/import``؛ DS-03.R027، DS-06.R002):
صافٍ بلا قاعدة ولا شبكة.

**المدخل** أوراق ``read_tables`` من منفذ الموصلات (T-016: الحجم والنوع من المحتوى والماكرو والحدود).
السطر الأول رؤوس الأعمدة بالعربية أو بالإنجليزية، والأسطر الفارغة تُتخطى، والأوراق غير المعروفة تُذكر
ولا تُقرأ. الأوراق (``SHEETS``):

- **الإطار** (إلزامية، سطر واحد): الرمز والاسم والنوع.
- **البنود** (إلزامية): الرمز والعنوان والنوع ورمز الأصل والوزن، واختيارياً الترتيب ورقم البند
  وفترات النتائج (مفصولة بفواصل) ونية المعيار والإلزام (إلزامي أو إرشادي؛ CR-004 البند 2).
  الوزن الفارغ = لم ينشره المصدر، ومصدر الوزن ثلاثة أعمدة معاً: المرجع والإصدار والصفحة.
- **متطلبات الأدلة**، و **الخصائص**، و **نطاقات التغطية**، و **السقوف**، و **النجوم**، و
  **المستويات**، و **الأبعاد** (خصائص كل بُعد مفصولة بفواصل)، و **المعادلة** (سطر واحد لكل مسطرة)
  (اختيارية): المسطرة؛ عمود «رمز البند» الفارغ = مسطرة الإطار، وغيره مسطرة ذلك البند.

**الفحص** بأرقام الأسطر ورسائل عربية: السطر وحده أولاً (الإلزامي والصيغ والقيم)، ثم النسخة كاملة
(``model.check``: البنية والأوزان والمسطرة). الملف كله أو لا شيء: أي خطأ ← لا كتابة.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from typing import Any

from app.framework.issues import Issue
from app.framework.model import (
    CODE,
    FRAMEWORK_CODE,
    HUNDRED,
    MAX_CLAUSE,
    MAX_DESCRIPTION,
    MAX_EDITION,
    MAX_INTENT,
    MAX_TITLE,
    PERIOD,
    REFERENCE,
    WEIGHT,
    Draft,
    EvidenceRequirement,
    Node,
    WeightSource,
    check,
)
from app.framework.rubric import (
    PART_AR,
    WEIGHTED_SUM,
    Attribute,
    Band,
    Cap,
    Dimension,
    Formula,
    Level,
    Rubric,
    Star,
)
from app.integration.api import Table

TYPES = {
    "award": "award", "جائزة": "award", "internal_award": "internal_award",
    "جائزة داخلية": "internal_award", "star_rating": "star_rating", "تصنيف نجوم": "star_rating",
    "تصنيف النجوم": "star_rating", "zero_bureaucracy": "zero_bureaucracy",
    "تصفير البيروقراطية": "zero_bureaucracy", "iso_standard": "iso_standard",
    "معيار أيزو": "iso_standard", "أيزو": "iso_standard", "methodology": "methodology",
    "منهجية": "methodology", "custom": "custom", "مخصص": "custom",
}  # fmt: skip
KIND_VALUES = {
    "dimension": "dimension", "محور": "dimension", "criterion": "criterion", "معيار": "criterion",
    "subcriterion": "subcriterion", "معيار فرعي": "subcriterion", "requirement": "requirement",
    "متطلب": "requirement", "accelerator": "accelerator", "مسرّع": "accelerator",
    "مسرع": "accelerator", "outcome": "outcome", "نتيجة": "outcome",
}  # fmt: skip
EVIDENCE_VALUES = {"document": "document", "وثيقة": "document", "مستند": "document",
                   "kpi_series": "kpi_series", "مؤشر": "kpi_series",
                   "سلسلة مؤشر": "kpi_series"}  # fmt: skip
OBLIGATION_VALUES = {"mandatory": "mandatory", "إلزامي": "mandatory", "advisory": "advisory",
                     "إرشادي": "advisory"}  # fmt: skip
BOOLS = {"نعم": True, "yes": True, "true": True, "1": True, "لا": False, "no": False,
         "false": False, "0": False}  # fmt: skip
FORMULA_VALUES = {"weighted_sum": WEIGHTED_SUM, "مجموع موزون": WEIGHTED_SUM}


@dataclass(frozen=True)
class Column:
    field: str
    names: tuple[str, ...]
    kind: str
    required: bool = False
    limit: int = MAX_TITLE


_NODE_REF = Column("node_code", ("رمز البند", "node_code"), "code")
_RCODE = ("الرمز", "code")
SHEETS: Mapping[str, tuple[str, tuple[str, ...], tuple[Column, ...]]] = {
    "framework": ("الإطار", ("framework",), (
        Column("code", ("الرمز", "code"), "fcode", True),
        Column("name_ar", ("الاسم", "name_ar"), "text", True),
        Column("name_en", ("الاسم بالإنجليزية", "name_en"), "text"),
        Column("framework_type", ("النوع", "framework_type", "type"), "type", True))),
    "nodes": ("البنود", ("criteria", "nodes"), (
        Column("code", ("الرمز", "code"), "code", True),
        Column("title_ar", ("العنوان", "title_ar"), "text", True),
        Column("title_en", ("العنوان بالإنجليزية", "title_en"), "text"),
        Column("kind", ("النوع", "kind"), "kind", True),
        Column("parent_code", ("رمز الأصل", "parent_code"), "code"),
        Column("weight", ("الوزن", "weight"), "decimal"),
        Column("weight_reference", ("مرجع الوزن", "weight_reference"), "reference"),
        Column("weight_edition", ("إصدار مرجع الوزن", "weight_edition"), "text",
               limit=MAX_EDITION),
        Column("weight_page", ("صفحة الوزن", "weight_page"), "page"),
        Column("ordinal", ("الترتيب", "ordinal"), "int"),
        Column("clause_ref", ("رقم البند", "clause_ref"), "text", limit=MAX_CLAUSE),
        Column("results_periods", ("فترات النتائج", "results_periods"), "periods"),
        Column("intent_ar", ("نية المعيار", "intent_ar"), "text", limit=MAX_INTENT),
        Column("obligation", ("الإلزام", "obligation"), "obligation"))),
    "evidence": ("متطلبات الأدلة", ("evidence",), (
        Column("node_code", ("رمز البند", "node_code"), "code", True),
        Column("description_ar", ("الوصف", "description_ar"), "text", True, MAX_DESCRIPTION),
        Column("weight", ("الوزن", "weight"), "decimal"),
        Column("type", ("النوع", "type"), "evidence"),
        Column("requires_baseline", ("خط أساس", "requires_baseline"), "bool"))),
    "attributes": ("الخصائص", ("attributes",), (
        _NODE_REF, Column("code", _RCODE, "fcode", True),
        Column("label_ar", ("الوصف", "label_ar"), "text", True))),
    "bands": ("نطاقات التغطية", ("bands",), (
        _NODE_REF, Column("code", _RCODE, "fcode", True),
        Column("label_ar", ("الوصف", "label_ar"), "text", True),
        Column("low", ("من", "low"), "decimal", True),
        Column("high", ("إلى", "high"), "decimal", True))),
    "caps": ("السقوف", ("caps",), (
        _NODE_REF, Column("by", ("الخاصية", "by"), "fcode", True),
        Column("capped", ("تحد", "تحدّ", "capped"), "fcode", True))),
    "stars": ("النجوم", ("stars",), (
        _NODE_REF, Column("stars", ("النجوم", "stars"), "int", True),
        Column("min_score", ("أدنى درجة", "min_score"), "decimal", True),
        Column("label_ar", ("الوصف", "label_ar"), "text"))),
    "levels": ("المستويات", ("levels",), (
        _NODE_REF, Column("code", _RCODE, "fcode", True),
        Column("label_ar", ("الوصف", "label_ar"), "text", True),
        Column("score", ("الدرجة", "score"), "decimal", True),
        Column("description_ar", ("الشرح", "description_ar"), "text", limit=MAX_DESCRIPTION))),
    "dimensions": ("الأبعاد", ("dimensions",), (
        _NODE_REF, Column("code", _RCODE, "fcode", True),
        Column("label_ar", ("الوصف", "label_ar"), "text", True),
        Column("label_en", ("الوصف بالإنجليزية", "label_en"), "text"),
        Column("attributes", ("الخصائص", "attributes"), "fcodes", True))),
    "formula": ("المعادلة", ("formula",), (
        _NODE_REF, Column("kind", ("النوع", "kind"), "formula", True),
        Column("multiplier", ("المضاعف", "multiplier"), "decimal", True),
        Column("divisor", ("المقسوم عليه", "divisor"), "decimal", True),
        Column("scale_min", ("أدنى المقياس", "scale_min"), "decimal", True),
        Column("scale_max", ("أعلى المقياس", "scale_max"), "decimal", True),
        Column("step", ("الخطوة", "step"), "decimal"))),
}  # fmt: skip
WEIGHT_SOURCE = ("weight_reference", "weight_edition", "weight_page")
RUBRIC_PARTS = ("attributes", "bands", "caps", "stars", "levels", "dimensions", "formula")
Row = dict[str, Any]


@dataclass(frozen=True)
class Parsed:
    code: str | None
    framework_type: str | None
    draft: Draft | None
    issues: list[Issue]
    ignored_sheets: tuple[str, ...] = ()
    rubric_lines: Mapping[tuple[str | None, str], Sequence[int]] = field(default_factory=dict)


def _cell(value: str) -> str | None:
    return value.replace("﻿", "").strip() or None


def _value(column: Column, raw: str) -> tuple[Any, str | None]:
    """القيمة المحوَّلة أو رسالة الخطأ."""
    kind = column.kind
    if kind == "text":
        return (raw, None) if len(raw) <= column.limit else (None, f"أطول من {column.limit} حرف")
    if kind == "code":
        return (raw, None) if CODE.match(raw) else (None, "حروف لاتينية وأرقام ونقاط بطول 1 إلى 20")
    if kind == "fcode":
        return (
            (raw, None)
            if FRAMEWORK_CODE.match(raw)
            else (None, "حروف لاتينية وأرقام و . _ - بطول 1 إلى 40")
        )
    if kind == "decimal":
        try:
            number = Decimal(raw)
        except InvalidOperation:
            number = None
        valid = number is not None and WEIGHT.match(raw) is not None and number <= HUNDRED
        return (number, None) if valid else (None, "عدد من 0 إلى 100 بأربع منازل عشرية على الأكثر")
    if kind == "int":
        digits = raw.isascii() and raw.isdigit() and len(raw) <= 6
        return (int(raw), None) if digits else (None, "عدد صحيح غير سالب")
    if kind == "page":
        digits = raw.isascii() and raw.isdigit() and len(raw) <= 4 and int(raw) > 0
        return (int(raw), None) if digits else (None, "رقم صفحة موجب")
    if kind == "reference":
        return (raw, None) if REFERENCE.match(raw) else (
            None, "معرّف مرجع بحروف لاتينية صغيرة وأرقام و . و - مثل adaep-collab-2026")  # fmt: skip
    if kind == "periods":
        periods = tuple(p.strip() for p in raw.replace("،", ",").split(",") if p.strip())
        bad = [p for p in periods if not PERIOD.match(p)]
        return (periods, None) if not bad else (None, "سنوات مثل 2024 أو 2024-Q2 أو 2024-H1")
    if kind == "fcodes":
        found = tuple(p.strip() for p in raw.replace("،", ",").split(",") if p.strip())
        valid = bool(found) and all(FRAMEWORK_CODE.match(p) for p in found)
        return (found, None) if valid else (None, "رموز خصائص مفصولة بفواصل مثل A,B")
    choices: Mapping[str, tuple[Mapping[str, Any], str]] = {
        "type": (TYPES, "جائزة أو جائزة داخلية أو تصنيف نجوم أو تصفير البيروقراطية أو معيار أيزو "
                        "أو منهجية أو مخصص"),
        "kind": (KIND_VALUES, "محور أو معيار أو معيار فرعي أو متطلب أو مسرّع أو نتيجة"),
        "evidence": (EVIDENCE_VALUES, "وثيقة أو مؤشر"),
        "bool": (BOOLS, "نعم أو لا"),
        "formula": (FORMULA_VALUES, "مجموع موزون"),
        "obligation": (OBLIGATION_VALUES, "إلزامي أو إرشادي"),
    }  # fmt: skip
    table, hint = choices[kind]
    key = raw.casefold()
    return (table[key], None) if key in table else (None, f"قيمة غير معروفة؛ استخدم {hint}")


def _rows(entity: str, table: Table, issues: list[Issue]) -> list[tuple[int, Row]]:
    sheet, _, columns = SHEETS[entity]
    if not table.rows:
        return []
    by_name = {n.casefold(): c for c in columns for n in c.names}
    index: dict[int, Column] = {}
    for i, raw in enumerate(table.rows[0]):
        column = by_name.get((_cell(raw) or "").casefold())
        if column is not None:
            if column in index.values():
                issues.append(Issue(sheet, 1, "duplicate_column", f"العمود {column.names[0]} مكرر"))
            index[i] = column
    missing = [c for c in columns if c.required and c not in index.values()]
    for column in missing:
        issues.append(Issue(sheet, 1, "missing_column",
                            f"العمود الإلزامي {column.names[0]} غير موجود"))  # fmt: skip
    if missing:
        return []
    found: list[tuple[int, Row]] = []
    for line, cells in enumerate(table.rows[1:], start=2):
        texts = {c.field: _cell(cells[i]) if i < len(cells) else None for i, c in index.items()}
        if any(texts.values()):
            row = read_row(entity, texts, line, issues)
            if row is not None:
                found.append((line, row))
    return found


def read_row(
    entity: str, texts: Mapping[str, str | None], line: int, issues: list[Issue],
    sheet: str | None = None,
) -> Row | None:  # fmt: skip
    """سطر واحد بفحوصه، من الملف أو من جسم طلب أو مقترح نموذج (الرسائل نفسها)."""
    name, _, columns = SHEETS[entity]
    sheet = sheet or name
    row: Row = {}
    ok = True
    for column in columns:
        text = texts.get(column.field)
        text = None if text is None else _cell(text)
        if text is None:
            if column.required:
                issues.append(Issue(sheet, line, "required", f"الحقل {column.names[0]} إلزامي"))
                ok = False
            row[column.field] = None
            continue
        value, error = _value(column, text)
        if error is not None:
            issues.append(Issue(sheet, line, f"invalid_{column.kind}",
                                f"{column.names[0]} «{text[:40]}»: {error}"))  # fmt: skip
            ok = False
        row[column.field] = value
    if entity == "nodes" and ok:
        given = [f for f in WEIGHT_SOURCE if row[f] is not None]
        if given and (len(given) < len(WEIGHT_SOURCE) or row["weight"] is None):
            issues.append(Issue(sheet, line, "weight_source_incomplete",
                                "مصدر الوزن يتطلب الوزن نفسه والمرجع والإصدار والصفحة "
                                "معاً"))  # fmt: skip
            ok = False
    return row if ok else None


def node_of(row: Row, ordinal: int, evidence: Sequence[EvidenceRequirement] = ()) -> Node:
    source = None if row["weight_page"] is None else WeightSource(
        row["weight_reference"], row["weight_edition"], row["weight_page"])  # fmt: skip
    return Node(row["code"], row["title_ar"], row["kind"], row["parent_code"], row["weight"],
                ordinal if row["ordinal"] is None else row["ordinal"], row["title_en"],
                row["clause_ref"], row["results_periods"] or (), tuple(evidence),
                intent_ar=row["intent_ar"], obligation=row["obligation"],
                weight_source=source)  # fmt: skip


def parse(tables: Sequence[Table], max_depth: int) -> Parsed:
    """الملف ← النسخة أو الأخطاء. الملف نفسه يعطي النتيجة نفسها."""
    issues: list[Issue] = []
    rows: dict[str, list[tuple[int, Row]]] = {e: [] for e in SHEETS}
    aliases = {a.casefold(): e for e, (ar, en, _) in SHEETS.items() for a in (ar, *en)}
    ignored = []
    for table in tables:
        entity = aliases.get(table.name.strip().casefold())
        if entity is None:
            ignored.append(table.name)
        else:
            rows[entity] += _rows(entity, table, issues)
    for entity in ("framework", "nodes"):
        sheet = SHEETS[entity][0]
        if not rows[entity] and not any(i.sheet == sheet for i in issues):
            issues.append(Issue(sheet, 0, "missing_sheet", f"الورقة «{sheet}» إلزامية وبها سطر"))
    if len(rows["framework"]) > 1:
        issues.append(Issue("الإطار", rows["framework"][1][0], "framework_rows",
                            "ورقة الإطار سطر واحد فقط"))  # fmt: skip
    if issues:
        return Parsed(None, None, None, issues, tuple(ignored))
    meta = rows["framework"][0][1]
    nodes, lines = _nodes(rows, issues)
    rubrics, rubric_lines = _rubrics(rows, set(lines), issues)
    general = rubrics.pop(None, None)
    nodes = [replace(n, rubric=rubrics[n.code]) if n.code in rubrics else n for n in nodes]
    draft = Draft(meta["name_ar"], tuple(nodes), meta["name_en"], general, lines)
    if not issues:
        issues = check(meta["framework_type"], draft, max_depth, rubric_at=_at(rubric_lines))
    return Parsed(meta["code"], meta["framework_type"], draft, issues, tuple(ignored),
                  rubric_lines)  # fmt: skip


def _nodes(
    rows: Mapping[str, list[tuple[int, Row]]], issues: list[Issue]
) -> tuple[list[Node], dict[str, int]]:
    evidence: dict[str, list[EvidenceRequirement]] = {}
    lines = {r["code"]: line for line, r in reversed(rows["nodes"])}
    for line, r in rows["evidence"]:
        if r["node_code"] not in lines:
            issues.append(Issue("متطلبات الأدلة", line, "unknown_node",
                                f"رمز البند {r['node_code']} غير موجود في البنود"))  # fmt: skip
            continue
        evidence.setdefault(r["node_code"], []).append(EvidenceRequirement(
            r["description_ar"], r["weight"], r["type"] or "document",
            bool(r["requires_baseline"])))  # fmt: skip
    nodes = [node_of(r, line, evidence.get(r["code"], ())) for line, r in rows["nodes"]]
    return nodes, lines


def _rubrics(
    rows: Mapping[str, list[tuple[int, Row]]], codes: set[str], issues: list[Issue]
) -> tuple[dict[str | None, Rubric], dict[tuple[str | None, str], list[int]]]:
    parts: dict[str | None, dict[str, list[Any]]] = {}
    lines: dict[tuple[str | None, str], list[int]] = {}
    build: Mapping[str, Callable[[Row], Any]] = {
        "attributes": lambda r: Attribute(r["code"], r["label_ar"]),
        "bands": lambda r: Band(r["code"], r["label_ar"], r["low"], r["high"]),
        "caps": lambda r: Cap(r["by"], r["capped"]),
        "stars": lambda r: Star(r["stars"], r["min_score"], r["label_ar"]),
        "levels": lambda r: Level(r["code"], r["label_ar"], r["score"], r["description_ar"]),
        "dimensions": lambda r: Dimension(r["code"], r["label_ar"], r["attributes"],
                                          r["label_en"]),
        "formula": lambda r: Formula(r["kind"], r["multiplier"], r["divisor"], r["scale_min"],
                                     r["scale_max"], r["step"]),
    }  # fmt: skip
    for part in RUBRIC_PARTS:
        for line, r in rows[part]:
            owner = r["node_code"]
            if owner is not None and owner not in codes:
                issues.append(Issue(PART_AR[part], line, "unknown_node",
                                    f"رمز البند {owner} غير موجود في البنود"))  # fmt: skip
                continue
            if part == "formula" and (owner, part) in lines:
                issues.append(Issue(PART_AR[part], line, "formula_rows",
                                    "معادلة واحدة لكل مسطرة"))  # fmt: skip
                continue
            parts.setdefault(owner, {}).setdefault(part, []).append(build[part](r))
            lines.setdefault((owner, part), []).append(line)
    rubrics = {}
    for owner, found in parts.items():
        formula = found.pop("formula", [None])[0]
        rubrics[owner] = Rubric(**{p: tuple(v) for p, v in found.items()}, formula=formula)
    return rubrics, lines


def _at(
    lines: Mapping[tuple[str | None, str], Sequence[int]],
) -> Callable[[str | None, str, int], tuple[str, int]]:
    def where(owner: str | None, part: str, index: int) -> tuple[str, int]:
        found = lines.get((owner, part), ())
        return PART_AR[part], found[index] if index < len(found) else 0

    return where

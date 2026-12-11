"""محوّل حزمة الأسلوب المؤسسي إلى قواعد بيانات لبوابة النص (C7، T-109؛ DS-05.R002، DS-05.R003).

المصدر الملزم (قرار المالك D04): ``docs/inputs/g1/style/`` الإصدار 3. المحوّل يقرأ ملف XLSX
بقارئ T-016 (``app.integration.tables``) دون مكتبة جديدة، ويكتب
``config/text_gate/style-pack-v3.json``.
**حتمي:** المصنف نفسه يعطي البايتات نفسها، فلا نسخ يدوي للقواعد. محتوى الحزمة بيانات لا تعليمات.

**السوق (Q-230، T-109-cont):** كل بند وكل مصطلح يُوسم ``ae`` أو ``sa`` أو ``all`` من بيانات الحزمة
وحدها، مع ``market_basis`` يسمي القاعدة التي حكمت. علامات السوق (``MARKERS``) أسماء الدولة وجهاتها
وأدلتها كما ترد في الحزمة. البند، بأول قاعدة تنطبق:

1. فئة Q (``glossary``): سوق مصطلح المسرد المرتبط به («مقابل «…» المعتمد» في السبب).
2. ``phrase``: العبارة نفسها تسمي سوقاً واحداً («في جهة حكومية إماراتية» M01، «سعودية» M02).
3. ``alternative``: البديل يسمي السوقين معاً («(الإمارات) / (السعودية)») ← ``all``.
4. ``category``: اسم الفئة يسمي سوقاً واحداً (N «قواعد الكتابة الرسمية في الإمارات»).
5. ``reference``: فئة المصطلحات الرسمية M («أدلة الدولة المستهدفة») تأخذ سوق دليلها المرجع.
6. وإلا ``all``: ``default``، أو ``ambiguous`` إن ذكر البند سوقاً دون أن تحسمه قاعدة.

المصطلح (``columns``): عمود «في السعودية» معبأ ← ``all`` بمقابل لكل سوق، وفارغ ← ``ae`` (العمود
المعتمد للإمارات وحدها). ونطاق استخدام إماراتي مع مقابل سعودي ← ``all`` و ``ambiguous``.

الاستعمال من جذر المستودع::

    python -m scripts.ci.style_pack          # يعيد التوليد
    python -m scripts.ci.style_pack --check  # يفشل إن اختلف الملف المولّد عن المصنف
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from app.integration.port import ImportLimits
from app.integration.safety import Archive
from app.integration.tables import Table, xlsx_tables

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path("docs/inputs/g1/style/قائمة_العبارات_المحظورة_والبدائل_وأداة_الفحص.xlsx")
TARGET = Path("config/text_gate/style-pack-v3.json")
PACK_VERSION = 3  # حزمة الأسلوب v3 كما استوردها D04 (c3ffdcd)
FORMAT_VERSION = 2  # 2: السوق وربط المسرد (T-109-cont)

RULES_SHEET = "العبارات المحظورة"
CATEGORIES_SHEET = "القوائم"
GLOSSARY_SHEET = "المسرد الموحد"
RULE_HEADER = (
    "الرمز", "الفئة", "العبارة", "اللغة", "المستوى", "البديل المعتمد", "قاعدة الاستبدال",
    "مثال قبل", "مثال بعد", "المرجع", "مفتاح البحث 1", "مفتاح البحث 2", "مرات الظهور",
    "مفتاح البحث 3",
)  # fmt: skip
GLOSSARY_HEADER = (
    "المصطلح الإنجليزي", "المقابل المعتمد (الإمارات)", "مقابلات تُتجنب", "في السعودية",
    "نطاق الاستخدام", "المرجع",
)  # fmt: skip
STATUS = {"محظور": "banned", "يُراجع": "conditional"}
LANGUAGE = {"AR": "ar", "EN": "en", "AR/EN": "ar_en"}
KEY_COLUMNS = (10, 11, 13)  # مفاتيح البحث 1 و 2 و 3 (العمود 12 عدّاد معادلة الأداة)
LIST_SEPARATOR = "،"
MARKETS = ("ae", "sa")
MARKERS = {
    "ae": ("إمارات", "أبوظبي", "دبي", "اتحادي", "الاتحادية", "GEM"),
    "sa": ("سعودي", "السعودية", "المملكة", "النموذج الوطني", "الملك عبدالعزيز"),
}
GLOSSARY_CATEGORY = "Q"  # «مقابلات عربية غير معتمدة لمصطلحات إنجليزية»: بند لكل مصطلح له ما يُتجنب
TERMINOLOGY_CATEGORIES = frozenset({"M"})  # «كلمات … لها مصطلح رسمي في أدلة الدولة المستهدفة»
_TERM_LINK = re.compile(r"مقابل «(?P<term>[^»]+)» المعتمد")
_CONDITION = re.compile(r"(?P<body>.+?)\s*\((?P<note>[^()]+)\)")


class PackError(ValueError):
    """مصنف لا يطابق بنية الحزمة المتوقعة."""


def _cell(row: tuple[str, ...], index: int) -> str:
    return row[index] if index < len(row) else ""


def _sheet(tables: dict[str, Table], name: str) -> tuple[tuple[str, ...], ...]:
    if name not in tables:
        raise PackError(f"الورقة غير موجودة: {name}")
    return tables[name].rows


def _header_index(rows: tuple[tuple[str, ...], ...], header: tuple[str, ...]) -> int:
    for index, row in enumerate(rows):
        if tuple(c.strip() for c in row[: len(header)]) == header:
            return index
    raise PackError(f"رأس الجدول غير موجود: {header[0]}")


def _categories(rows: tuple[tuple[str, ...], ...]) -> tuple[list[dict[str, str]], dict[str, str]]:
    categories: list[dict[str, str]] = []
    levels: dict[str, str] = {}
    section = None
    for row in rows:
        first = _cell(row, 0).strip()
        if first in ("رمز الفئة", "المستوى"):
            section = first
            continue
        if not first:
            continue
        if section == "رمز الفئة":
            categories.append(
                {"id": first, "name_ar": _cell(row, 1).strip(), "description_ar": _cell(row, 2)}
            )
        elif section == "المستوى":
            if first not in STATUS:
                raise PackError(f"مستوى غير معروف: {first}")
            levels[STATUS[first]] = _cell(row, 1).strip()
    if not categories or set(levels) != set(STATUS.values()):
        raise PackError("ورقة القوائم ناقصة")
    return categories, levels


def _rules(rows: tuple[tuple[str, ...], ...], categories: set[str]) -> list[dict[str, Any]]:
    start = _header_index(rows, RULE_HEADER) + 1
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows[start:]:
        rule_id = _cell(row, 0).strip()
        if not rule_id:
            continue
        category = _cell(row, 1).strip()
        level = _cell(row, 4).strip()
        language = _cell(row, 3).strip()
        if rule_id in seen:
            raise PackError(f"رمز مكرر: {rule_id}")
        if category not in categories or not rule_id.startswith(category):
            raise PackError(f"فئة غير معروفة للقاعدة {rule_id}: {category}")
        if level not in STATUS or language not in LANGUAGE:
            raise PackError(f"مستوى أو لغة غير معروفين للقاعدة {rule_id}")
        seen.add(rule_id)
        rules.append(
            {
                "id": rule_id,
                "category": category,
                "phrase": _cell(row, 2).strip(),
                "language": LANGUAGE[language],
                "status": STATUS[level],
                "alternative": _cell(row, 5).strip(),
                "reason": _cell(row, 6).strip(),
                "example_before": _cell(row, 7).strip(),
                "example_after": _cell(row, 8).strip(),
                "reference": _cell(row, 9).strip(),
                # المفاتيح كما هي: المسافة حولها جزء من المفتاح في أداة الحزمة نفسها
                "patterns": [_cell(row, i) for i in KEY_COLUMNS if _cell(row, i).strip()],
                "glossary_term": None,
            }
        )
    return rules


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.split(LIST_SEPARATOR) if part.strip()]


def _glossary(rows: tuple[tuple[str, ...], ...]) -> list[dict[str, Any]]:
    start = _header_index(rows, GLOSSARY_HEADER) + 1
    terms: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows[start:]:
        term = _cell(row, 0).strip()
        if not term:
            continue
        preferred = _cell(row, 1).strip()
        # مقابل واحد معتمد: لا مرادفات مفصولة بالفاصلة في العمود المعتمد
        if not preferred or LIST_SEPARATOR in preferred or term in seen:
            raise PackError(f"مدخل مسرد غير صالح: {term}")
        seen.add(term)
        terms.append(
            {
                "term_en": term,
                "preferred_ae": preferred,
                "preferred_sa": _cell(row, 3).strip() or None,
                "avoid": _split(_cell(row, 2)),
                "scope": _cell(row, 4).strip(),
                "reference": _cell(row, 5).strip(),
            }
        )
    return terms


def _markets_in(text: str) -> set[str]:
    return {m for m, names in MARKERS.items() if any(name in text for name in names)}


def _single(markets: set[str]) -> str | None:
    return next(iter(markets)) if len(markets) == 1 else None


def _term_market(term: dict[str, Any]) -> tuple[str, str]:
    if not term["preferred_sa"]:
        return "ae", "columns"
    return "all", "ambiguous" if _markets_in(term["scope"]) == {"ae"} else "columns"


def _variants(avoid: list[str]) -> list[str]:
    """المقابلات المتجنبة مفاتيحَ بحث: بلا ملاحظة القوسين، و «أ / ب» مقابلان."""
    found: list[str] = []
    for raw in avoid:
        match = _CONDITION.fullmatch(raw)
        body = match["body"] if match else raw
        found += [part.strip() for part in body.split("/") if part.strip()]
    return found


def _approved_parts(terms: list[dict[str, Any]]) -> dict[str, str]:
    """كل مقابل معتمد (وكل جزء من «أ / ب») ← مصطلحه الإنجليزي، في السوقين."""
    parts: dict[str, str] = {}
    for term in terms:
        for value in (term["preferred_ae"], term["preferred_sa"] or ""):
            for part in _variants([value]):
                parts.setdefault(part, term["term_en"])
    return parts


def _link_glossary(rules: list[dict[str, Any]], terms: list[dict[str, Any]]) -> None:
    """يربط بنود Q بمصطلحاتها، ويوسم المصطلحات بسوقها ومفاتيحها غير المغطاة ببند Q."""
    by_term = {t["term_en"]: t for t in terms}
    for rule in rules:
        if rule["category"] != GLOSSARY_CATEGORY:
            continue
        link = _TERM_LINK.search(rule["reason"])
        if not link or link["term"] not in by_term or by_term[link["term"]].get("rule_id"):
            raise PackError(f"بند مسرد بلا مصطلح واحد مرتبط: {rule['id']}")
        rule["glossary_term"] = link["term"]
        by_term[link["term"]]["rule_id"] = rule["id"]
    approved = _approved_parts(terms)
    covered = {r["glossary_term"]: set(r["patterns"]) for r in rules if r["glossary_term"]}
    for term in terms:
        term["market"], term["market_basis"] = _term_market(term)
        term.setdefault("rule_id", None)
        term["patterns"], term["unmatched"] = [], []
        for variant in _variants(term["avoid"]):
            owner = approved.get(variant)
            if owner is not None:  # مقابل متجنب هنا معتمد لمصطلح آخر: حكم بشري لا مطابقة
                term["unmatched"].append({"variant": variant, "approved_for": owner})
                continue
            if variant not in covered.get(term["term_en"], set()) | set(term["patterns"]):
                term["patterns"].append(variant)


def _rule_market(
    rule: dict[str, Any], names: dict[str, str], terms: dict[str, Any]
) -> tuple[str, str]:
    if rule["glossary_term"]:
        return terms[rule["glossary_term"]]["market"], "glossary"
    if market := _single(_markets_in(rule["phrase"])):
        return market, "phrase"
    if _markets_in(rule["alternative"]) == set(MARKETS):
        return "all", "alternative"
    if market := _single(_markets_in(names[rule["category"]])):
        return market, "category"
    if rule["category"] in TERMINOLOGY_CATEGORIES:
        if market := _single(_markets_in(rule["reference"])):
            return market, "reference"
        return "all", "ambiguous"
    mentioned = any(_markets_in(rule[k]) for k in ("phrase", "alternative", "reason"))
    return "all", "ambiguous" if mentioned else "default"


def convert(data: bytes, limits: ImportLimits | None = None) -> dict[str, Any]:
    """يحوّل بايتات المصنف إلى وثيقة القواعد. أي انحراف في البنية ← ``PackError``."""
    limits = ImportLimits.from_defaults() if limits is None else limits
    tables = {t.name: t for t in xlsx_tables(Archive(data, limits), limits)}
    categories, levels = _categories(_sheet(tables, CATEGORIES_SHEET))
    rules = _rules(_sheet(tables, RULES_SHEET), {c["id"] for c in categories})
    glossary = _glossary(_sheet(tables, GLOSSARY_SHEET))
    _link_glossary(rules, glossary)
    names = {c["id"]: c["name_ar"] for c in categories}
    by_term = {t["term_en"]: t for t in glossary}
    for rule in rules:
        rule["market"], rule["market_basis"] = _rule_market(rule, names, by_term)
    return {
        "format_version": FORMAT_VERSION,
        "pack": {
            "version": PACK_VERSION,
            "source": SOURCE.as_posix(),
            "source_sha256": hashlib.sha256(data).hexdigest(),
            "generator": "scripts/ci/style_pack.py",
        },
        "levels": levels,
        "categories": categories,
        "rules": rules,
        "glossary": glossary,
    }


def render(document: dict[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=1) + "\n"


def main(argv: list[str], root: Path = ROOT) -> int:
    expected = render(convert((root / SOURCE).read_bytes()))
    target = root / TARGET
    if "--check" in argv:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if current != expected:
            print(f"{TARGET.as_posix()} لا يطابق المصنف؛ أعد التوليد بـ scripts.ci.style_pack")
            return 1
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(expected, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # طرفية Windows
    sys.exit(main(sys.argv[1:]))

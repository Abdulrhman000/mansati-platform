"""قراءة ملف أداة التصفير إلى نسخة قواعد وحساب كل ما فيه (C25، T-203؛ DS-04، T-200 §2 و §4).

**مدخل محايد:** خلايا الملف بيانات. لا تُحسب معادلة ولا تُنفَّذ، ونص المعادلة يُقارن فقط. وما يُنقل من
معادلة رقمه وحده (حدود التعقيد، وسقف نضج WP-05، وجاهزية بيانات الوكيل)، بشرط أن يطابق شكلها المعروف.

**لا فقد:** كل عنصر في الأوراق المقروءة له سطر في ``items``: ``imported`` بموضعه في القواعد، أو
``matched`` (منطق مطابق لما في محرك الفرز)، أو ``not_imported`` بسببه. وكل ورقة في ``sheets``. ما لا
يعرفه المستورد يظهر بسببه ``unknown``، ولا يُسقط بصمت.

**كله أو لا شيء:** ملف آخر، أو قيمة ناقصة، أو معادلة محل رقم، أو منطق معدّل ← ``problems`` بلا نسخة.

الأسباب والمواضع والبصمات في ``config/zero_bureaucracy/tool-map.json``. والأساس آخر نسخة قواعد
للجهة، أو نسخة المنصة إن لم تكن لها نسخة: ما لا يقوله الملف يبقى فيه بقيمته ووسمه.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.engines.api import PATTERNS, STEP_PATTERNS
from app.integration.api import Book, Cell

MAP_PATH = Path(__file__).resolve().parents[2] / "config" / "zero_bureaucracy" / "tool-map.json"
PATTERN_SHEET, SETTINGS_SHEET = "48_Pattern_Library", "01B_Settings_Engine"
LISTS_SHEET, COMPLEXITY_SHEET = "01_Lists_Settings", "47_Digital_Complexity"
DICTIONARY_TITLE, HUMAN_TITLE = "قاموس عبارات أنماط الخطوة", "اختبار الفعل البشري"
VERSION_CELL = ("26_Product_Version_Control", "A6")
PATTERN_HEADER = {"A5": "رمز النمط", "B5": "اسم النمط", "D5": "العتبة"}
IMPORTED, MATCHED, NOT_IMPORTED = "imported", "matched", "not_imported"
MAX_TEXT = 2000
MAX_NUMBER = 10**12
_REF = re.compile(r"([A-Z]+)(\d+)\Z")
_NUMBER = re.compile(r"-?\d{1,15}(\.\d{1,17})?([eE][+-]?\d{1,2})?\Z")
_CODE = re.compile(r"[A-Z]{2,4}-\d{2}\Z")
_SCORE = re.compile(r'IF\(OR\(\$A6="",\$C6<>"نعم"\),"",ROUND\(MIN\(100,(.+)\),0\)\)\Z')
_TERM = re.compile(r"MIN\((\d+),(?:\$([D-I])6|\(\$([D-I])6-(\d+)\))([*/])(\d+(?:\.\d+)?)\)\Z")
_FIELDS = {"D": "screens", "E": "fields", "F": "back_approvals", "G": "manual_interventions",
           "H": "data_rerequests", "I": "systems"}  # fmt: skip
Problem = dict[str, Any]


@lru_cache(maxsize=1)
def tool_map() -> Mapping[str, Any]:
    loaded: dict[str, Any] = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    return loaded


def wanted_sheets() -> Collection[str]:
    return [n for n, s in tool_map()["sheets"].items() if s["reason"].startswith("read")]


@dataclass
class ToolRead:
    """``content`` نسخة القواعد، أو ``None`` مع ``problems``."""

    content: dict[str, Any] | None = None
    items: list[dict[str, Any]] = field(default_factory=list)
    sheets: list[dict[str, Any]] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    tool_version: str | None = None
    """رقم النسخة المكتوب في الملف نفسه."""


def logic_digest(formula: str) -> str:
    """بصمة نص المعادلة. اقتباس اسم الورقة يغيره Excel عند الحفظ، فلا يدخل فيها."""
    return hashlib.sha256(formula.replace("'", "").encode()).hexdigest()


def number(text: str | None) -> Decimal | None:
    """الرقم كما كُتب: ``0.14999999999999999`` التي يخزنها Excel هي ``0.15``."""
    if text is None or _NUMBER.match(text) is None or abs(float(text)) > MAX_NUMBER:
        return None
    return Decimal(repr(float(text))).normalize()


def plain(value: Decimal) -> str:
    return format(value, "f")


def read_tool(
    book: Book, base: Mapping[str, Any], platform: Mapping[str, Any] | None = None
) -> ToolRead:
    """``base`` ما يبقى منه ما لا يقوله الملف. و ``platform`` نسخة المنصة: ما خالفها في الملف عايرته
    الجهة. وبلا ``platform`` كل قيمة من ملف المالك نفسه (توليد نسخة المنصة)."""
    return _Reader(book, base, platform).run()


class _Reader:
    def __init__(
        self, book: Book, base: Mapping[str, Any], platform: Mapping[str, Any] | None
    ) -> None:
        self.book, self.map, self.platform = book, tool_map(), platform
        self.content: dict[str, Any] = copy.deepcopy(dict(base))
        self.out = ToolRead()
        self.ksa = re.compile(self.map["ksa_pattern"])
        self.names: dict[tuple[str, str], str] = {}
        known = self.map["settings"]  # اسم ثانٍ للخلية نفسها لا يحجب اسم الإعداد المعروف
        for name, (sheet, ref) in sorted(book.names.items(), key=lambda n: (n[0] not in known, n)):
            self.names.setdefault((sheet, ref.split(":")[0]), name)
        self.found: dict[str, tuple[Decimal, str]] = {}
        """قيم الإعدادات التي تدخل القواعد: الاسم، وقيمته، وموضعه."""

    def run(self) -> ToolRead:
        out = self.out
        missing = [s for s in wanted_sheets() if s not in self.book.cells]
        for sheet in missing:
            self.problem(sheet, None, "missing_sheet",
                         f"ليس ملف أداة التصفير المعروف: الورقة «{sheet}» غير موجودة")  # fmt: skip
        if missing or not self._headers():
            return ToolRead(problems=out.problems)
        self._patterns()
        self._dictionary()
        self._settings()
        self._formulas()
        self._human_act()
        self._lists()
        for sheet, area in self.map["coded"].items():
            self._coded(sheet, area)
        self._sheets()
        if out.problems:
            return ToolRead(problems=out.problems)
        self._ranking()
        out.content, out.tool_version = self.content, self.text(*VERSION_CELL)
        return out

    # --- الأدوات ---

    def problem(self, sheet: str, cell: str | None, code: str, message: str) -> None:
        self.out.problems.append({"sheet": sheet, "cell": cell, "code": code, "message": message})

    def cell(self, sheet: str, ref: str) -> Cell:
        return self.book.cells[sheet].get(ref, Cell(None))

    def text(self, sheet: str, ref: str) -> str | None:
        return self.cell(sheet, ref).value

    def words(self, sheet: str, row: int) -> tuple[str | None, str | None]:
        """الرمز والنص في العمودين A و B. معادلة محل أحدهما مشكلة."""
        found = [self.cell(sheet, f"{c}{row}") for c in "AB"]
        for column, cell in zip("AB", found, strict=True):
            if cell.formula is not None:
                self.problem(sheet, f"{column}{row}", "invalid_value",
                             "في الخلية معادلة، والمستورد لا يحسب معادلات؛ اكتب النص")  # fmt: skip
        return found[0].value, found[1].value

    def item(
        self, area: str, sheet: str, cell: str, label: str, value: str | None, *,
        target: str | None = None, reason: str | None = None, status: str | None = None,
    ) -> None:  # fmt: skip
        if value is not None and len(value) > MAX_TEXT:
            self.problem(sheet, cell, "text_too_long", f"نص أطول من {MAX_TEXT} حرف")
        self.out.items.append({
            "area": area, "sheet": sheet, "cell": cell, "label": label, "value": value,
            "status": status or (NOT_IMPORTED if target is None else IMPORTED),
            "target": target, "reason": reason,
            "ksa": self.ksa.search(f"{label} {value or ''}") is not None,
        })  # fmt: skip

    def amount(self, sheet: str, ref: str) -> Decimal | None:
        """رقم مكتوب في الخلية. معادلة أو نص أو فراغ مشكلة، لا صفر."""
        cell = self.cell(sheet, ref)
        value = None if cell.formula is not None else number(cell.value)
        if value is None or value < 0:
            why = ("في الخلية معادلة، والمستورد لا يحسب معادلات؛ اكتب الرقم" if cell.formula
                   is not None else "قيمة لازمة غير موجودة، أو ليست رقماً من صفر فأكثر")  # fmt: skip
            self.problem(sheet, ref, "invalid_value", why)
            return None
        return value

    def value(self, amount: Decimal, source: str, part: str, key: str = "") -> dict[str, Any]:
        """قيمة بأساسها: ما خالف نسخة المنصة رقمٌ عايرته الجهة في ملفها."""
        kept = None if self.platform is None else self.platform[part]
        if kept is not None and part == "patterns":
            kept = next(p["threshold"] for p in kept if p["code"] == key)
        elif kept is not None and key:
            kept = kept[key]
        same = kept is None or Decimal(str(kept["value"])) == amount
        return {"value": plain(amount), "basis": "sourced" if same else "calibrated",
                "source_ar": f"ملف الأداة، {source}"}  # fmt: skip

    def rows(self, sheet: str) -> Iterator[int]:
        found = {int(m[2]) for ref in self.book.cells[sheet] if (m := _REF.match(ref))}
        yield from sorted(found)

    def title(self, title: str) -> int:
        """سطر العنوان في ورقة الأنماط؛ فُحص وجوده في ``_headers``."""
        return next(r for r in self.rows(PATTERN_SHEET)
                    if self.text(PATTERN_SHEET, f"A{r}") == title)  # fmt: skip

    def _headers(self) -> bool:
        sheet = PATTERN_SHEET
        titles = {self.text(sheet, f"A{r}") for r in self.rows(sheet)}
        good = all(self.text(sheet, ref) == text for ref, text in PATTERN_HEADER.items())
        if not good or not {DICTIONARY_TITLE, HUMAN_TITLE} <= titles:
            self.problem(sheet, "A5", "not_the_tool",
                         "عناوين ورقة الأنماط أو القاموس ليست عناوين الأداة المعروفة")  # fmt: skip
            return False
        return True

    # --- ورقة الأنماط ---

    def _patterns(self) -> None:
        """نمط أزالته الجهة من نسختها يعود من نسخة المنصة، لأن الملف يذكره؛ ويظهر في الفرق."""
        sheet, kept = (
            PATTERN_SHEET,
            {
                p["code"]: copy.deepcopy(p)
                for p in (*(self.platform or {}).get("patterns", ()), *self.content["patterns"])
            },
        )
        self.content["patterns"] = list(kept.values())
        seen = []
        for r in self.rows(sheet):
            if not 5 < r < self.title(DICTIONARY_TITLE):
                continue
            code, name = self.words(sheet, r)
            if code not in PATTERNS or name is None or code in seen:
                self.problem(sheet, f"A{r}", "unknown_pattern",
                             "رمز نمط غير معروف أو مكرر أو بلا اسم")  # fmt: skip
                continue
            seen.append(code)
            if self.book.names.get(f"PAT_T{int(code[3:])}") != (sheet, f"D{r}"):
                self.problem(sheet, f"D{r}", "moved_name",
                             f"اسم العتبة PAT_T{int(code[3:])} لا يشير إلى هذه الخلية")  # fmt: skip
            pattern, limit = kept[code], self.amount(sheet, f"D{r}")
            self.item("patterns", sheet, f"B{r}", code, name, target=f"patterns.{code}.name_ar")
            pattern["name_ar"] = name
            if limit is not None:
                pattern["threshold"] = self.value(limit, f"{sheet}!D{r}", "patterns", code)
                self.item("patterns", sheet, f"D{r}", code, plain(limit),
                          target=f"patterns.{code}.threshold")  # fmt: skip
            rest = [self.text(sheet, f"{c}{r}") for c in "CEFGHI"]
            self.item("patterns", sheet, f"C{r}:I{r}", code, _joined(rest),
                      reason="pattern_text")  # fmt: skip
            tail = "" if pattern["drives"] else ": لا يختار علاجاً، فهو مؤشر فقط"
            pattern["source_ar"] = f"ملف الأداة، 50_Treatment_Engine!G6{tail} (T-200 §2 و §4)"
        for code in [c for c in PATTERNS if c not in seen]:
            self.problem(sheet, None, "missing_pattern", f"النمط {code} غير موجود")

    def _dictionary(self) -> None:
        """الأولوية رقم السطر: أول تطابق من الأعلى يفوز في الأداة."""
        sheet, phrases = PATTERN_SHEET, {}
        for r in self.rows(sheet):
            if not self.title(DICTIONARY_TITLE) + 2 < r < self.title(HUMAN_TITLE):
                continue
            code, phrase = self.words(sheet, r)
            if code is None and phrase is None:
                continue  # سطر فارغ متروك لعبارات الجهة، وفيه معادلة العمود C وحدها
            if code not in STEP_PATTERNS or phrase is None or not 2 <= len(phrase) <= 100:
                self.problem(sheet, f"A{r}", "invalid_phrase",
                             "العبارة من 2 إلى 100 حرف، ورمزها من WP-09 إلى WP-14")  # fmt: skip
            elif phrase in phrases:
                self.item("dictionary", sheet, f"B{r}", code, phrase, reason="repeated_phrase")
            else:
                phrases[phrase] = {"phrase": phrase, "pattern": code, "priority": r}
                self.item("dictionary", sheet, f"B{r}", code, phrase,
                          target=f"dictionary.{phrase}")  # fmt: skip
        self.content["dictionary"] = list(phrases.values())
        self.content["dictionary_source_ar"] = (
            f"ملف الأداة، {sheet} العمودان A و B: أولوية كل عبارة رقم سطرها، وأول تطابق يفوز"
        )

    def _human_act(self) -> None:
        for r in self.rows(PATTERN_SHEET):
            if r > self.title(HUMAN_TITLE) + 2:
                cells = [self.text(PATTERN_SHEET, f"{c}{r}") for c in "CDFGH"]
                self.item("human_act", PATTERN_SHEET, f"A{r}:H{r}",
                          self.text(PATTERN_SHEET, f"A{r}") or "", _joined(cells),
                          reason="human_act")  # fmt: skip

    # --- الإعدادات ---

    def _settings(self) -> None:
        sheet, known = SETTINGS_SHEET, self.map["settings"]
        for name in known:
            at, ref = self.book.names.get(name, ("", ""))
            first = ref.split(":")[0]
            if at != sheet or first[0] != "B" or self.names[at, first] != name:
                self.problem(sheet, None, "missing_setting", f"الإعداد {name} غير موجود")
        for r in self.rows(sheet):
            cell, name = self.cell(sheet, f"B{r}"), self.names.get((sheet, f"B{r}"))
            if name is None and cell == Cell(None):
                continue  # عنوان قسم أو ملاحظة: لا قيمة في العمود B
            label = self.text(sheet, f"A{r}") or f"B{r}"
            columns = "BCDEFG" if name is None or name.startswith("BND_") else "B"
            value = _joined([self.text(sheet, f"{c}{r}") for c in columns])
            rule = known.get(name) or self.map["unnamed_settings"].get(f"B{r}")
            rule = rule or {"reason": "unknown"}
            amount = self.amount(sheet, f"B{r}") if "target" in rule else None
            if name is not None and amount is not None:
                self.found[name] = (amount, f"{sheet}!B{r} ({name})")
                self._threshold(rule["target"], amount, self.found[name][1])
            self.item("settings", sheet, f"B{r}", name or label, value, target=rule.get("target"),
                      reason=rule.get("reason"))  # fmt: skip

    def _threshold(self, target: str, amount: Decimal, source: str) -> None:
        part, _, key = target.partition(".")
        if part == "thresholds":
            self.content[part][key] = self.value(amount, source, part, key)

    def _ranking(self) -> None:
        """أوزان الترتيب من خلاياها، بلا مشاكل قبلها. وزن العدستين 50/50 يقسم وزن المتعامل."""
        stated = set(self.map["ranking"].values())
        ours = {c["key"]: c for c in (self.platform or self.content)["ranking"]}
        rows = {c["key"]: c for c in self.content["ranking"]}
        rows |= {key: copy.deepcopy(ours[key]) for key in stated}  # البنية ثابتة والأوزان من الملف
        self.content["ranking"] = list(rows.values())
        for name, key in self.map["ranking"].items():
            weight, source = self.found[name]
            rows[key].update(weight=plain(weight), source_ar=f"ملف الأداة، {source}")
        lenses = {n: self.found[n][0] for n in ("PV_W_Customer", "PV_W_Gov", "CV_W_Aggregate",
                                               "CV_W_Individual")}  # fmt: skip
        whole = lenses["CV_W_Aggregate"] + lenses["CV_W_Individual"]
        weights = {"processing_minutes": lenses["PV_W_Gov"]}
        for measure, lens in (("customer_minutes_yearly", "CV_W_Aggregate"),
                              ("customer_minutes", "CV_W_Individual")):  # fmt: skip
            share = lenses["PV_W_Customer"] * lenses[lens] / whole if whole else whole
            weights[measure] = share.quantize(Decimal("0.000001")).normalize()
        for measure in rows["value"]["measures"]:
            measure["weight"] = plain(weights[measure["key"]])
        cells = " و ".join(self.found[n][1].partition("!")[2] for n in lenses)
        rows["value"]["source_ar"] += f"، وعدساتها {cells}"
        rows["complexity"]["source_ar"] += "؛ المقسوم عدد الأنماط المفعّلة لا 8 (T-200 §2)"

    # --- منطق المعادلات ---

    def _formulas(self) -> None:
        """معادلات السطر الأول من أوراق طبقة الإجراءات، فهي مكررة لكل سطر."""
        for sheet, columns in self.map["formulas"].items():
            for ref, cell in self.book.cells[sheet].items():
                match = _REF.match(ref)
                if match is None or match[2] != "6" or cell.formula is None:
                    continue
                rule = columns.get(match[1], {"reason": "unknown"})
                label = self.text(sheet, f"{match[1]}5") or match[1]
                self._formula(sheet, ref, label, cell.formula, rule)
            for column in [c for c, rule in columns.items() if "reason" not in rule]:
                if self.cell(sheet, f"{column}6").formula is None:
                    self._changed(sheet, f"{column}6")
        for place, rule in self.map["single_formulas"].items():
            sheet, _, ref = place.partition("!")
            self._formula(sheet, ref, rule["label"], self.cell(sheet, ref).formula or "", rule)

    def _changed(self, sheet: str, ref: str) -> None:
        self.problem(sheet, ref, "changed_logic",
                     "معادلة هذه القاعدة ليست معادلة الأداة المعروفة، والمستورد لا يفسر منطقاً "
                     "معدّلاً؛ سجّل التعديل في نسخة القواعد يدوياً")  # fmt: skip

    def _formula(
        self, sheet: str, ref: str, label: str, text: str, rule: Mapping[str, Any]
    ) -> None:
        if reason := rule.get("reason"):
            self.item("formulas", sheet, ref, label, None, reason=reason)
        elif "sha256" in rule:
            if logic_digest(text) != rule["sha256"]:
                self._changed(sheet, ref)
            self.item("formulas", sheet, ref, label, None, status=MATCHED,
                      reason=rule.get("note", "same_logic"))  # fmt: skip
        elif "literal" in rule:
            before, _, after = rule["literal"].partition("{n}")
            body = text.replace("'", "")
            middle = body[len(before) : len(body) - len(after)]
            amount = number(middle)
            if amount is None or body != before + middle + after:
                self._changed(sheet, ref)
                return
            target, source = rule["target"], f"{sheet}!{ref}"
            self._threshold(target, amount, source)
            if target == "ranking_minimum":
                self.content[target] = self.value(amount, source, target)
            self.item("formulas", sheet, ref, label, plain(amount), target=target)
        else:
            self._complexity(sheet, ref, label, text)

    def _complexity(self, sheet: str, ref: str, label: str, text: str) -> None:
        """``min(سقف، قيمة × مضاعف)`` لكل حد. عيب −5 في الأداة (D5) لا يُنقل: المحرك لا ينزل عن
        الصفر، والفارغ حالة ناقصة."""
        score = _SCORE.match(text)
        parts = re.split(r"\+(?=MIN\()", score[1]) if score else []
        found = [_TERM.match(p) for p in parts]
        terms = []
        for m in found:
            factor = Decimal(0) if m is None else Decimal(m[6])
            if m is None or (m[5] == "/" and not factor):
                continue  # حد غير معروف الشكل: العدد أدناه يرفض المعادلة
            if m[5] == "/":
                factor = (Decimal(1) / factor).quantize(Decimal("0.000001"))
            terms.append({"field": _FIELDS[m[2] or m[3]], "offset": m[4] or "0", "cap": m[1],
                          "multiplier": plain(factor.normalize()),
                          "source_ar": f"ملف الأداة، {sheet}!{ref}"})  # fmt: skip
        if sorted(t["field"] for t in terms) != sorted(_FIELDS.values()) or len(parts) != len(
            terms
        ):
            self._changed(sheet, ref)
            return
        self.content["complexity"] = terms
        shown = "؛ ".join(f"{t['field']}: −{t['offset']} ×{t['multiplier']} ≤{t['cap']}"
                         for t in terms)  # fmt: skip
        self.item("formulas", sheet, ref, label, shown, target="complexity")

    # --- ما لا يدخل القواعد ---

    def _lists(self) -> None:
        for r in self.rows(LISTS_SHEET):
            name, value = (self.text(LISTS_SHEET, f"{c}{r}") for c in "AB")
            if r > 5 and (name or self.cell(LISTS_SHEET, f"B{r}") != Cell(None)):
                reason = self.map["lists"].get(name, "unknown")
                self.item("lists", LISTS_SHEET, f"B{r}", name or "", value, reason=reason)

    def _coded(self, sheet: str, area: Mapping[str, str]) -> None:
        """أسطر برمز في العمود A: معايير الاختيار والجاهزية والنضج. وسطر ليس رمزاً ولا عنواناً معروفاً
        في الأداة يظهر ``unknown``."""
        titles = tuple(self.map["titles"][sheet])
        for r in self.rows(sheet):
            code = self.text(sheet, f"A{r}")
            for column, kept in self.map["side_tables"].get(sheet, {}).items():
                if (side := self.text(sheet, f"{column}{r}")) is not None and r > 6:
                    self.item("criteria", sheet, f"{column}{r}", column, side, reason=kept)
            if code is None or code.startswith(titles):
                continue
            refs = [f"{c}{r}" for c in "BCDEFGHIJK"]
            value = _joined([None if self.cell(sheet, ref).formula is not None
                             else self.text(sheet, ref) for ref in refs])  # fmt: skip
            known = area.get(code.partition("-")[0]) if _CODE.match(code) else None
            self.item("criteria", sheet, f"A{r}:K{r}", code, value,
                      reason=known or "unknown")  # fmt: skip

    def _sheets(self) -> None:
        known = self.map["sheets"]
        for name in self.book.sheets:
            sheet = known.get(name, {"reason": "unknown_sheet"})
            self.out.sheets.append({"sheet": name, "reason": sheet["reason"],
                                    "ksa": bool(sheet.get("ksa"))})  # fmt: skip


def _joined(values: list[str | None]) -> str | None:
    return " | ".join(v for v in values if v is not None) or None

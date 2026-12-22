"""الإطار كبيانات (C3، S3؛ DS-03.R027، DS-06.R002، DS-06.R003، DS-06.R005): صافٍ بلا قاعدة ولا شبكة.

- **الأنواع** (``FRAMEWORK_TYPES``): كل أنواع C3 بيانات بلا كود لكل نوع، ومنها ``zero_bureaucracy``
  (Q-225..Q-228: قيم الأداة بيانات في نسخة).
- **البنية:** شجرة بعمق غير محدد في الكود (السقف إعداد ``framework.structure.max_depth``)، لكل
  عقدة رمز ونوع (``KINDS``) وأصل وترتيب ووزن. ``accelerator`` و ``outcome`` نوعان مستقلان (منظومة
  أبوظبي: المحركات والمسرّع والنتيجة). عقد ``framework-criterion`` 1.2.1 يعرف ``criterion`` و
  ``subcriterion`` وحدهما؛ البقية مقترح 1.3.0 في وصف الـ PR.
- **المسطرة** (``rubric.py``): خصائص ونطاقات تغطية وسقوف ونجوم ومستويات، للإطار أو لعقدة.
- **النصوص** تُحفظ كما أدخلها المالك (CLAUDE.md §5) بعد قص الفراغ المحيط فقط.

الأوزان ``Decimal`` لا ``float``: مجموع أوزان الإخوة = 100 بالضبط (02 C3، حتمي).

**لا وزن مُخترع** (T-105-cont2): ``weight = None`` يعني أن المصدر لم ينشر وزناً، ولا يُعامل صفراً ولا
وزناً متساوياً. الإخوة كلهم بأوزان أو كلهم بلا أوزان. ``weight_source`` موضع الوزن في مصدره: معرّف
المرجع والإصدار والصفحة. بنود ``iso_standard`` تُطبَّق ولا تُوزن، فلا وزن فيها. و ``internal_award``
لا يُنشر حتى يدخل المستأجر أوزانه كاملة (Q-290).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
from typing import Any

from app.framework.issues import Issue
from app.framework.rubric import PART_AR, Rubric, check_rubric

FRAMEWORK_TYPES = ("award", "internal_award", "star_rating", "zero_bureaucracy", "iso_standard",
                   "methodology", "custom")  # fmt: skip
KINDS = ("dimension", "criterion", "subcriterion", "requirement", "accelerator", "outcome")
CONTRACT_KINDS = frozenset({"criterion", "subcriterion"})
"""ما يعرفه ``framework-criterion`` 1.2.1 من ``kind``."""
EVIDENCE_TYPES = ("document", "kpi_series")
REVIEW_STATES = ("not_required", "pending", "accepted")
CODE = re.compile(r"^[0-9A-Za-z.]{1,20}$")  # framework-criterion.code
FRAMEWORK_CODE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
WEIGHT = re.compile(r"^\d{1,3}(\.\d{1,4})?$")  # framework-criterion.weight
REFERENCE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,59}$")  # docs/inputs/reference-map.md
PERIOD = re.compile(r"^\d{4}(-Q[1-4]|-H[12])?$")  # framework-criterion.results_periods_required
HUNDRED = Decimal(100)
MAX_TITLE = 300
MAX_DESCRIPTION = 1000
MAX_CLAUSE = 40
MAX_EDITION = 60
UNWEIGHTED_TYPE = "iso_standard"
TENANT_WEIGHTED_TYPE = "internal_award"
MAX_INTENT = 2000
OBLIGATIONS = ("mandatory", "advisory")


@dataclass(frozen=True)
class WeightSource:
    """أين نُشر الوزن: معرّف المرجع كما في خريطة المراجع، وإصداره، ورقم الصفحة المطبوع."""

    reference_id: str
    edition: str
    page: int

    def as_dict(self) -> dict[str, Any]:
        return {"reference_id": self.reference_id, "edition": self.edition, "page": self.page}


@dataclass(frozen=True)
class EvidenceRequirement:
    description_ar: str
    weight: Decimal | None
    type: str = "document"
    requires_baseline: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {"description_ar": self.description_ar, "weight": weight_text(self.weight),
                "type": self.type, "requires_baseline": self.requires_baseline}  # fmt: skip


@dataclass(frozen=True)
class Node:
    code: str
    title_ar: str
    kind: str
    parent_code: str | None = None
    weight: Decimal | None = None
    """``None``: المصدر لم ينشر وزناً."""
    ordinal: int = 0
    title_en: str | None = None
    clause_ref: str | None = None
    results_periods: tuple[str, ...] = ()
    evidence: tuple[EvidenceRequirement, ...] = ()
    rubric: Rubric | None = None
    llm_assisted: bool = False
    review_status: str = "not_required"
    """``pending`` لعقدة اقترحها نموذج (``llm_assisted``) حتى يقبلها إنسان؛ لا نشر قبل ذلك."""
    intent_ar: str | None = None
    """نية المعيار (CR-004 البند 2، ``framework-criterion`` 1.4.0)؛ ``None`` لم تُدخل."""
    obligation: str | None = None
    """``mandatory`` أو ``advisory``؛ ``None`` غير محدد، ومحرك الفجوات يعامله إلزامياً."""
    weight_source: WeightSource | None = None

    def content(self) -> dict[str, Any]:
        """المحتوى الذي يُقارن في الفروق ويدخل بصمة النسخة (بلا حالة المراجعة). النية والإلزام
        ومصدر الوزن تدخل حين تُحدَّد فقط، فبصمة نسخة نُشرت قبلها لا تتغير."""
        source = None if self.weight_source is None else self.weight_source.as_dict()
        added = {"intent_ar": self.intent_ar, "obligation": self.obligation,
                 "weight_source": source}  # fmt: skip
        return {
            "code": self.code, "title_ar": self.title_ar, "title_en": self.title_en,
            "kind": self.kind, "parent_code": self.parent_code,
            "weight": weight_text(self.weight), "ordinal": self.ordinal,
            "clause_ref": self.clause_ref,
            "results_periods": list(self.results_periods),
            "evidence": [e.as_dict() for e in self.evidence],
            "rubric": None if self.rubric is None else self.rubric.as_dict(),
            **{k: v for k, v in added.items() if v is not None},
        }  # fmt: skip


@dataclass(frozen=True)
class Draft:
    """محتوى نسخة: الاسم والمسطرة العامة والعقد."""

    name_ar: str
    nodes: tuple[Node, ...] = ()
    name_en: str | None = None
    rubric: Rubric | None = None
    lines: Mapping[str, int] = field(default_factory=dict, compare=False)
    """رمز العقدة ← سطرها في الملف، لرسائل الفحص."""

    def content(self, framework_type: str) -> dict[str, Any]:
        return {"framework_type": framework_type, "name_ar": self.name_ar,
                "name_en": self.name_en,
                "rubric": None if self.rubric is None else self.rubric.as_dict(),
                "nodes": [n.content() for n in ordered(self.nodes)]}  # fmt: skip

    def digest(self, framework_type: str) -> str:
        """SHA-256 للمحتوى بصيغة JSON قانونية (مفاتيح مرتبة، UTF-8): ختم النسخة المنشورة."""
        text = json.dumps(self.content(framework_type), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))  # fmt: skip
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dec(value: Decimal) -> str:
    """عشري بلا أصفار زائدة ولا أس: 20.0000 ← 20، و 16.5000 ← 16.5."""
    return format(value.normalize(), "f")


def weight_text(value: Decimal | None) -> str | None:
    """الوزن نصاً، أو ``None`` حين لا وزن منشوراً."""
    return None if value is None else dec(value)


def leaf_weights(nodes: Sequence[Node]) -> dict[str, Decimal | None]:
    """الوزن الفعلي لكل عقدة بلا أبناء (% من الإطار): جداء أوزان مسارها، مثل 30% × 35% = 10.5.
    ``None`` حين لا وزن منشوراً لعقدة في المسار."""
    by_code = {n.code: n for n in nodes}
    parents = {n.parent_code for n in nodes}
    result: dict[str, Decimal | None] = {}
    with localcontext(prec=100):  # بلا تقريب: أربع خانات لكل مستوى
        for node in ordered(nodes):
            if node.code in parents:
                continue
            weight, up = node.weight, node.parent_code
            while up is not None:
                above, up = by_code[up].weight, by_code[up].parent_code
                weight = None if weight is None or above is None else weight * above / HUNDRED
            result[node.code] = weight
    return result


def ordered(nodes: Iterable[Node]) -> list[Node]:
    """ترتيب ثابت: الترتيب المعلن ثم الرمز."""
    return sorted(nodes, key=lambda n: (n.ordinal, n.code))


# --- الفحص ---

SHEET_NODES = "البنود"
SHEET_EVIDENCE = "متطلبات الأدلة"
KIND_AR = {"dimension": "محور", "criterion": "معيار", "subcriterion": "معيار فرعي",
           "requirement": "متطلب", "accelerator": "مسرّع", "outcome": "نتيجة"}  # fmt: skip


def check(
    framework_type: str, draft: Draft, max_depth: int, *, weights: bool = True,
    publishing: bool = False,
    rubric_at: Callable[[str | None, str, int], tuple[str, int]] | None = None,
) -> list[Issue]:  # fmt: skip
    """فحص النسخة كاملة: البنية ثم الأوزان (إن طُلبت) ثم المسطرة. القائمة الفارغة = صالحة.

    ``publishing``: ما يلزم للنشر فوق صحة المسودة (أوزان الجائزة الداخلية).
    ``rubric_at(node_code, part, index)`` يعيد (الورقة، السطر) لعنصر مسطرة، من الملف؛ وبلا ملف
    يُذكر الجزء وحده."""
    lines = draft.lines
    issues = check_structure(draft.nodes, max_depth, lines)
    if weights and not issues:
        issues += check_weights(draft.nodes, lines, framework_type, publishing)
    at = rubric_at or _no_line
    if draft.rubric is not None:
        issues += check_rubric(draft.rubric, framework_type, lambda p, i: at(None, p, i))
    elif framework_type == "star_rating":
        issues.append(
            Issue(
                "المسطرة",
                0,
                "star_scale_required",
                "إطار تصنيف النجوم يتطلب مسطرة نجوم (النجوم وأدنى درجة لكل مستوى)",
            )
        )
    for node in ordered(draft.nodes):
        if node.rubric is not None:
            issues += check_rubric(node.rubric, None, _bind(at, node.code))
    return issues


def _bind(
    at: Callable[[str | None, str, int], tuple[str, int]], code: str
) -> Callable[[str, int], tuple[str, int]]:
    return lambda part, index: at(code, part, index)


def _no_line(node_code: str | None, part: str, index: int) -> tuple[str, int]:
    where = PART_AR[part] if node_code is None else f"{PART_AR[part]} للبند {node_code}"
    return where, 0


def check_structure(
    nodes: Sequence[Node], max_depth: int, lines: Mapping[str, int] | None = None
) -> list[Issue]:
    """رموز فريدة، وأصل موجود، والمعيار الفرعي بأصل، ولا دورة، والعمق ضمن السقف."""
    lines = lines or {}
    issues: list[Issue] = []
    by_code: dict[str, Node] = {}
    for node in nodes:
        if node.code in by_code:
            issues.append(_issue(lines, node, "duplicate_code", f"الرمز {node.code} مكرر"))
        by_code[node.code] = node
    for node in ordered(nodes):
        parent = node.parent_code
        if parent is not None and parent not in by_code:
            issues.append(_issue(lines, node, "unknown_parent", f"رمز الأصل {parent} غير موجود"))
        elif parent is None and node.kind == "subcriterion":
            issues.append(_issue(lines, node, "parent_required", "المعيار الفرعي يتطلب رمز أصل"))
        elif parent == node.code:
            issues.append(_issue(lines, node, "cycle", "البند لا يكون أصلاً لنفسه"))
    if issues:
        return issues
    for node in ordered(nodes):
        depth, seen, current = 1, {node.code}, node.parent_code
        while current is not None:
            if current in seen:
                issues.append(_issue(lines, node, "cycle", "تسلسل الأصول يعود إلى البند نفسه"))
                break
            seen.add(current)
            depth += 1
            current = by_code[current].parent_code
        else:
            if depth > max_depth:
                issues.append(_issue(lines, node, "too_deep",
                                     f"عمق البند {depth} أكبر من السقف {max_depth}"))  # fmt: skip
    return issues


def check_weights(
    nodes: Sequence[Node], lines: Mapping[str, int] | None = None, framework_type: str = "award",
    publishing: bool = False,
) -> list[Issue]:  # fmt: skip
    """الإخوة كلهم بأوزان مجموعها 100 أو كلهم بلا أوزان، وكذلك متطلبات أدلة البند. لا وزن في معيار
    أيزو، ولا تُنشر جائزة داخلية ببند بلا وزن."""
    lines = lines or {}
    if framework_type == UNWEIGHTED_TYPE:
        return [_issue(lines, n, "iso_weight",
                       f"البند {n.code} في معيار أيزو: البنود تُطبَّق ولا تُوزن؛ احذف الوزن")
                for n in ordered(nodes)
                if n.weight is not None or any(e.weight is not None
                                               for e in n.evidence)]  # fmt: skip
    groups: dict[str | None, list[Node]] = {}
    for node in nodes:
        groups.setdefault(node.parent_code, []).append(node)
    issues: list[Issue] = []
    for parent, members in sorted(groups.items(), key=lambda kv: kv[0] or ""):
        first = ordered(members)[0]
        level = "المستوى الأعلى" if parent is None else f"أبناء البند {parent}"
        missing = [n.code for n in ordered(members) if n.weight is None]
        if len(missing) == len(members):
            if publishing and framework_type == TENANT_WEIGHTED_TYPE:
                issues.append(_issue(lines, first, "weights_required",
                                     f"{level} بلا أوزان؛ تُدخل الجهة أوزان جائزتها الداخلية "
                                     "ومجموعها 100 لكل مستوى قبل النشر"))  # fmt: skip
            continue
        if missing:
            issues.append(_issue(lines, first, "weights_mixed",
                                 f"{level}: بعض البنود بوزن وبعضها بلا وزن "
                                 f"({'، '.join(missing[:10])})؛ إما أوزان لها كلها "
                                 "من مصدرها أو بلا أوزان"))  # fmt: skip
            continue
        total = sum((n.weight for n in members if n.weight is not None), Decimal(0))
        if total != HUNDRED:
            issues.append(_issue(lines, first, "weights_sum",
                                 f"مجموع أوزان {level} {dec(total)} لا 100"))  # fmt: skip
    for node in ordered(nodes):
        given = [e.weight for e in node.evidence if e.weight is not None]
        if given and len(given) < len(node.evidence):
            issues.append(Issue(SHEET_EVIDENCE, 0, "evidence_weights_mixed",
                                f"بعض متطلبات أدلة البند {node.code} بوزن وبعضها بلا وزن؛ إما "
                                "أوزان لها كلها أو بلا أوزان"))  # fmt: skip
        elif given and sum(given, Decimal(0)) != HUNDRED:
            issues.append(Issue(SHEET_EVIDENCE, 0, "evidence_weights_sum",
                                f"مجموع أوزان متطلبات أدلة البند {node.code} "
                                f"{dec(sum(given, Decimal(0)))} لا 100"))  # fmt: skip
    return issues


def without_weights(nodes: Iterable[Node]) -> tuple[Node, ...]:
    """البنود بلا أي وزن: مسودة نسخة جديدة لمعيار أيزو نُشر سابقاً بأوزان."""
    return tuple(replace(n, weight=None, weight_source=None,
                         evidence=tuple(replace(e, weight=None) for e in n.evidence))
                 for n in nodes)  # fmt: skip


def review_pending(nodes: Iterable[Node]) -> list[Issue]:
    """عقد اقترحها نموذج ولم يقبلها إنسان بعد (CLAUDE.md §3.2)."""
    return [Issue(SHEET_NODES, 0, "review_pending",
                  f"البند {n.code} مقترح بمساعدة نموذج (llm_assisted) ولم يُراجَع بعد")
            for n in ordered(nodes) if n.review_status == "pending"]  # fmt: skip


def _issue(lines: Mapping[str, int], node: Node, code: str, message: str) -> Issue:
    return Issue(SHEET_NODES, lines.get(node.code, 0), code, message)


# --- الفروق (02 C3: ``GET /frameworks/{id}/diff``، تغذي C24) ---


def diff(old: Draft, new: Draft) -> dict[str, Any]:
    """فرق حتمي بين نسختين بالرمز: المضاف والمحذوف والمتغير (بحقوله)، وتغيرات الأوزان، والمسطرة."""
    before = {n.code: n.content() for n in old.nodes}
    after = {n.code: n.content() for n in new.nodes}
    changed, weights = [], []
    for code in sorted(before.keys() & after.keys()):
        a, b = before[code], after[code]  # حقل اختياري يغيب من المحتوى حين لا يُحدَّد
        fields = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        if fields:
            changed.append({"code": code, "fields": fields,
                            "from": {k: a.get(k) for k in fields},
                            "to": {k: b.get(k) for k in fields}})  # fmt: skip
        if "weight" in fields:
            weights.append({"code": code, "from": before[code]["weight"],
                            "to": after[code]["weight"]})  # fmt: skip
    old_rubric = None if old.rubric is None else old.rubric.as_dict()
    new_rubric = None if new.rubric is None else new.rubric.as_dict()
    names = {"name_ar": (old.name_ar, new.name_ar), "name_en": (old.name_en, new.name_en)}
    return {
        "added": [after[c] for c in sorted(after.keys() - before.keys())],
        "removed": [before[c] for c in sorted(before.keys() - after.keys())],
        "changed": changed,
        "weight_changes": weights,
        "rubric_changed": old_rubric != new_rubric,
        "renamed": {k: {"from": a, "to": b} for k, (a, b) in names.items() if a != b},
    }


def with_review(nodes: Iterable[Node], status: str) -> tuple[Node, ...]:
    return tuple(replace(n, review_status=status) for n in nodes)

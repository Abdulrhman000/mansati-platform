"""الاختصاصات و SOP و RACI على الرسم المدمج (C2، T-102b؛ DS-02.R001، DS-02.R002): صافٍ بلا قاعدة.

**المرحلة الثانية للأوراق الأربع** بعد ``graph.merge`` (الهيكل سليم أولاً، فلا أخطاء مرجعية زائفة):
- الاختصاص لوحدة موجودة، والإجراء لوحدة موجودة وبوظيفة مالكة موجودة إن ذُكرت.
- "لا خطوة دون رقم إجراء SOP واختصاص تنظيمي سارٍ" (DS-02.R001 البند 4): الإجراء والاختصاص موجودان،
  والاختصاص لوحدة الإجراء أو لإحدى الوحدات فوقها [افتراض: القسم يعمل باختصاصات إدارته].
- صف RACI لخطوة موجودة ووظيفة موجودة.
- **رفض RACI الناقص (02 C2 §القواعد والقبول):** لكل خطوة في الملف أو أُعيدت مصفوفتها: R واحد بالضبط،
  و A واحد على الأقل، ولا وظيفة هي R و A معاً (A يعتمد ما ينفذه R قبل النفاذ، DS-02.R001 البند 2).

**الاستبدال:** صفوف RACI لخطوة في الملف تحل محل مصفوفتها المحفوظة كاملة؛ وغيرها يبقى.

**المراجعة (DS-02.R001 البند 4، Q-240، Q-249):** ``review_marks`` يعيد صفوف RACI الباقية التي تغيّر
تحتها البناء وحده (الأصل والمستوى والتعطيل، ووحدة الوظيفة وخط رفعها، والاختصاص المرتبط وفئة المهمة
``task_class``، وحذف خطوة)؛ إعادة التسمية لا توسم (Q-255: فئة المهمة بنيوية، T-101-cont2). الصف
المعاد استيراده مراجَع بذاته فلا يُعلَّم. لا حذف لوحدة: المنحلة ``inactive`` (Q-237، T-101-cont).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

from app.organization.graph import (
    ENTITIES,
    ENTITY_AR,
    Assignment,
    Entity,
    Graph,
    Issue,
    Parsed,
    Step,
    entity_of,
)


def _ancestors(graph: Graph, unit: str) -> list[str]:
    chain: list[str] = []
    node: str | None = unit
    while node is not None and node in graph.units and node not in chain:
        chain.append(node)
        node = graph.units[node].parent_code
    return chain


def merge_duties(existing: Graph, structure: Graph, parsed: Parsed) -> tuple[Graph, list[Issue]]:
    """الرسم بعد تطبيق أوراق الاختصاصات والإجراءات والخطوات و RACI، وأخطاؤها بأسطر الملف."""
    issues: list[Issue] = []

    def add(entity: Entity, line: int, code: str, message: str) -> None:
        issues.append(Issue(ENTITY_AR[entity], line, code, message))

    mandates = {**existing.mandates, **{m.code: m for _, m in parsed.mandates}}
    sops = {**existing.sops, **{s.code: s for _, s in parsed.sops}}
    steps = {**existing.steps, **{s.key: s for _, s in parsed.steps}}
    resupplied = {a.step for _, a in parsed.raci}
    raci = {a for a in existing.raci if a.step not in resupplied} | {a for _, a in parsed.raci}
    units, positions = structure.units, structure.positions
    homes: list[tuple[Entity, int, str]] = [
        ("mandates", line, m.unit_code) for line, m in parsed.mandates
    ]
    homes += [("sops", line, s.unit_code) for line, s in parsed.sops]
    for sheet, line, unit in homes:
        if unit not in units:
            add(sheet, line, "unknown_unit", f"الوحدة «{unit}» غير موجودة")
        elif units[unit].status == "inactive":
            add(sheet, line, "inactive_unit", f"الوحدة «{unit}» غير نشطة")
    for line, s in parsed.sops:
        if s.owner_position_code is not None and s.owner_position_code not in positions:
            add("sops", line, "unknown_position",
                f"الوظيفة «{s.owner_position_code}» غير موجودة")  # fmt: skip
    for line, st in parsed.steps:
        sop, mandate = sops.get(st.sop_code), mandates.get(st.mandate_code)
        if sop is None:
            add("steps", line, "unknown_sop", f"الإجراء «{st.sop_code}» غير موجود")
        if mandate is None:
            add("steps", line, "unknown_mandate", f"الاختصاص «{st.mandate_code}» غير موجود")
        elif sop is not None and sop.unit_code in units \
                and mandate.unit_code not in _ancestors(structure, sop.unit_code):  # fmt: skip
            add("steps", line, "mandate_outside_unit", f"الاختصاص «{mandate.code}» ليس لوحدة "
                f"الإجراء «{sop.code}» ولا لوحدة فوقها")  # fmt: skip
    first: dict[tuple[str, int], int] = {}
    for line, a in parsed.raci:
        first.setdefault(a.step, line)
        if a.step not in steps:
            add("raci", line, "unknown_step", f"الخطوة {a.step_no} من الإجراء «{a.sop_code}» "
                "غير موجودة")  # fmt: skip
        if a.position_code not in positions:
            add("raci", line, "unknown_position", f"الوظيفة «{a.position_code}» غير موجودة")
    step_line = {s.key: line for line, s in parsed.steps}
    linked = {k for k, st in steps.items() if st.sop_code in sops and st.mandate_code in mandates}
    for key in sorted((resupplied | set(step_line)) & linked):
        entity: Entity = "raci" if key in first else "steps"
        line = first.get(key) or step_line[key]
        for code, message in incomplete(steps[key], [a for a in raci if a.step == key]):
            add(entity, line, code, message)
    issues.sort(key=lambda i: (ENTITIES.index(entity_of(i.sheet)), i.line, i.code))
    graph = replace(structure, mandates=mandates, sops=sops, steps=steps, raci=frozenset(raci))
    return graph, issues


def incomplete(step: Step, rows: list[Assignment]) -> list[tuple[str, str]]:
    """أسباب نقص مصفوفة الخطوة (رمز، رسالة)، فارغة إن اكتملت."""
    name = f"الخطوة {step.step_no} من الإجراء «{step.sop_code}»"
    holders: dict[str, set[str]] = {r: set() for r in "RACI"}
    for a in rows:
        holders[a.role].add(a.position_code)
    found: list[tuple[str, str]] = []
    if not holders["R"]:
        found.append(("raci_no_r", f"{name} بلا منفذ (R)؛ المطلوب منفذ واحد بالضبط"))
    elif len(holders["R"]) > 1:
        found.append(("raci_many_r", f"{name} بأكثر من منفذ (R)؛ المطلوب منفذ واحد بالضبط"))
    if not holders["A"]:
        found.append(("raci_no_a", f"{name} بلا مساءل معتمد (A)"))
    both = sorted(holders["R"] & holders["A"])
    if both:
        found.append(("raci_r_is_a", f"{name}: الوظيفة «{both[0]}» منفذ (R) ومعتمد (A) معاً"))
    return found


_DISSOLVED = ("active", "inactive")


def review_marks(
    old: Graph, new: Graph, resupplied: set[tuple[str, int]],
    removed: frozenset[tuple[str, int]] = frozenset(),
) -> dict[Assignment, str]:  # fmt: skip
    """صفوف RACI الباقية التي تغيّر تحتها **البناء** ← رمز السبب (أول سبب بترتيب ثابت؛ Q-249).

    البنيوي وحده يوسم: أصل الوحدة أو مستواها، أو تعطيلها (``unit_inactive``)؛ ووحدة الوظيفة أو خط
    رفعها؛ والاختصاص المرتبط بالخطوة أو فئة مهمتها (``task_class``، Q-255)، أو وحدة الاختصاص أو
    الإجراء؛ وحذف خطوة من الإجراء
    (``removed``: تُوسم بقية خطواته). إعادة التسمية وتعديل النص لا توسم."""
    units = _moved(old.units, new.units, lambda u: (u.parent_code, u.level))
    both = set(old.units) & set(new.units)
    inactive = {c for c in both if (old.units[c].status, new.units[c].status) == _DISSOLVED}
    positions = _moved(old.positions, new.positions, lambda p: (p.unit_code, p.reports_to_code))
    steps = _moved(old.steps, new.steps, lambda s: (s.mandate_code, s.task_class))
    sops = _moved(old.sops, new.sops, lambda s: s.unit_code)
    mandates = _moved(old.mandates, new.mandates, lambda m: m.unit_code)
    shrunk = {sop for sop, _ in removed}
    marks: dict[Assignment, str] = {}
    for a in sorted(new.raci & old.raci, key=_order):
        if a.step in resupplied:
            continue
        step = new.steps[a.step]
        sop, mandate = new.sops[step.sop_code], new.mandates[step.mandate_code]
        homes = {new.positions[a.position_code].unit_code, sop.unit_code, mandate.unit_code}
        reasons: Mapping[str, bool] = {
            "unit_inactive": bool(homes & inactive),
            "position_changed": a.position_code in positions,
            "unit_changed": bool(homes & units),
            "step_changed": a.step in steps,
            "sop_changed": sop.code in sops,
            "mandate_changed": mandate.code in mandates,
            "step_removed": a.sop_code in shrunk,
        }
        reason = next((r for r, hit in reasons.items() if hit), None)
        if reason is not None:
            marks[a] = reason
    return marks


def _moved[K, T](
    before: Mapping[K, T], after: Mapping[K, T], shape: Callable[[T], object]
) -> set[K]:
    """المفاتيح الباقية التي تغيّر شكلها البنيوي (``shape``)."""
    return {k for k in set(before) & set(after) if shape(before[k]) != shape(after[k])}


def _order(a: Assignment) -> tuple[str, int, str, str]:
    return (a.sop_code, a.step_no, a.role, a.position_code)


def drop_steps(graph: Graph, removed: frozenset[tuple[str, int]]) -> Graph:
    """الرسم بلا خطوات ``removed`` ولا صفوف RACI الخاصة بها (استبدال خطوات الإجراء، Q-248)."""
    if not removed:
        return graph
    steps = {k: s for k, s in graph.steps.items() if k not in removed}
    raci = frozenset(a for a in graph.raci if a.step not in removed)
    return replace(graph, steps=steps, raci=raci)

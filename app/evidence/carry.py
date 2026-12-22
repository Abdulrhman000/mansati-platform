"""بقاء الأدلة مع نسخة الإطار التالية (C4 ← C3 عبر C18؛ DS-06.R007؛ Q-275؛ T-106-cont).

مشترك ``evidence.framework_carry`` في حدث ``framework.published`` ينقل كل دليل حي (لا مرفوض ولا
مُحَل) من بنده إلى بند الرمز نفسه في آخر نسخة منشورة، ويكتب له صفاً في ``evidence.carries``:

- ``carried``: البند كما هو. ``changed``: تغيّر حقل من محتواه (أسماء الحقول في الصف) فيُنقل الدليل
  بحالته ويوسم للمراجعة. وتغيّر غير الوزن يوقف احتسابه حتى يؤكده إنسان (Q-298،
  ``record.counted_sql``)، ويذكر حدث النقل عدد الموقوف بمعياره. ترتيب العرض (``ordinal``) ليس محتوى:
  يتغير لكل ما بعد سطر حُذف. المقارنة بين نسخة الدليل نفسه والنسخة الجديدة، لا بين آخر نسختين.
- ``removed``: لا بند بهذا الرمز. ``moved``: البند صار تحت معيار آخر، ونقله يغير من يراه ومن يبت
  فيه، فلا يجري آلياً. في الحالتين يبقى الدليل على بنده القديم موسوماً، فلا يدخل تغطية النسخة
  الجديدة.

**المتطلب** ينتقل إلى نظيره بالوصف والنوع. وما أُعيدت صياغته ينتقل إلى المتطلب الجديد إن بقي واحد من
نوعه بلا نظير في كل من النسختين: البند متغير فالدليل موقوف، ولا يُحتسب للصياغة الجديدة قبل أن يؤكده
إنسان (Q-298). وما حُذف أو التبس نظيره فالدليل بلا متطلب، ويُعاد ربطه بـ ``evidence.link``.

لا قرار اعتماد هنا: الحالة وقرار صاحبها لا يتغيران. النقل لا يغير محتوى الدليل ولا فترته، فالقفل لا
يمنعه. الأثر idempotent: الحدث القديم بعد نشر أحدث لا ينقل شيئاً، وما نُقل صار على آخر نسخة.

**الحفظ المتزامن مع النشر (Q-289 البند 10):** الرفع والربط وإنشاء السلسلة يفحصون البند تحت قفل
الإطار المشترك حتى نهاية معاملتهم، والمشترك يأخذه حصرياً قبل أن يقرأ؛ فالدليل الذي فُحص بنده قبل
النشر يُنقل مع غيره ولا يبقى على النسخة السابقة حتى النشر التالي.
"""

from __future__ import annotations

from collections import Counter
from typing import Any
from uuid import UUID

from app.audit.api import Actor, append, subscribe_event
from app.evidence import record
from app.evidence.base import CARRIED, RESOURCE, audit_wired
from app.evidence.record import Carry, Item
from app.framework.api import PUBLISHED_EVENT, NodeRef, Requirement, locate, published

SUBSCRIBER = "evidence.framework_carry"
OUTCOMES = ("carried", "changed", "removed", "moved")


def install_carry() -> bool:
    """يسجل المشترك في العامل. لا اشتراك ما لم يضم العقد ``evidence.carried``: لا نقل بلا تدقيق،
    ومؤشر المشترك يبدأ من أول التيار فلا يفوته ما نُشر قبل ضمه."""
    if not audit_wired(CARRIED):
        return False
    subscribe_event(SUBSCRIBER, [PUBLISHED_EVENT], on_published)
    return True


def on_published(ctx: Any, event: Any) -> None:
    """معالج الحدث: في معاملة التوصيل، فالنقل والتدقيق وتقدم المؤشر يثبتون معاً أو لا شيء."""
    conn, tenant = ctx.conn, ctx.tenant_id
    framework_id = UUID(event.payload.framework_id)
    # ينتظر كل حفظ فحص بنده قبل النشر ولم يُثبَّت بعد، فيراه وينقله (Q-289 البند 10)
    record.hold_framework(conn, framework_id, exclusive=True)
    nodes = published(conn, framework_id)
    version_no = nodes[0].version_no
    if version_no != event.payload.version_no:
        return  # نُشرت بعدها نسخة أحدث؛ حدثها ينقل إليها مباشرة
    by_code = {n.code: n for n in nodes}
    detached = record.detached(conn)
    sources: dict[UUID, NodeRef] = {}
    changes: dict[UUID, tuple[str, ...]] = {}
    rows: list[Carry] = []
    live = "framework_id = %s AND status <> 'rejected' AND superseded_by IS NULL"
    for it in record.items(conn, live, (framework_id,), lock=True):
        node_id = it.subcriterion_id
        if node_id not in sources:
            sources[node_id] = locate(conn, node_id)
            target = by_code.get(sources[node_id].code)
            changes[node_id] = (
                () if target is None else record.node_changes(conn, tenant, node_id, target.id)
            )
        source = sources[node_id]
        if source.version_no >= version_no:
            continue
        row = _plan(it, source, by_code.get(source.code), changes[node_id], version_no)
        # ما سُجل حذف بنده لا يُسجل ثانية مع كل نسخة، ويُنقل إن عاد بنده
        if row.to_node_id is not None or (it.id, node_id) not in detached:
            rows.append(row)
    record.carry(conn, tenant, rows, event.id, ctx.now)
    counts = Counter(r.outcome for r in rows)
    suspended = record.suspended_by(conn, event.id)
    append(
        conn,
        tenant_id=tenant,
        actor=Actor(type="system", id=SUBSCRIBER),
        action=CARRIED,
        resource_type=RESOURCE,
        resource_id=None,
        details={
            "framework_id": str(framework_id),
            "version_no": version_no,
            "event_id": str(event.id),
            **{o: counts[o] for o in OUTCOMES},
            "suspended": sum(suspended.values()),
            "suspended_by_criterion": suspended,
        },
        now=ctx.now,
    )


def _plan(
    it: Item, source: NodeRef, target: NodeRef | None, changes: tuple[str, ...], version_no: int
) -> Carry:
    node: UUID | None = None
    requirement: UUID | None = None
    fields: tuple[str, ...] = ()
    if target is None:
        outcome = "removed"
    elif target.criterion_key != it.criterion_key:
        outcome = "moved"
    else:
        outcome, fields = ("changed" if changes else "carried"), changes
        node, requirement = target.id, match_requirement(source, target, it.requirement_id)
    return Carry(
        it.id,
        source.version_no,
        version_no,
        outcome,
        fields,
        source.id,
        node,
        it.requirement_id,
        requirement,
    )


def match_requirement(source: NodeRef, target: NodeRef, current: UUID | None) -> UUID | None:
    """نظير المتطلب في البند الجديد: الوصف والنوع نفسهما، والمكرر بترتيبه بين أمثاله؛ وإلا الوحيد
    من نوعه الذي بقي بلا نظير، إن كان هو أيضاً وحيداً في نسخته."""
    mine = next((r for r in source.requirements if r.id == current), None)
    if mine is None:
        return None
    same = [r.id for r in source.requirements if _same(r, mine)]
    found = [r.id for r in target.requirements if _same(r, mine)]
    rank = same.index(mine.id)
    if rank < len(found):
        return found[rank]
    old, new = _unmatched(source, target, mine.type), _unmatched(target, source, mine.type)
    return new[0] if len(old) == len(new) == 1 else None


def _unmatched(node: NodeRef, other: NodeRef, kind: str) -> list[UUID]:
    """متطلبات ``node`` من النوع ``kind`` التي لا نظير لها بالوصف في ``other``."""
    left = Counter(r.description_ar for r in other.requirements if r.type == kind)
    out = []
    for r in node.requirements:
        if r.type != kind:
            continue
        if left[r.description_ar]:
            left[r.description_ar] -= 1
        else:
            out.append(r.id)
    return out


def _same(a: Requirement, b: Requirement) -> bool:
    return (a.description_ar, a.type) == (b.description_ar, b.type)

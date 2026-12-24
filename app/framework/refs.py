"""مراجع بنود الأطر لسجل الأدلة (C3 ← C4، T-106؛ DS-06.R007).

يقرأ سجل الأدلة بنود النسخ **المنشورة** وحدها بهذه الدوال، على اتصال المستدعي داخل ``tenant_scope``:
- ``locate``: البند الذي يُربط به دليل، ومفتاح نطاق معياره، ومعرّفات متطلبات أدلته.
- ``published``: بنود آخر نسخة منشورة لإطار، لقائمة جاهزية اليوم الأول (X-11).

**مفتاح نطاق المعيار** ``<رمز الإطار>:<رمز المعيار>`` (Q-262): المعيار أقرب أصل من نوع ``criterion``
للبند أو البند نفسه، وإن لم يكن له أصل كذلك فرمز البند نفسه. فمنحة ``ADAEP:1.2`` لا تقرأ ``1.2`` في
إطار آخر.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.framework import record
from app.framework.model import TENANT_WEIGHTED_TYPE, Draft, WeightSource, diff
from app.framework.record import FrameworkNotFound, Stored
from app.framework.registry import default_registry
from app.shared.tenancy import Connection


@dataclass(frozen=True)
class Requirement:
    id: UUID
    description_ar: str
    weight: Decimal | None
    type: str
    requires_baseline: bool


@dataclass(frozen=True)
class NodeRef:
    id: UUID
    framework_id: UUID
    framework_code: str
    version_id: UUID
    version_no: int
    code: str
    kind: str
    title_ar: str
    criterion_key: str
    results_periods: tuple[str, ...]
    requirements: tuple[Requirement, ...]
    parent_code: str | None = None
    weight: Decimal | None = None
    """وزن البند بين إخوته: لمحرك التغطية (T-107). ``None``: لا وزن منشوراً."""
    intent_ar: str | None = None
    obligation: str | None = None
    """نية المعيار وإلزامه لمحرك الفجوات (T-108، CR-004 البند 2)؛ ``None`` غير محدد."""
    weight_source: WeightSource | None = None
    framework_type: str = ""
    title_en: str | None = None

    @property
    def published_weight(self) -> Decimal | None:
        """الوزن الذي يصلح للترتيب: منشور بمصدره وصفحته، أو أوزان المستأجر لجائزته الداخلية
        (Q-301، Q-306). وزن بلا مصدر في إطار آخر ليس منشوراً."""
        own = self.framework_type == TENANT_WEIGHTED_TYPE
        return self.weight if own or self.weight_source is not None else None


def criterion_key(framework_code: str, criterion_code: str) -> str:
    return f"{framework_code}:{criterion_code}"


def criterion_code(by_code: Mapping[str, Stored], code: str) -> str:
    """رمز معيار البند: أقرب أصل من نوع ``criterion`` أو البند نفسه، وإلا رمز البند. يستعمله سجل
    الأدلة وقراءة البند في المحرك معاً، فالمنحة نفسها تقرأ وتُسلِّم للبند نفسه."""
    current: str | None = code
    for _ in range(len(by_code)):
        if current is None or current not in by_code:
            break
        if by_code[current].node.kind == "criterion":
            return current
        current = by_code[current].node.parent_code
    return code


def _ref(fw: record.Framework, ver: record.Version, by_code: Mapping[str, Stored],
         stored: Stored) -> NodeRef:  # fmt: skip
    n = stored.node
    requirements = tuple(
        Requirement(i, e.description_ar, e.weight, e.type, e.requires_baseline)
        for i, e in zip(stored.evidence_ids, n.evidence, strict=True)
    )
    key = criterion_key(fw.code, criterion_code(by_code, n.code))
    return NodeRef(stored.id, fw.id, fw.code, ver.id, ver.version_no, n.code, n.kind, n.title_ar,
                   key, n.results_periods, requirements, n.parent_code, n.weight, n.intent_ar,
                   n.obligation, n.weight_source, fw.framework_type,
                   n.title_en)  # fmt: skip


def locate(conn: Connection, node_id: UUID) -> NodeRef:
    """بند في نسخة منشورة. بند مسودة أو غير موجود (أو لمستأجر آخر) ← ``FrameworkNotFound``."""
    stored = record.node(conn, node_id)
    ver = record.version_by_id(conn, stored.version_id)
    if ver.status != "published":
        raise FrameworkNotFound("البند ليس في نسخة منشورة من الإطار")
    fw = record.framework(conn, ver.framework_id)
    by_code = {s.node.code: s for s in record.nodes(conn, ver.id)}
    return _ref(fw, ver, by_code, stored)


def governing(conn: Connection, framework_id: UUID) -> frozenset[str]:
    """معرّفات المراجع التي تحكم هذا الإطار: دليله، لا دليل إطار آخر (T-119)."""
    fw = record.framework(conn, framework_id)
    return frozenset(i for i, r in default_registry().rows.items()
                     if r.governs(fw.code, fw.framework_type))  # fmt: skip


def framework_code(conn: Connection, framework_id: UUID) -> str:
    return record.framework(conn, framework_id).code


def version_name(conn: Connection, version_id: UUID) -> str:
    """اسم الإطار كما في نسخته، لعنوان ملف التصدير (T-113)."""
    return record.version_by_id(conn, version_id).name_ar


@dataclass(frozen=True)
class Place:
    """مكان بند للعرض: إطاره باسمه في نسخة البند، وعنوانه."""

    framework_code: str
    framework_name_ar: str
    title_ar: str


def places(conn: Connection, node_ids: Collection[UUID]) -> dict[UUID, Place]:
    """أماكن بنود دفعة واحدة، لقائمة المسودات (T-117). بند غير موجود لا يرد."""
    return {i: Place(*rest) for i, *rest in record.places(conn, node_ids)}


@dataclass(frozen=True)
class PublishedFramework:
    id: UUID
    code: str
    framework_type: str
    name_ar: str
    version_no: int


def published_frameworks(conn: Connection) -> list[PublishedFramework]:
    """الأطر التي لها نسخة منشورة، بآخرها، للتقارير (T-207). الصلاحية على المستدعي."""
    out = []
    for fw in record.frameworks(conn):
        done = [v for v in record.versions(conn, fw.id) if v.status == "published"]
        if done:
            last = max(done, key=lambda v: v.version_no)
            out.append(PublishedFramework(fw.id, fw.code, fw.framework_type, last.name_ar,
                                          last.version_no))  # fmt: skip
    return out


@dataclass(frozen=True)
class VersionChange:
    """فرق نسخة منشورة عن المنشورة قبلها، بمعيار كل بند متغير. بلا نصوص."""

    framework_id: UUID
    framework_code: str
    from_version: int
    to_version: int
    to_version_id: UUID
    version_ids: frozenset[UUID]
    """نسخ الإطار المنشورة كلها."""
    by_criterion: Mapping[str, tuple[str, ...]]


def version_change(
    conn: Connection, framework_id: UUID, version_no: int | None = None
) -> VersionChange | None:
    """فرق ``version_no`` (أو آخر نسخة منشورة) عما قبلها، للبحث والتطوير (T-209). ``None``: لا نسخة
    قبلها. البند المنقول من معيار إلى آخر يُحسب في المعيارين. الصلاحية على المستدعي."""
    fw = record.framework(conn, framework_id)
    done = [v for v in record.versions(conn, framework_id) if v.status == "published"
            and (version_no is None or v.version_no <= version_no)]  # fmt: skip
    if len(done) < 2 or version_no not in (None, done[-1].version_no):
        return None
    trees = [{s.node.code: s for s in record.nodes(conn, v.id)} for v in done[-2:]]
    old, new = (Draft(v.name_ar, tuple(s.node for s in tree.values()), v.name_en, v.rubric)
                for v, tree in zip(done[-2:], trees, strict=True))  # fmt: skip
    found = diff(old, new)
    codes = {n["code"] for part in ("added", "removed", "changed") for n in found[part]}
    grouped: dict[str, set[str]] = {}
    for code in codes:
        for tree in trees:
            if code in tree:
                grouped.setdefault(criterion_code(tree, code), set()).add(code)
    return VersionChange(fw.id, fw.code, done[-2].version_no, done[-1].version_no, done[-1].id,
                         frozenset(v.id for v in done),
                         {k: tuple(sorted(v)) for k, v in sorted(grouped.items())})  # fmt: skip


@dataclass(frozen=True)
class VersionStep:
    """بنود نسختين منشورتين بالرمز، وما تغيّر محتواه بينهما."""

    old: Mapping[str, NodeRef]
    new: Mapping[str, NodeRef]
    changed: frozenset[str]
    to_version: int


def version_step(conn: Connection, old_id: UUID, new_id: UUID) -> VersionStep:
    """لتتبع الفجوة عبر النسخ (T-209-cont). الصلاحية على المستدعي."""
    versions = [record.version_by_id(conn, i) for i in (old_id, new_id)]
    trees = [{s.node.code: s for s in record.nodes(conn, i)} for i in (old_id, new_id)]
    fw = record.framework(conn, versions[1].framework_id)
    old, new = (Draft(v.name_ar, tuple(s.node for s in tree.values()), v.name_en, v.rubric)
                for v, tree in zip(versions, trees, strict=True))  # fmt: skip
    refs = [{code: _ref(fw, v, tree, s) for code, s in tree.items()}
            for v, tree in zip(versions, trees, strict=True)]  # fmt: skip
    return VersionStep(refs[0], refs[1], frozenset(n["code"] for n in diff(old, new)["changed"]),
                       versions[1].version_no)  # fmt: skip


def published(conn: Connection, framework_id: UUID) -> list[NodeRef]:
    """بنود آخر نسخة منشورة بترتيب الرمز. لا نسخة منشورة ← ``FrameworkNotFound``."""
    fw = record.framework(conn, framework_id)
    done = [v for v in record.versions(conn, framework_id) if v.status == "published"]
    if not done:
        raise FrameworkNotFound("لا نسخة منشورة من الإطار")
    ver = max(done, key=lambda v: v.version_no)
    stored: Sequence[Stored] = record.nodes(conn, ver.id)
    by_code = {s.node.code: s for s in stored}
    return sorted((_ref(fw, ver, by_code, s) for s in stored), key=lambda r: r.code)

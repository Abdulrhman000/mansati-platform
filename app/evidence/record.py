"""حفظ الأدلة والمؤشرات والأقفال تحت RLS (C4؛ migrations/0034).

كل دالة على اتصال المستدعي داخل ``tenant_scope``، فلا ترى إلا صفوف مستأجره. العنوان والوصف
(``confidential``) مشفران بمفتاح بيانات المستأجر ويُفكان عند الحاجة وحدها (``title``)؛ صفوف الفهرس
(``index_rows``) بيانات وصفية بلا عنوان ولا وصف ولا بايتات. محفزات 0034 ترفض ما يخالف دورة الاعتماد
والقفل (``restrict_violation``) ولو تجاوزه الكود.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from app.evidence.model import EvidenceNotFound
from app.shared.contracts import load_schema
from app.shared.keyring import decrypt_field, encrypt_field
from app.shared.tenancy import Connection

TITLE_COLUMN = "evidence.items.title"
DESCRIPTION_COLUMN = "evidence.items.description"


def _suspending(alias: str) -> str:
    """صفوف النقل المفتوحة التي توقف احتساب الدليل ``alias``: تغيّر نص بنده أو متطلباته
    (``evidence.carry_suspends``، 0044)."""
    return (
        f"FROM evidence.carries c WHERE c.evidence_id = {alias}.id AND c.outcome <> 'carried'"
        " AND c.resolved_at IS NULL AND evidence.carry_suspends(c.tenant_id, c.outcome,"
        " c.changed_fields, c.from_node_id, c.to_node_id)"
    )


def _losing(alias: str) -> str:
    """قرارات دمج اعتمدت سلسلة غير الدليل ``alias`` (``conflict_decisions``، 0047)."""
    return (
        "FROM evidence.conflict_sources cs JOIN evidence.conflict_decisions cd"
        f" ON cd.conflict_id = cs.conflict_id WHERE cs.evidence_id = {alias}.id"
        " AND cd.outcome = 'merge' AND cd.adopted_evidence_id <> cs.evidence_id"
    )


def _disputing(alias: str) -> str:
    """تعارضات مفتوحة بلا قرار بشري رقم الدليل ``alias`` طرف فيها."""
    return (
        f"FROM evidence.conflict_sources cs WHERE cs.evidence_id = {alias}.id AND NOT EXISTS"  # noqa: S608
        " (SELECT 1 FROM evidence.conflict_decisions cd WHERE cd.conflict_id = cs.conflict_id)"
    )


def current_sql(alias: str) -> str:
    """معتمد ولم يحل محله بديل: يُستبدل ويُراجع."""
    return f"({alias}.status = 'approved' AND {alias}.superseded_by IS NULL)"


def suspended_sql(alias: str) -> str:
    """قائم موقوف احتسابه حتى يُراجع (Q-298). ``evidence.items`` باسم ``alias``."""
    return f"({standing_sql(alias)} AND EXISTS (SELECT 1 {_suspending(alias)}))"


def standing_sql(alias: str) -> str:
    """``current`` ولم يعتمد قرار تعارض سلسلة غيره (T-116-cont): يُحتسب أو ينتظر إنساناً."""
    return f"({current_sql(alias)} AND NOT EXISTS (SELECT 1 {_losing(alias)}))"


def not_adopted_sql(alias: str) -> str:
    """``current`` اعتمد قرار تعارض سلسلة غيره: يبقى معتمداً في التاريخ ولا يُحتسب."""
    return f"({current_sql(alias)} AND EXISTS (SELECT 1 {_losing(alias)}))"


def disputed_sql(alias: str) -> str:
    """قائم رقمه محل تعارض لم يحسمه إنسان: مجمّد (T-116-cont)."""
    return f"({standing_sql(alias)} AND EXISTS (SELECT 1 {_disputing(alias)}))"


def counted_sql(alias: str) -> str:
    """التعريف الواحد لما يُحتسب: في التغطية والفجوات والإسناد والصياغة."""
    return (
        f"({standing_sql(alias)} AND NOT EXISTS (SELECT 1 {_suspending(alias)})"
        f" AND NOT EXISTS (SELECT 1 {_disputing(alias)}))"
    )


_SELECT = (  # شرط ثابت بلا قيم من المستخدم
    "SELECT id, kind, framework_id, subcriterion_id, criterion_key, requirement_id, unit_id,"  # noqa: S608
    " file_id, sha256, media_type, size_bytes, parent_evidence_id, kpi_series_id, evidence_date,"
    " status, submitted_by, submitted_at, decided_by, decided_at, rejection_reason_ar, replaces_id,"
    " superseded_by, created_at, title_enc, description_enc, linked_from_id,"
    f" {suspended_sql('items')}, {disputed_sql('items')}, {not_adopted_sql('items')}"
    " FROM evidence.items"
)


@dataclass(frozen=True)
class Item:
    id: UUID
    kind: str
    framework_id: UUID
    subcriterion_id: UUID
    criterion_key: str
    requirement_id: UUID | None
    unit_id: UUID | None
    file_id: UUID | None
    sha256: str | None
    media_type: str | None
    size_bytes: int | None
    parent_evidence_id: UUID | None
    kpi_series_id: UUID | None
    evidence_date: date | None
    status: str
    submitted_by: UUID
    submitted_at: datetime | None
    decided_by: UUID | None
    decided_at: datetime | None
    rejection_reason_ar: str | None
    replaces_id: UUID | None
    superseded_by: UUID | None
    created_at: datetime
    title_enc: bytes
    description_enc: bytes | None
    linked_from_id: UUID | None = None
    suspended: bool = False
    """معتمد حالي تغيّر نص بنده أو متطلباته ولم يراجعه إنسان بعد (Q-298)؛ حالته لا تتغير."""
    disputed: bool = False
    """رقمه محل تعارض مفتوح بين مصدرين معتمدين (T-116-cont)؛ حالته لا تتغير."""
    not_adopted: bool = False
    """حسم إنسان التعارض لسلسلة غيره؛ يبقى في التاريخ ولا يُحتسب."""

    @property
    def current(self) -> bool:
        """معتمد ولم يحل محله بديل: يُستبدل ويُراجع ويُربط."""
        return self.status == "approved" and self.superseded_by is None

    @property
    def counted(self) -> bool:
        """يدخل الحساب والصياغة (كـ ``counted_sql``)."""
        return self.current and not (self.suspended or self.disputed or self.not_adopted)


@dataclass(frozen=True)
class NewItem:
    id: UUID
    kind: str
    framework_id: UUID
    subcriterion_id: UUID
    criterion_key: str
    requirement_id: UUID | None
    unit_id: UUID | None
    title_ar: str
    description_ar: str | None
    evidence_date: date | None
    submitted_by: UUID
    created_at: datetime
    file_id: UUID | None = None
    sha256: str | None = None
    media_type: str | None = None
    size_bytes: int | None = None
    parent_evidence_id: UUID | None = None
    kpi_series_id: UUID | None = None
    replaces_id: UUID | None = None
    linked_from_id: UUID | None = None


def insert_item(conn: Connection, tenant_id: UUID, n: NewItem) -> None:
    title = encrypt_field(conn, tenant_id, TITLE_COLUMN, n.id, n.title_ar)
    description = (
        None
        if n.description_ar is None
        else encrypt_field(conn, tenant_id, DESCRIPTION_COLUMN, n.id, n.description_ar)
    )
    conn.execute(
        "INSERT INTO evidence.items (tenant_id, id, kind, framework_id, subcriterion_id,"
        " criterion_key, requirement_id, unit_id, file_id, sha256, media_type, size_bytes,"
        " parent_evidence_id, kpi_series_id, title_enc, description_enc, evidence_date, status,"
        " submitted_by, replaces_id, linked_from_id, created_at)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'draft', %s,"
        " %s, %s, %s)",
        (
            tenant_id,
            n.id,
            n.kind,
            n.framework_id,
            n.subcriterion_id,
            n.criterion_key,
            n.requirement_id,
            n.unit_id,
            n.file_id,
            n.sha256,
            n.media_type,
            n.size_bytes,
            n.parent_evidence_id,
            n.kpi_series_id,
            title,
            description,
            n.evidence_date,
            n.submitted_by,
            n.replaces_id,
            n.linked_from_id,
            n.created_at,
        ),
    )


def counting(
    conn: Connection, framework_code: str, also: Collection[UUID] = ()
) -> list[tuple[str, str, str | None, str | None]]:
    """(الدليل، مفتاح معياره، وحدته، ``approved`` أو ``suspended``) لكل دليل قائم في معايير الإطار،
    بلا عنوان ولا فك: ما يقارَن به تشغيل سابق. ``also`` أدلة تُذكر ولو لم تعد قائمة، وحالها
    ``None``."""
    rows = conn.execute(
        "SELECT i.id::text, i.criterion_key, i.unit_id::text,"  # noqa: S608 - شرط ثابت
        f" CASE WHEN {counted_sql('i')} THEN 'approved'"
        f" WHEN {standing_sql('i')} THEN 'suspended' END"
        " FROM evidence.items i WHERE starts_with(i.criterion_key, %s)"
        f" AND ({current_sql('i')} OR i.id = ANY(%s))",
        (f"{framework_code}:", list(also)),
    )
    return [(r[0], r[1], r[2], r[3]) for r in rows.fetchall()]


def item(conn: Connection, item_id: UUID, lock: bool = False) -> Item:
    sql = f"{_SELECT} WHERE id = %s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(sql, (item_id,)).fetchone()
    if row is None:
        raise EvidenceNotFound("لا دليل بهذا المعرّف")
    return Item(*row)


def items(
    conn: Connection,
    where: str = "TRUE",
    params: Sequence[Any] = (),
    lock: bool = False,
    newest: bool = False,
) -> list[Item]:
    """``where`` شرط ثابت من هذا السياق بمعاملات، لا نص من المستخدم. ``newest`` للعرض: الأحدث
    أولاً؛ والقفل يبقى بترتيب الإنشاء، فلا يتعاكس قفلان."""
    order = "created_at DESC, id DESC" if newest else "created_at, id"
    sql = f"{_SELECT} WHERE {where} ORDER BY {order}" + (" FOR UPDATE" if lock else "")
    return [Item(*r) for r in conn.execute(sql, tuple(params)).fetchall()]


def title(conn: Connection, tenant_id: UUID, it: Item) -> tuple[str, str | None]:
    """العنوان والوصف بعد الفك؛ وعنوان سلسلة أُعيدت تسميتها بقرار تعارض اسمها الساري."""
    renamed = None if it.kpi_series_id is None else renamed_to(conn, it.kpi_series_id)
    t = renamed or decrypt_field(conn, tenant_id, TITLE_COLUMN, it.id, it.title_enc)
    d = (
        None
        if it.description_enc is None
        else decrypt_field(conn, tenant_id, DESCRIPTION_COLUMN, it.id, it.description_enc)
    )
    return t, d


def set_submitted(conn: Connection, item_id: UUID, now: datetime) -> None:
    conn.execute(
        "UPDATE evidence.items SET status = 'submitted', submitted_at = %s WHERE id = %s",
        (now, item_id),
    )


def set_decided(
    conn: Connection, item_id: UUID, status: str, by: UUID, now: datetime, reason: str | None
) -> None:
    conn.execute(
        "UPDATE evidence.items SET status = %s, decided_by = %s, decided_at = %s,"
        " rejection_reason_ar = %s WHERE id = %s",
        (status, by, now, reason, item_id),
    )


def supersede(conn: Connection, old: Item, new_id: UUID) -> list[UUID]:
    """يحل البديل المعتمد محل الأصل ومرفقاته المعتمدة؛ يعيد ما أُحل."""
    rows = conn.execute(
        "UPDATE evidence.items SET superseded_by = %s WHERE (id = %s OR parent_evidence_id = %s)"
        " AND status = 'approved' AND superseded_by IS NULL RETURNING id",
        (new_id, old.id, old.id),
    ).fetchall()
    return [r[0] for r in rows]


def locked(conn: Connection, tenant_id: UUID, key: str, when: date | None) -> bool:
    row = conn.execute("SELECT evidence.locked(%s, %s, %s)", (tenant_id, key, when)).fetchone()
    return bool(row and row[0])


def item_locked(conn: Connection, tenant_id: UUID, it: Item) -> bool:
    """قفل الفترة التي يقع فيها الدليل: تاريخه، وإلا يوم رفعه، والمربوط يوم رفع أصله (Q-277)."""
    return locked(conn, tenant_id, it.criterion_key, lock_day(conn, tenant_id, it))


def lock_day(conn: Connection, tenant_id: UUID, it: Item) -> date | None:
    return day_of(conn, tenant_id, it.evidence_date, it.created_at, it.linked_from_id)


def day_of(
    conn: Connection,
    tenant_id: UUID,
    when: date | None,
    at: datetime,
    linked_from: UUID | None = None,
) -> date | None:
    """يوم القفل (``evidence.lock_day``، 0039): التاريخ، وإلا يوم ``at`` بمنطقة المستأجر الزمنية
    (Q-289 البند 8)؛ القاعدة والكود يحسبانه بالدالة نفسها."""
    row = conn.execute(
        "SELECT evidence.lock_day(%s, %s, %s, %s)", (tenant_id, when, at, linked_from)
    ).fetchone()
    return None if row is None else row[0]


def hold_framework(conn: Connection, framework_id: UUID, exclusive: bool = False) -> None:
    """قفل معاملة على الإطار يسلسل الحفظ مع نقل الأدلة إلى نسخته الجديدة (Q-289 البند 10): الحفظ
    مشترك فلا يحجب حفظاً، والنقل حصري فينتظر كل حفظ بدأ قبله ثم يراه."""
    fn = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    conn.execute(f"SELECT {fn}(hashtext('evidence.framework:' || %s))", (str(framework_id),))


def release_lock(
    conn: Connection, key: str, period: str | None, by: UUID, now: datetime, reason: str
) -> UUID | None:
    """يفك القفل النشط لهذا المعيار وهذه الفترة بعينها؛ ``None`` إن لم يوجد."""
    row = conn.execute(
        "UPDATE evidence.locks SET released_by = %s, released_at = %s, release_reason_ar = %s"
        " WHERE criterion_key = %s AND period IS NOT DISTINCT FROM %s AND released_at IS NULL"
        " RETURNING id",
        (by, now, reason, key, period),
    ).fetchone()
    return None if row is None else row[0]


def insert_lock(
    conn: Connection,
    tenant_id: UUID,
    lock_id: UUID,
    framework_id: UUID,
    key: str,
    period: str | None,
    bounds: tuple[date, date] | None,
    by: UUID,
    now: datetime,
) -> bool:
    """``False`` إن كان القفل نفسه قائماً."""
    start, end = bounds if bounds is not None else (None, None)
    row = conn.execute(
        "INSERT INTO evidence.locks (tenant_id, id, framework_id, criterion_key, period,"
        " period_start, period_end, locked_by, locked_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s,"
        " %s) ON CONFLICT (tenant_id, criterion_key, period)"
        " WHERE released_at IS NULL DO NOTHING RETURNING id",
        (tenant_id, lock_id, framework_id, key, period, start, end, by, now),
    ).fetchone()
    return row is not None


def locks(conn: Connection, keys: Collection[str]) -> list[tuple[str, str | None]]:
    rows = conn.execute(
        "SELECT criterion_key, period FROM evidence.locks WHERE criterion_key ="
        " ANY(%s) AND released_at IS NULL ORDER BY criterion_key, period NULLS FIRST",
        (list(keys),),
    )
    return [(r[0], r[1]) for r in rows.fetchall()]


# --- النقل بين نسخ الإطار وأعلام المراجعة (Q-275) ---


@dataclass(frozen=True)
class Carry:
    evidence_id: UUID
    from_version_no: int
    to_version_no: int
    outcome: str
    changed_fields: tuple[str, ...]
    from_node_id: UUID
    to_node_id: UUID | None
    from_requirement_id: UUID | None
    to_requirement_id: UUID | None


def node_changes(conn: Connection, tenant_id: UUID, old: UUID, new: UUID) -> tuple[str, ...]:
    """حقول المحتوى المختلفة بين العقدتين (``evidence.node_changes``، 0037)."""
    row = conn.execute("SELECT evidence.node_changes(%s, %s, %s)", (tenant_id, old, new)).fetchone()
    return tuple(row[0]) if row else ()


def detached(conn: Connection) -> set[tuple[UUID, UUID]]:
    """(الدليل، البند) لما سُجل حذف بنده أو انتقاله: لا يُسجل ثانية مع كل نسخة لاحقة."""
    rows = conn.execute(
        "SELECT evidence_id, from_node_id FROM evidence.carries WHERE to_node_id IS NULL"
    )
    return {(r[0], r[1]) for r in rows.fetchall()}


def carry(
    conn: Connection, tenant_id: UUID, rows: Sequence[Carry], event_id: UUID, now: datetime
) -> None:
    """صف النقل أولاً ثم ربط الدليل: محفز 0037 لا يقبل تغيير البند بلا صف مطابق."""
    inserts = [
        (
            tenant_id,
            r.evidence_id,
            r.from_version_no,
            r.to_version_no,
            r.outcome,
            list(r.changed_fields),
            r.from_node_id,
            r.to_node_id,
            r.from_requirement_id,
            r.to_requirement_id,
            event_id,
            now,
        )
        for r in rows
    ]
    moves = [
        (r.to_node_id, r.to_requirement_id, r.evidence_id) for r in rows if r.to_node_id is not None
    ]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO evidence.carries (tenant_id, evidence_id, from_version_no, to_version_no,"
            " outcome, changed_fields, from_node_id, to_node_id, from_requirement_id,"
            " to_requirement_id, event_id, carried_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            inserts,
        )
        cur.executemany(
            "UPDATE evidence.items SET subcriterion_id = %s, requirement_id = %s WHERE id = %s",
            moves,
        )


NEEDS_REVIEW = (
    "(EXISTS (SELECT 1 FROM evidence.carries c WHERE c.evidence_id = items.id"
    " AND c.outcome <> 'carried' AND c.resolved_at IS NULL)"
    " OR EXISTS (SELECT 1 FROM evidence.items o WHERE o.id = items.linked_from_id"
    " AND o.superseded_by IS NOT NULL))"
)
"""دليل له علم مراجعة مفتوح، أو مربوط بأصل حل محله بديل. المرفوض والمُحَل لا يُراجعان."""
_FLAGGED = (  # شرط ثابت، والقيم معاملات
    "SELECT subcriterion_id, count(*) FROM evidence.items WHERE framework_id = %s"  # noqa: S608
    " AND (criterion_key = ANY(%s) OR unit_id::text = ANY(%s))"
    " AND status <> 'rejected' AND superseded_by IS NULL"
    f" AND {NEEDS_REVIEW} GROUP BY subcriterion_id"
)


def reviews(conn: Connection, it: Item) -> list[dict[str, Any]]:
    """أسباب المراجعة المفتوحة بترتيب النسخ، ثم ``source_replaced`` للربط الذي استُبدل أصله."""
    if it.status == "rejected" or it.superseded_by is not None:
        return []
    out: list[dict[str, Any]] = [
        {"reason": r[0], "changed_fields": r[1], "from_version_no": r[2], "to_version_no": r[3]}
        for r in conn.execute(
            "SELECT outcome, changed_fields, from_version_no, to_version_no FROM evidence.carries"
            " WHERE evidence_id = %s AND outcome <> 'carried' AND resolved_at IS NULL"
            " ORDER BY to_version_no",
            (it.id,),
        ).fetchall()
    ]
    if it.linked_from_id is not None and item(conn, it.linked_from_id).superseded_by is not None:
        out.append({"reason": "source_replaced"})
    return out


def flagged(
    conn: Connection, framework_id: UUID, keys: Collection[str], units: Collection[str] = ()
) -> list[tuple[UUID, int]]:
    """(البند، عدد أدلته الحية الموسومة للمراجعة) في المعايير ``keys`` أو الوحدات ``units``."""
    rows = conn.execute(_FLAGGED, (framework_id, list(keys), list(units))).fetchall()
    return [(r[0], int(r[1])) for r in rows]


_REVIEW_FLAGS = (  # شرط ثابت بلا قيم من المستخدم
    "SELECT id, criterion_key, unit_id, ARRAY(SELECT c.outcome FROM evidence.carries c"  # noqa: S608
    " WHERE c.evidence_id = items.id AND c.outcome <> 'carried' AND c.resolved_at IS NULL"
    " ORDER BY c.to_version_no) || CASE WHEN EXISTS (SELECT 1 FROM evidence.items o"
    " WHERE o.id = items.linked_from_id AND o.superseded_by IS NOT NULL)"
    " THEN ARRAY['source_replaced'] ELSE '{}'::text[] END FROM evidence.items"
    f" WHERE status <> 'rejected' AND superseded_by IS NULL AND {NEEDS_REVIEW}"
    " ORDER BY created_at, id"
)


def review_flags(conn: Connection) -> list[tuple[UUID, str, UUID | None, list[str]]]:
    """(الدليل، مفتاح معياره، وحدته، أسباب مراجعته المفتوحة بترتيب ``reviews``) لكل دليل حي
    موسوم، باستعلام واحد بلا عنوان ولا وصف."""
    return [(r[0], r[1], r[2], list(r[3])) for r in conn.execute(_REVIEW_FLAGS).fetchall()]


@dataclass(frozen=True)
class Suspension:
    evidence_id: UUID
    kind: str
    criterion_key: str
    unit_id: UUID | None
    submitted_by: UUID
    source_submitted_by: UUID | None
    node_id: UUID
    node_code: str
    changed_fields: list[str]
    from_version_no: int
    to_version_no: int
    """نسخة البند الذي عليه الدليل الآن، لا نسخة أول تغيير وحدها."""
    requirement_lost: bool
    """أُعيدت صياغة متطلبه بلا نظير واحد معروف: التأكيد وحده لا يعيده إلى متطلب."""


_SUSPENSIONS = (  # شرط ثابت، والقيم معاملات
    "SELECT i.id, i.kind, i.criterion_key, i.unit_id, i.submitted_by, o.submitted_by, n.id, n.code,"  # noqa: S608
    f" ARRAY(SELECT DISTINCT f.name FROM (SELECT unnest(c.changed_fields) AS name"
    f" {_suspending('i')}) f ORDER BY 1),"
    f" (SELECT min(c.from_version_no) {_suspending('i')}), v.version_no,"
    f" i.requirement_id IS NULL AND EXISTS (SELECT 1 {_suspending('i')}"
    " AND c.from_requirement_id IS NOT NULL)"
    " FROM evidence.items i JOIN framework.nodes n ON n.id = i.subcriterion_id"
    " JOIN framework.versions v ON v.id = n.version_id"
    " LEFT JOIN evidence.items o ON o.id = i.linked_from_id"
    f" WHERE i.framework_id = %s AND {suspended_sql('i')} ORDER BY i.created_at, i.id"
)


def suspensions(conn: Connection, framework_id: UUID) -> list[Suspension]:
    """أدلة الإطار الموقوف احتسابها، بلا عنوان ولا وصف."""
    return [Suspension(*r) for r in conn.execute(_SUSPENSIONS, (framework_id,)).fetchall()]


@dataclass(frozen=True)
class Dispute:
    evidence_id: UUID
    kind: str
    criterion_key: str
    unit_id: UUID | None
    node_id: UUID
    node_code: str
    conflict_ids: list[UUID]


_DISPUTES = (  # شرط ثابت، والقيم معاملات
    "SELECT i.id, i.kind, i.criterion_key, i.unit_id, n.id, n.code,"  # noqa: S608
    f" ARRAY(SELECT DISTINCT cs.conflict_id {_disputing('i')} ORDER BY 1)"
    " FROM evidence.items i JOIN framework.nodes n ON n.id = i.subcriterion_id"
    f" WHERE i.framework_id = %s AND {disputed_sql('i')} ORDER BY i.created_at, i.id"
)


def disputes(conn: Connection, framework_id: UUID) -> list[Dispute]:
    """أدلة الإطار المجمدة لتعارض أرقامها، بلا رقم ولا اسم."""
    return [Dispute(*r) for r in conn.execute(_DISPUTES, (framework_id,)).fetchall()]


def suspended_by(conn: Connection, event_id: UUID) -> dict[str, int]:
    """مفتاح المعيار ← عدد أدلته المعتمدة التي أوقفها نقل هذا الحدث."""
    rows = conn.execute(
        "SELECT i.criterion_key, count(*) FROM evidence.carries c"  # noqa: S608 - شرط ثابت
        " JOIN evidence.items i ON i.id = c.evidence_id WHERE c.event_id = %s"
        f" AND {current_sql('i')} AND evidence.carry_suspends(c.tenant_id, c.outcome,"
        " c.changed_fields, c.from_node_id, c.to_node_id) GROUP BY 1 ORDER BY 1",
        (event_id,),
    ).fetchall()
    return {r[0]: int(r[1]) for r in rows}


def resolve_reviews(
    conn: Connection, item_id: UUID, by: UUID, now: datetime, outcomes: Sequence[str]
) -> list[str]:
    rows = conn.execute(
        "UPDATE evidence.carries SET resolved_by = %s, resolved_at = %s WHERE evidence_id = %s"
        " AND outcome = ANY(%s) AND resolved_at IS NULL RETURNING outcome",
        (by, now, item_id, list(outcomes)),
    ).fetchall()
    return sorted(r[0] for r in rows)


# --- المؤشرات ---


@dataclass(frozen=True)
class Methodology:
    """منهجية المؤشر (``kpi-series`` 1.1.0)."""

    formula_ar: str
    source_ar: str
    scope_ar: str | None = None
    sample_ar: str | None = None
    owner_unit_id: UUID | None = None
    frequency: str | None = None
    """دورية القياس (``kpi-series`` 1.2.0، Q-307 البند 5)."""

    def document(self) -> dict[str, Any]:
        unit = self.owner_unit_id
        extra = {"frequency": self.frequency} if holds_frequency() else {}
        return {
            "formula_ar": self.formula_ar,
            "source_ar": self.source_ar,
            "scope_ar": self.scope_ar,
            "sample_ar": self.sample_ar,
            "owner_unit_id": None if unit is None else str(unit),
            **extra,
        }


def holds_frequency() -> bool:
    """هل ضم عقد ``kpi-series`` دورية القياس؟ قبله لا تُقبل ولا تظهر في الوثيقة."""
    return "frequency" in load_schema("kpi-series")["properties"]["methodology"]["properties"]


@dataclass(frozen=True)
class Series:
    id: UUID
    name_ar: str
    unit: str
    direction: str
    target: str | None
    baseline_period: str | None
    baseline_value: str | None
    baseline_evidence_id: UUID | None
    methodology: Methodology | None = None


_METHODOLOGY = 6  # أعمدة methodology_* (0039، 0048)


def renamed_sql(series: str) -> str:
    """الاسم الساري بعد قرار تعارض «مؤشران مختلفان»؛ اسم الصف الأصلي لا يتغير (0047).
    ``series`` عمود أو ``%s``."""
    return (
        f"SELECT r.new_name_ar FROM evidence.kpi_renames r WHERE r.series_id = {series}"  # noqa: S608
        " ORDER BY r.seq DESC LIMIT 1"
    )


def renamed_to(conn: Connection, series_id: UUID) -> str | None:
    row = conn.execute(renamed_sql("%s"), (series_id,)).fetchone()
    return None if row is None else row[0]


_SERIES = (
    f"SELECT id, coalesce(({renamed_sql('kpi_series.id')}), name_ar), unit, direction, target,"  # noqa: S608
    " baseline_period, baseline_value,"
    " baseline_evidence_id, methodology_formula_ar, methodology_source_ar, methodology_scope_ar,"
    " methodology_sample_ar, methodology_owner_unit_id, methodology_frequency"
    " FROM evidence.kpi_series"
)


def _methodology_row(m: Methodology | None) -> tuple[Any, ...]:
    if m is None:
        return (None,) * _METHODOLOGY
    return (m.formula_ar, m.source_ar, m.scope_ar, m.sample_ar, m.owner_unit_id, m.frequency)


def _series(row: Sequence[Any]) -> Series:
    m = None if row[8] is None else Methodology(*row[8:14])
    return Series(row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7], m)


def insert_series(conn: Connection, tenant_id: UUID, s: Series, by: UUID, now: datetime) -> None:
    conn.execute(
        "INSERT INTO evidence.kpi_series (tenant_id, id, name_ar, unit, direction, target,"
        " baseline_period, baseline_value, baseline_evidence_id, created_by, created_at,"
        " methodology_formula_ar, methodology_source_ar, methodology_scope_ar,"
        " methodology_sample_ar, methodology_owner_unit_id, methodology_frequency)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            tenant_id,
            s.id,
            s.name_ar,
            s.unit,
            s.direction,
            s.target,
            s.baseline_period,
            s.baseline_value,
            s.baseline_evidence_id,
            by,
            now,
            *_methodology_row(s.methodology),
        ),
    )


def methodologies(conn: Connection, item_ids: Collection[UUID]) -> dict[str, dict[str, Any]]:
    """دليل السلسلة ← ما يقرؤه حساب الفجوات من منهجيتها، بلا قيمها ولا اسمها."""
    rows = conn.execute(
        "SELECT i.id::text, k.methodology_formula_ar, k.methodology_source_ar,"
        " k.methodology_owner_unit_id::text, k.methodology_frequency"
        " FROM evidence.items i JOIN evidence.kpi_series k ON k.tenant_id = i.tenant_id"
        " AND k.id = i.kpi_series_id WHERE i.id = ANY(%s)",
        (list(item_ids),),
    )
    fields = ("formula_ar", "source_ar", "owner_unit_id", "frequency")
    return {r[0]: dict(zip(fields, r[1:], strict=True)) for r in rows.fetchall()}


def set_methodology(conn: Connection, series_id: UUID, m: Methodology) -> None:
    conn.execute(
        "UPDATE evidence.kpi_series SET methodology_formula_ar = %s, methodology_source_ar = %s,"
        " methodology_scope_ar = %s, methodology_sample_ar = %s, methodology_owner_unit_id = %s,"
        " methodology_frequency = %s WHERE id = %s",
        (*_methodology_row(m), series_id),
    )


def series(conn: Connection, series_id: UUID) -> Series:
    found = series_many(conn, [series_id])
    if not found:
        raise EvidenceNotFound("لا سلسلة مؤشر بهذا المعرّف")
    return found[0]


def series_many(conn: Connection, series_ids: Collection[UUID]) -> list[Series]:
    """السلاسل الموجودة من ``series_ids`` باستعلام واحد (لا يُعاد ما ليس في المستأجر)."""
    rows = conn.execute(f"{_SERIES} WHERE id = ANY(%s)", (list(series_ids),)).fetchall()
    return [_series(r) for r in rows]


def series_items(conn: Connection, series_ids: Collection[UUID]) -> list[Item]:
    """أدلة السلاسل ``series_ids`` باستعلام واحد."""
    return items(conn, "kpi_series_id = ANY(%s)", (list(series_ids),))


def series_item(conn: Connection, series_id: UUID, lock: bool = False) -> Item:
    row = conn.execute(
        f"{_SELECT} WHERE kpi_series_id = %s" + (" FOR UPDATE" if lock else ""),
        (series_id,),
    ).fetchone()
    if row is None:
        raise EvidenceNotFound("لا سلسلة مؤشر بهذا المعرّف")
    return Item(*row)


def insert_values(
    conn: Connection,
    tenant_id: UUID,
    series_id: UUID,
    rows: Sequence[tuple[str, str, UUID]],
    by: UUID,
    now: datetime,
) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO evidence.kpi_values (tenant_id, series_id, period, value,"
            " source_evidence_item_id, created_by, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [(tenant_id, series_id, p, v, s, by, now) for p, v, s in rows],
        )


def values(conn: Connection, series_ids: Collection[UUID]) -> list[tuple[UUID, str, str, UUID]]:
    """(السلسلة، الفترة، القيمة، الدليل المصدر) مرتبة بالسلسلة ثم الفترة."""
    rows = conn.execute(
        "SELECT series_id, period, value, source_evidence_item_id FROM"
        " evidence.kpi_values WHERE series_id = ANY(%s) ORDER BY series_id, period",
        (list(series_ids),),
    ).fetchall()
    return [(r[0], r[1], r[2], r[3]) for r in rows]

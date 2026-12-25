"""ربط المستخدم بوظيفته في الهيكل (C2، C25، T-202-cont؛ DS-02.R008، DS-04.R006، Q-330 البند 7).

- **التسجيل** (``record``): وظيفة ومستخدم بمعرّفيهما، وتاريخ بداية، ونهاية إن عُرفت. لا يُستنتج ربط
  من اسم ولا بريد، ولا من صف شخص في الهيكل المستورد.
- **الاعتماد** (``decide``): شخص آخر غير من سجله وغير صاحبه. قبله لا أثر للربط.
- **الإنهاء** (``end`` ثم ``decide_ending``): تقديم النهاية بسبب، بالدورة نفسها. يوم قبل البداية
  يلغي الربط.
- **التقاطع:** شاغل واحد للوظيفة في اليوم (409 ``position_taken``، والقاعدة تمنعه أيضاً). ومستخدم
  في وظيفتين معاً جائز [افتراض] ويظهر في ``also_holds``.
- **الشغور:** لا شاغل معتمد في اليوم ← ``vacant`` صراحة (``on``).

بيانات شخصية: المستخدم واسمه ``***`` لمن لا يملك ``org.personal.read``، وكشفهما يُدقَّق
``org.personal_read``. والتدقيق بالمعرّفات والتواريخ، بلا اسم ولا نص حر.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.identity.api import display_names, local_day, user_status
from app.organization import holders_record as store
from app.organization.holders_record import Ending, Holder
from app.organization.knowledge import KnowledgeConflict, KnowledgeSettings
from app.organization.knowledge_content import KnowledgeInvalid, Reader
from app.organization.record import OrgNotFound, position_place
from app.organization.service import (
    MASK,
    PERSONAL_READ,
    PERSONAL_READ_ACTION,
    WRITE_REJECTED,
    Outcome,
    audit_wired,
)
from app.policy.api import (
    Awaiting,
    Deciding,
    PermissionDenied,
    Resource,
    Subject,
    authorize,
    require,
)
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "org_position_link"
READ = "org.read"
MANAGE, APPROVE = "org.position_link.manage", "org.position_link.approve"
SAVED, DECIDED = "org.position_link_saved", "org.position_link_decided"
END_SAVED, END_DECIDED = "org.position_ending_saved", "org.position_ending_decided"
EVENTS = (SAVED, DECIDED, END_SAVED, END_DECIDED)
"""مقترح ``audit-event`` 1.41.0."""
STATUSES = ("pending", "approved", "rejected")
NOTE = 300
Written = tuple[UUID, UUID | None]
"""الربط المكتوب، والإنهاء إن كان هو المكتوب: التدقيق يسميه بمعرّفه لا بأنه الأحدث."""
_REJECTIONS = (PermissionDenied, KnowledgeInvalid, KnowledgeConflict, OrgNotFound)


def _utcnow() -> datetime:
    return datetime.now(UTC)


class HolderService:
    def __init__(
        self, settings: KnowledgeSettings, clock: Callable[[], datetime] = _utcnow
    ) -> None:
        self.settings, self._clock = settings, clock

    # --- القراءة ---

    def links(
        self, conn: Connection, subject: Subject, status: str = "approved",
        position_id: UUID | None = None, limit: int | None = None, offset: int = 0,
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        require(subject, READ, _resource(subject))
        _wired()
        size = self.settings.max_limit if limit is None else limit
        if status not in STATUSES or not 1 <= size <= self.settings.max_limit or offset < 0:
            raise KnowledgeInvalid(
                "invalid_page",
                f"الحالة من: {'، '.join(STATUSES)}؛ وحد الصفحة من 1 إلى {self.settings.max_limit}",
            )
        with tenant_scope(conn, subject.tenant_id):
            total, rows = store.page(conn, status, position_id, size, offset)
            items = self._present(conn, subject, rows, ip)
        return {"total": total, "limit": size, "offset": offset, "items": items}

    def on(
        self, conn: Connection, subject: Subject, position_id: UUID, day: date | None = None,
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``held`` بشاغلها أو ``vacant`` في اليوم (اليوم الحالي إن لم يُذكر)."""
        require(subject, READ, _resource(subject))
        _wired()
        with tenant_scope(conn, subject.tenant_id):
            day = day or local_day(conn, subject.tenant_id, self._clock())
            if store.position_status(conn, position_id) is None:
                raise OrgNotFound("لا وظيفة بهذا المعرّف")
            found = store.holder_on(conn, position_id, day)
            shown = self._present(conn, subject, [found] if found else [], ip)
        return {"position_id": str(position_id), "on": day.isoformat(),
                "state": "held" if shown else "vacant",
                "holder": shown[0] if shown else None}  # fmt: skip

    def _present(
        self, conn: Connection, subject: Subject, rows: list[Holder], ip: str | None
    ) -> list[dict[str, Any]]:
        if not rows:
            return []
        by_link: dict[UUID, list[dict[str, Any]]] = {}
        for e in store.endings(conn, [h.id for h in rows]):
            by_link.setdefault(e.holder_id, []).append(_ending_view(e))
        reveals = authorize(subject, PERSONAL_READ, _resource(subject)).allowed
        names = display_names(conn, {h.user_id for h in rows}) if reveals else {}
        if reveals:
            self._audit(conn, subject, ip, PERSONAL_READ_ACTION, None, {"count": len(rows)})
        return [
            {"id": str(h.id), "position_id": str(h.position_id), "status": h.status,
             "user_id": str(h.user_id) if reveals else MASK,
             "user_name_ar": names.get(h.user_id, MASK),
             "starts_on": h.starts_on.isoformat(), "ends_on": _iso(h.ends_on),
             "also_holds": h.also_holds if reveals else MASK,
             "created_at": h.created_at.isoformat(), "decided_at": _iso(h.decided_at),
             "note_ar": h.note_ar if reveals else MASK,
             "endings": by_link.get(h.id, []) if reveals else MASK}
            for h in rows
        ]  # fmt: skip

    # --- الكتابة ---

    def record(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        def write() -> Written:
            require(subject, MANAGE, _resource(subject))
            _wired()
            r = Reader(body)
            r.only(("position_id", "user_id", "starts_on", "ends_on"))
            position, user = _uuid(r, "position_id"), _uuid(r, "user_id")
            starts, ends = _day(r, "starts_on"), _day(r, "ends_on", required=False)
            if starts and ends and ends < starts:
                r.fail("ends_on", "لا يسبق تاريخ البداية")
            r.done({})
            assert position and user and starts  # noqa: S101 - done يرفض الناقص
            self._linkable(conn, position, user, starts, ends)
            link_id = uuid4()
            store.insert_holder(conn, subject.tenant_id, link_id, position, user, starts, ends,
                                subject.user_id, self._clock())  # fmt: skip
            return link_id, None

        return self._written(conn, subject, ip, "position_link_save", None, SAVED, write)

    def decide(
        self, conn: Connection, subject: Subject, link_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        def write() -> Written:
            found = store.holder(conn, link_id)
            status, note = self._verdict(subject, body, found, link_id, found)
            assert found  # noqa: S101 - _verdict يرفض الغائب
            if status == "approved":
                self._linkable(conn, found.position_id, found.user_id, found.starts_on,
                               found.ends_on)  # fmt: skip
            store.decide(conn, "position_holders", link_id, status, subject.user_id,
                         self._clock(), note)  # fmt: skip
            return link_id, None

        return self._written(conn, subject, ip, "position_link_decide", link_id, DECIDED, write)

    def end(
        self, conn: Connection, subject: Subject, link_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """يقترح نهاية أقرب لربط معتمد: ``ends_on`` و ``reason_ar``."""

        def write() -> Written:
            require(subject, MANAGE, _resource(subject, link_id))
            _wired()
            found = store.holder(conn, link_id)
            if found is None:
                raise OrgNotFound("لا ربط بهذا المعرّف")
            r = Reader(body)
            r.only(("ends_on", "reason_ar"))
            ends, reason = _day(r, "ends_on"), r.text("reason_ar", NOTE)
            if ends and ends < found.starts_on - timedelta(days=1):
                r.fail("ends_on", "لا يسبق اليوم السابق للبداية (وبه يُلغى الربط)")
            if ends and found.ends_on and ends >= found.ends_on:
                r.fail("ends_on", "الإنهاء يقدّم النهاية المسجلة ولا يمددها؛ التمديد ربط جديد")
            r.done({})
            assert ends and reason  # noqa: S101 - done يرفض الناقص
            if found.status != "approved":
                raise KnowledgeConflict("wrong_status", "الإنهاء لربط معتمد")
            if any(e.status == "pending" for e in store.endings(conn, [link_id])):
                raise KnowledgeConflict("ending_pending", "لهذا الربط إنهاء ينتظر القرار")
            ending_id = uuid4()
            store.insert_ending(conn, subject.tenant_id, ending_id, link_id, ends, reason,
                                subject.user_id, self._clock())  # fmt: skip
            return link_id, ending_id

        return self._written(conn, subject, ip, "position_ending_save", link_id, END_SAVED, write)

    def decide_ending(
        self, conn: Connection, subject: Subject, ending_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        def write() -> Written:
            found = store.ending(conn, ending_id)
            link = None if found is None else store.holder(conn, found.holder_id)
            status, note = self._verdict(subject, body, found, ending_id, link)
            assert found  # noqa: S101 - _verdict يرفض الغائب
            store.decide(conn, "position_endings", ending_id, status, subject.user_id,
                         self._clock(), note)  # fmt: skip
            return found.holder_id, ending_id

        return self._written(conn, subject, ip, "position_ending_decide", ending_id, END_DECIDED,
                             write)  # fmt: skip

    def awaiting(self, conn: Connection, subject: Subject) -> dict[str, Awaiting]:
        """الربط والإنهاء المعلقان اللذان يبت فيهما الفاعل (صندوق الاعتماد، T-211-cont): لا ما سجله
        ولا ما يخص وظيفته. المستخدم المربوط لا يُسمى هنا: يُقرأ من قائمة الربط فيُدقَّق كشفه."""
        links, ends, deciding = Awaiting(), Awaiting(), Deciding(subject, APPROVE)
        with tenant_scope(conn, subject.tenant_id):
            for h, e in store.pending(conn):
                by = h.created_by if e is None else e.created_by
                verdict = deciding.verdict(RESOURCE, partial(_resource, subject), [by])
                if verdict == "yes" and h.user_id == subject.user_id:
                    verdict = "own"
                (links if e is None else ends).add(verdict, partial(_waiting, conn, h, e))
        return {"links": links, "endings": ends}

    def _written(
        self, conn: Connection, subject: Subject, ip: str | None, operation: str,
        given: UUID | None, event: str, write: Callable[[], Written],
    ) -> dict[str, Any]:  # fmt: skip
        """الكتابة وتدقيقها في معاملة واحدة تحت القفل؛ والرفض يُدقَّق بعد التراجع برمزه وحده."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(store.LOCK, (str(subject.tenant_id),))
                link_id, ending_id = write()
                found = store.holder(conn, link_id)
                assert found is not None  # noqa: S101 - كُتب تحت القفل نفسه
                ending = None if ending_id is None else store.ending(conn, ending_id)
                self._audit(conn, subject, ip, event, found.id, _details(found, ending))
                return self._present(conn, subject, [found], ip)[0]
        except _REJECTIONS as exc:
            code, errors = "not_found", 0
            if isinstance(exc, PermissionDenied):
                state = exc.decision.license_state
                code = "forbidden" if state is None else f"license_{state}"
            elif isinstance(exc, KnowledgeInvalid):
                code, errors = exc.code, len(exc.errors)
            elif isinstance(exc, KnowledgeConflict):
                code = exc.code
            details = {"operation": operation, "code": code, "errors": errors}
            with tenant_scope(conn, subject.tenant_id):
                self._audit(conn, subject, ip, WRITE_REJECTED, given, details, "failure")
            raise

    @staticmethod
    def _verdict(
        subject: Subject, body: Mapping[str, Any], found: Holder | Ending | None, row_id: UUID,
        link: Holder | None,
    ) -> tuple[str, str | None]:  # fmt: skip
        """القرار بعد التصريح: معلق، وليس لمن سجله (السياسة) ولا لصاحب الربط."""
        require(subject, APPROVE, _resource(subject, row_id),
                {} if found is None else {"submitted_by": found.created_by})  # fmt: skip
        _wired()
        if found is None or link is None:
            raise OrgNotFound("لا سجل بهذا المعرّف")
        r = Reader(body)
        r.only(("decision", "note_ar"))
        decision = r.choice("decision", ("approve", "reject"))
        note = r.text("note_ar", NOTE, required=decision == "reject")
        r.done({})
        if found.status != "pending":
            raise KnowledgeConflict("wrong_status", "حُسم هذا السجل من قبل")
        if link.user_id == subject.user_id:
            raise KnowledgeConflict("own_position", "صاحب الربط لا يبتّ في ربط وظيفته")
        return "approved" if decision == "approve" else "rejected", note

    @staticmethod
    def _linkable(
        conn: Connection, position_id: UUID, user_id: UUID, starts_on: date, ends_on: date | None
    ) -> None:
        """عند التسجيل وعند الاعتماد: ما كان صالحاً قد يتغير بينهما."""
        state = store.position_status(conn, position_id)
        if state is None:
            raise OrgNotFound("لا وظيفة بهذا المعرّف")
        if state != "active":
            raise KnowledgeConflict("position_inactive", "وحدة الوظيفة غير نشطة")
        account = user_status(conn, user_id)
        if account is None:
            raise OrgNotFound("لا مستخدم بهذا المعرّف")
        if account != "active":
            raise KnowledgeConflict("user_disabled", "حساب المستخدم معطّل")
        other = store.taken(conn, position_id, starts_on, ends_on)
        if other is not None:
            until = "بلا نهاية" if other[1] is None else f"إلى {other[1]}"
            raise KnowledgeConflict(
                "position_taken",
                f"للوظيفة شاغل معتمد من {other[0]} {until}؛ أنهِ ربطه أولاً أو غيّر الفترة",
            )

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str,
        row_id: UUID | None, details: Mapping[str, object], outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        if not audit_wired(action):
            return
        append(
            conn, tenant_id=subject.tenant_id, action=action, resource_type=RESOURCE,
            actor=Actor(type="user", id=str(subject.user_id), ip=ip),
            resource_id=None if row_id is None else str(row_id),
            details=details, outcome=outcome, now=self._clock(),
        )  # fmt: skip


def _waiting(conn: Connection, h: Holder, e: Ending | None) -> dict[str, Any]:
    place = position_place(conn, h.position_id)
    until = "بلا نهاية مسجلة" if h.ends_on is None else f"إلى {h.ends_on.isoformat()}"
    text = f"من {h.starts_on.isoformat()} {until}"
    if e is not None:
        text = f"{text}. النهاية المقترحة {e.ends_on.isoformat()}"
    row = h if e is None else e
    return {"id": str(row.id), "since": row.created_at.isoformat(), "link_id": str(h.id),
            "title_ar": "وظيفة" if place is None else place.name_ar, "text_ar": text,
            "position_id": str(h.position_id)}  # fmt: skip


def _wired() -> None:
    if not all(map(audit_wired, EVENTS)):
        raise KnowledgeConflict("contract_pending", "ربط الوظائف بانتظار ضم أحداث تدقيقه المقترحة")


def _resource(subject: Subject, row: UUID | None = None) -> Resource:
    return Resource(RESOURCE, subject.tenant_id, None if row is None else str(row))


def _uuid(r: Reader, name: str) -> UUID | None:
    if r.body.get(name) is None:
        r.fail(name, "إلزامي")
        return None
    found = r.uuid(name)
    return None if found is None else UUID(found)


def _day(r: Reader, name: str, required: bool = True) -> date | None:
    value = r.body.get(name)
    if value is None and not required:
        return None
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        r.fail(name, "تاريخ بصيغة YYYY-MM-DD")
        return None


def _iso(moment: date | None) -> str | None:
    return None if moment is None else moment.isoformat()


def _ending_view(e: Ending) -> dict[str, Any]:
    return {"id": str(e.id), "ends_on": e.ends_on.isoformat(), "reason_ar": e.reason_ar,
            "status": e.status, "decided_at": _iso(e.decided_at), "note_ar": e.note_ar}  # fmt: skip


def _details(h: Holder, e: Ending | None) -> dict[str, object]:
    """معرّفات وتواريخ وحالة. لا اسم ولا سبب ولا ملاحظة."""
    out: dict[str, object] = {
        "position_id": str(h.position_id), "user_id": str(h.user_id), "status": h.status,
        "starts_on": h.starts_on.isoformat(), "ends_on": _iso(h.ends_on),
    }  # fmt: skip
    if e is not None:
        out.update(ending_id=str(e.id), ending_status=e.status,
                   ending_on=e.ends_on.isoformat())  # fmt: skip
    return out

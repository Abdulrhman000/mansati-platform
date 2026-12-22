"""خدمة الرسم المؤسسي: الاستيراد والقراءة والسلاسل (C2، S6، T-101c؛ DS-02.R008، DS-02.R001).

كل عملية خلف ``authorize()`` بحالة الرخصة، وفي ``tenant_scope`` الفاعل على اتصاله:

- **``import_file``** (``org.import``): ``read_tables`` من منفذ الموصلات (T-016: الحجم والنوع من
  المحتوى والامتداد والماكرو وحدود الجداول)، ثم ``parse`` و ``merge`` (``graph.py``) على الرسم
  المحفوظ تحت قفل استشاري لكل مستأجر (لا استيرادان متزامنان يصنعان دورة). أي خطأ ← لا كتابة،
  و ``OrgImportInvalid`` بالأخطاء العربية وأرقام أسطرها. النجاح: الملف نفسه يُحفظ بالموصل
  (``connector.import`` بفاعل النظام، مشفراً، ومعه تدقيقه) مرجعاً لمنشأ الصفوف، ثم الفرق في معاملة
  واحدة مع حدث ``org.imported``.
- **``graph``** و **``unit_chain``** و **``reporting_chain``** (``org.read``): الرسم كله أو شجرة
  وحدة، وسلسلة الوحدات حتى القطاع، وخط الرفع حتى أعلاه.

**T-102d (DS-02.R001):** الملف نفسه يحمل الاختصاصات والإجراءات وخطواتها و RACI؛ فحصها بعد الهيكل
(``duties.merge_duties``، ورفض RACI الناقص)، وكتابتها في المعاملة نفسها مع علامات المراجعة على صفوف
RACI التي تغيّرت تحتها عقدة، ثم حدث ``org.graph_changed`` إن تغيّر شيء (``events.py``، Q-240).

**T-101-cont (DS-02.R001، DS-02.R008):** أسماء الأشخاص ``***`` لمن لا يملك ``org.personal.read``
(Q-235)، والوحدة غير النشطة ووظائفها خارج القراءة النشطة (Q-237)، والوثائق متحقق منها بعقودها
(``organization-position`` و ``person-profile``). والكتابة عبر الواجهة (``org.manage``، Q-248)
تبني من الطلب جداول كجداول الملف فتمر بـ ``parse`` و ``merge`` و ``merge_duties`` أنفسها، ثم
``_commit`` نفسه بلا ملف. العلامات بنيوية وحدها (Q-249).

**التدقيق:** ``org.imported`` في العقد فيُكتب مع التغيير. ``org.import_rejected`` (الرفض) ليس في
العقد بعد: يُكتب فقط حين يضمه (``audit_wired``؛ المقترح في وصف الـ PR)، في معاملة مستقلة بعد
التراجع، بلا محتوى الملف ولا اسمه. وكذلك خلف العقد (المقترح في وصف الـ PR): ``org.personal_read``
(القراءة غير المقنّعة فعلاً، كـ ``audit.personal_read``)، و ``org.mandate_saved`` و ``org.sop_saved``
و ``org.raci_saved``.

**T-101-cont2 (Q-256):** رفض واجهات الكتابة (منع الصلاحية، أو الفحص، أو إجراء غير موجود) يُدقَّق
``org.write_rejected`` بمقابل ``org.import_rejected``: خلف العقد (المقترح في ``.pr/``)، في معاملة
مستقلة بعد التراجع، وتفاصيله نوع العملية ورمز الرفض وعدد الأخطاء وحدها، بلا شيء من جسم الطلب.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from typing import Any, Literal
from uuid import UUID

from app.audit.api import Actor, append, publish_event
from app.integration.api import FileImport, FileRejected, Table, read_tables
from app.organization import record
from app.organization.duties import drop_steps, merge_duties, review_marks
from app.organization.events import GRAPH_CHANGED, Counts, GraphChanged
from app.organization.graph import Entity, Graph, Issue, Parsed, changed, merge, parse
from app.organization.reach import reach
from app.organization.record import OrgNotFound, Row, Snapshot
from app.policy.api import PermissionDenied, Resource, Subject, authorize, require
from app.shared.config import Setting, load_defaults
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

IMPORTED_ACTION = "org.imported"
PERSONAL_READ = "org.personal.read"
PERSONAL_READ_ACTION = "org.personal_read"
POSITION = "organization-position"
PERSON = "person-profile"
MANDATE_SAVED = "org.mandate_saved"
SOP_SAVED = "org.sop_saved"
RACI_SAVED = "org.raci_saved"
MASK = "***"
REJECTED_ACTION = "org.import_rejected"
WRITE_REJECTED = "org.write_rejected"
Operation = Literal["mandate", "sop", "raci"]
RESOURCE = "org_graph"
Outcome = Literal["success", "failure"]


def audit_wired(action: str) -> bool:
    """هل يضم عقد ``audit-event`` الإجراء؟ لا كتابة لإجراء خارج العقد."""
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


@dataclass(frozen=True)
class OrgSettings:
    max_seconds: float
    max_reported_errors: int

    def __post_init__(self) -> None:
        if self.max_seconds <= 0 or self.max_reported_errors < 1:
            raise ValueError("إعدادات الهيكل organization.import.* يجب أن تكون موجبة")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> OrgSettings:
        settings = load_defaults() if settings is None else settings
        return cls(float(settings["organization.import.max_seconds"].value),
                   int(settings["organization.import.max_reported_errors"].value))  # fmt: skip


class OrgImportInvalid(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """الملف مرفوض كاملاً: ``errors`` أول ``max_reported_errors`` خطأ، و ``total`` عددها كلها."""

    def __init__(self, issues: list[Issue], limit: int) -> None:
        self.total = len(issues)
        self.errors = [i.as_dict() for i in issues[:limit]]
        self.message = f"الملف مرفوض كاملاً ولم يُكتب منه شيء: {self.total} خطأ"
        super().__init__(self.message)


class OrgWriteInvalid(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """طلب كتابة مرفوض كاملاً (Q-248): الأخطاء نفسها التي يرفض بها الاستيراد، والعنصر رقمه في
    الطلب (1 = أول عنصر من نوعه) بدل سطر الملف."""

    def __init__(self, issues: list[Issue], limit: int) -> None:
        self.total = len(issues)
        self.errors = [{"entity": i.sheet, "item": i.line - 1, "code": i.code,
                        "message": f"{i.sheet}، العنصر {i.line - 1}: {i.message}"}
                       for i in issues[:limit]]  # fmt: skip
        self.message = f"الطلب مرفوض ولم يُكتب منه شيء: {self.total} خطأ"
        super().__init__(self.message)


@dataclass(frozen=True)
class _Plan:
    """طلب كتابة مقروءاً على الرسم المحفوظ: صفوفه وأخطاؤها، والتدقيق، والخطوات المحذوفة."""

    parsed: Parsed
    issues: list[Issue]
    audit: tuple[str, str | None, Mapping[str, object]]
    removed: frozenset[tuple[str, int]] = frozenset()


# أعمدة الجداول التي يُبنى منها طلب الكتابة، فيمر بقراءة الملف وفحصه نفسيهما (Q-248).
_HEADERS: Mapping[str, tuple[str, ...]] = {
    "mandates": ("code", "unit_code", "text_ar"),
    "sops": ("code", "title_ar", "unit_code", "owner_position_code"),
    "steps": ("sop_code", "step_no", "title_ar", "mandate_code", "task_class"),
    "raci": ("sop_code", "step_no", "role", "position_code"),
}


def _table(entity: str, items: Sequence[Mapping[str, Any]]) -> Table:
    header = _HEADERS[entity]
    rows = tuple(tuple("" if item.get(c) is None else str(item[c]) for c in header)
                 for item in items)  # fmt: skip
    return Table(entity, (header, *rows))


def _raci_table(sop_code: str, steps: Sequence[Mapping[str, Any]]) -> list[Table]:
    rows = [{**a, "sop_code": sop_code, "step_no": st["step_no"]}
            for st in steps for a in st.get("raci") or ()]  # fmt: skip
    return [_table("raci", rows)] if rows else []


def utcnow() -> datetime:
    return datetime.now(UTC)


class OrgService:
    def __init__(
        self, files: FileImport, settings: OrgSettings, *, clock: Callable[[], datetime] = utcnow
    ) -> None:
        self.files, self.settings, self._clock = files, settings, clock

    # --- الاستيراد ---

    def import_file(
        self, conn: Connection, subject: Subject, data: bytes, name: str,
        entity: Entity = "units", ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        tenant_id = subject.tenant_id
        require(subject, "org.import", Resource(RESOURCE, tenant_id))
        digest = hashlib.sha256(data).hexdigest()
        try:
            parsed, issues = parse(read_tables(data, name, self.files.limits), entity)
        except FileRejected as exc:
            self._rejected(conn, subject, ip, exc.code, 0, digest)
            raise
        now = self._clock()
        try:
            with tenant_scope(conn, tenant_id):
                conn.execute(record.LOCK, (str(tenant_id),))
                before = record.load(conn, tenant_id)
                old, after, issues = _merged(before, parsed, issues)
                if issues:
                    raise OrgImportInvalid(issues, self.settings.max_reported_errors)
                system = Subject.for_system(tenant_id, subject.license_state)
                stored = self.files.import_file(conn, system, data, name).file
                details = {"file_id": str(stored.id), "sha256": stored.sha256}
                counts, marked = self._commit(
                    conn, subject, ip, (before, old, after), parsed, now, stored.id,
                    (IMPORTED_ACTION, str(stored.id), details),
                )  # fmt: skip
        except OrgImportInvalid as exc:
            self._rejected(conn, subject, ip, "invalid_rows", exc.total, digest)
            raise
        return {"file_id": str(stored.id), **counts, "raci_marked": marked,
                "ignored_sheets": list(parsed.ignored_sheets)}  # fmt: skip

    def _commit(
        self, conn: Connection, subject: Subject, ip: str | None,
        graphs: tuple[Snapshot, Graph, Graph], parsed: Parsed, now: datetime,
        file_id: UUID | None, audit: tuple[str, str | None, Mapping[str, object]],
        removed: frozenset[tuple[str, int]] = frozenset(),
    ) -> tuple[dict[str, dict[str, int]], int]:  # fmt: skip
        """يكتب الفرق مع علامات المراجعة البنيوية (Q-249)، ثم التدقيق، ثم ``org.graph_changed`` إن
        تغيّر شيء؛ كله في معاملة المستدعي. للاستيراد والكتابة عبر الواجهة سواء."""
        before, old, after = graphs
        resupplied = frozenset(a.step for _, a in parsed.raci)
        marks = review_marks(old, after, set(resupplied), removed)
        written, marked = record.write(conn, before, after, file_id, now, resupplied, marks,
                                       removed)  # fmt: skip
        counts = {entity: w.as_dict() for entity, w in written.items()}
        action, resource_id, details = audit
        self._audit(conn, subject, ip, action, resource_id,
                    {**details, **counts, "raci_marked": marked}, now)  # fmt: skip
        if marked or any(w.created or w.updated or w.removed for w in written.values()):
            after_snap = record.load(conn, subject.tenant_id)
            _check_written(old, after, after_snap)
            payload = GraphChanged(
                file_id=_str(file_id), counts={k: Counts(**v) for k, v in counts.items()},
                units=_touched(old.units, after.units, after_snap.units),
                positions=_touched(old.positions, after.positions, after_snap.positions),
                raci_marked=marked,
            )  # fmt: skip
            actor = Actor(type="user", id=str(subject.user_id))
            publish_event(conn, subject.tenant_id, GRAPH_CHANGED, payload,
                          aggregate=("org_graph", str(subject.tenant_id)), actor=actor,
                          now=now)  # fmt: skip
        return counts, marked

    # --- الكتابة عبر الواجهة (Q-248؛ DS-02.R001) ---

    def save_mandate(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """ينشئ اختصاصاً أو يحدّثه برمزه. ``org.manage`` على وحدته (والوحدة السابقة إن نُقل)."""
        code = str(body["code"])

        def plan(before: Snapshot) -> _Plan:
            parsed, issues = parse([_table("mandates", [body])])
            return _Plan(parsed, issues, (MANDATE_SAVED, code, {"code": code}))

        snap, counts, marked = self._write(conn, subject, ip, "mandate", lambda b: {
            _unit(b, body["unit_code"]), _field_of(b.mandates, code, "unit_id")}, plan)  # fmt: skip
        mandate = snap.mandates[code]
        return {"id": str(mandate.id), "code": code, "unit_id": str(mandate.fields["unit_id"]),
                "text_ar": mandate.fields["text_ar"], "counts": counts,
                "raci_marked": marked}  # fmt: skip

    def save_sop(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """ينشئ إجراءً أو يحدّثه برقمه. ``steps`` إن وُجدت تستبدل خطوات الإجراء: الغائبة تُحذف
        بمصفوفاتها وتوسَم بقية الخطوات (``step_removed``، Q-249)، ومصفوفة كل خطوة تُستبدل إن
        وُجدت. الفحص فحص الاستيراد نفسه، ومنه رفض RACI الناقص."""
        code, steps = str(body["code"]), body.get("steps")
        head = {k: body.get(k) for k in ("code", "title_ar", "unit_code", "owner_position_code")}

        def plan(before: Snapshot) -> _Plan:
            tables = [_table("sops", [head])]
            removed: frozenset[tuple[str, int]] = frozenset()
            if steps is not None:
                kept = {int(st["step_no"]) for st in steps}
                removed = frozenset(k for k in before.steps if k[0] == code and k[1] not in kept)
                tables.append(_table("steps", [{**st, "sop_code": code} for st in steps]))
                tables += _raci_table(code, steps)
            parsed, issues = parse(tables)
            return _Plan(parsed, issues, (SOP_SAVED, code, {"code": code}), removed)

        snap, counts, marked = self._write(conn, subject, ip, "sop", lambda b: {
            _unit(b, body["unit_code"]), _field_of(b.sops, code, "unit_id")}, plan)  # fmt: skip
        return {"sop": _sop_doc(snap, snap.sops[code].id), "counts": counts, "raci_marked": marked}

    def save_raci(
        self, conn: Connection, subject: Subject, sop_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """يستبدل مصفوفة RACI لكل خطوة مذكورة من الإجراء ``sop_id``، بفحص الاكتمال نفسه."""

        def plan(before: Snapshot) -> _Plan:
            row = _by_id(before.sops).get(sop_id)
            if row is None:
                raise OrgNotFound("لا إجراء بهذا المعرّف")
            parsed, issues = parse(_raci_table(row.code, body["steps"]))
            return _Plan(parsed, issues, (RACI_SAVED, str(sop_id), {"code": row.code}))

        snap, counts, marked = self._write(
            conn, subject, ip, "raci", lambda b: {_field(b.sops, sop_id, "unit_id")}, plan,
            str(sop_id))  # fmt: skip
        return {"sop": _sop_doc(snap, sop_id), "counts": counts, "raci_marked": marked}

    def _write(
        self, conn: Connection, subject: Subject, ip: str | None, operation: Operation,
        homes: Callable[[Snapshot], set[UUID | None]], plan: Callable[[Snapshot], _Plan],
        resource_id: str | None = None,
    ) -> tuple[Snapshot, dict[str, dict[str, int]], int]:  # fmt: skip
        """``_apply``، والرفض (منع، أو فحص، أو إجراء غير موجود) يُدقَّق بعد التراجع (Q-256)."""
        try:
            return self._apply(conn, subject, ip, homes, plan)
        except PermissionDenied as exc:
            state = exc.decision.license_state
            code = "forbidden" if state is None else f"license_{state}"
            self._write_rejected(conn, subject, ip, operation, resource_id, code, 0)
            raise
        except OrgWriteInvalid as exc:
            self._write_rejected(conn, subject, ip, operation, resource_id, "invalid_request",
                                 exc.total)  # fmt: skip
            raise
        except OrgNotFound:
            self._write_rejected(conn, subject, ip, operation, resource_id, "not_found", 0)
            raise

    def _apply(
        self, conn: Connection, subject: Subject, ip: str | None,
        homes: Callable[[Snapshot], set[UUID | None]], plan: Callable[[Snapshot], _Plan],
    ) -> tuple[Snapshot, dict[str, dict[str, int]], int]:  # fmt: skip
        """تحت قفل الاستيراد نفسه: ``org.manage`` على كل وحدة يمسها الطلب (مسارها لنطاق الإدارة؛
        وحدة غير موجودة لا تغطيها إلا منحة المستأجر)، ثم الفحص، ثم ``_commit`` بلا ملف."""
        tenant_id, now = subject.tenant_id, self._clock()
        with tenant_scope(conn, tenant_id):
            conn.execute(record.LOCK, (str(tenant_id),))
            before = record.load(conn, tenant_id)
            targets: set[UUID | None] = {u for u in homes(before) if u is not None}
            for unit in sorted(targets or {None}, key=str):
                path = _managed_path(before, unit)
                require(subject, "org.manage", Resource(RESOURCE, tenant_id, unit_path=path))
            step = plan(before)
            old, after, issues = _merged(before, step.parsed, step.issues, step.removed)
            if issues:
                raise OrgWriteInvalid(issues, self.settings.max_reported_errors)
            counts, marked = self._commit(conn, subject, ip, (before, old, after), step.parsed,
                                          now, None, step.audit, step.removed)  # fmt: skip
            return record.load(conn, tenant_id), counts, marked

    def _rejected(
        self, conn: Connection, subject: Subject, ip: str | None, code: str, total: int,
        digest: str,
    ) -> None:  # fmt: skip
        if not audit_wired(REJECTED_ACTION):
            return
        details = {"code": code, "errors": total, "sha256": digest}
        with tenant_scope(conn, subject.tenant_id):
            self._audit(conn, subject, ip, REJECTED_ACTION, None, details, self._clock(),
                        "failure")  # fmt: skip

    def _write_rejected(
        self, conn: Connection, subject: Subject, ip: str | None, operation: Operation,
        resource_id: str | None, code: str, total: int,
    ) -> None:  # fmt: skip
        """``org.write_rejected`` خلف العقد (Q-256): نوع العملية ورمز الرفض وعدد الأخطاء؛ لا رمز ولا
        نص من جسم الطلب (قد يحمل ما لا يُدقَّق)، والمورد معرّف الإجراء من المسار وحده."""
        if not audit_wired(WRITE_REJECTED):
            return
        details = {"operation": operation, "code": code, "errors": total}
        with tenant_scope(conn, subject.tenant_id):
            self._audit(conn, subject, ip, WRITE_REJECTED, resource_id, details, self._clock(),
                        "failure")  # fmt: skip

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str,
        resource_id: str | None, details: Mapping[str, object], now: datetime,
        outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        if not audit_wired(action):
            return
        actor = Actor(type="user", id=str(subject.user_id), ip=ip)
        append(conn, tenant_id=subject.tenant_id, actor=actor, action=action,
               resource_type=RESOURCE, resource_id=resource_id, details=details,
               outcome=outcome, now=now)  # fmt: skip

    # --- القراءة ---

    def _read(
        self, conn: Connection, subject: Subject, resource_id: UUID | None = None,
        unit_of: Callable[[Snapshot], UUID | None] | None = None,
    ) -> tuple[Snapshot, Resource]:  # fmt: skip
        """الرسم المحفوظ بعد ``org.read``، والمورد الذي قُرِّر عليه. ``unit_of`` وحدة المورد في الرسم،
        فمسارها حتى القطاع يُمرَّر للقرار: منحة نطاق الإدارة تغطي الوحدة وما تحتها (Q-180؛ T-102e).
        مورد بلا وحدة (الرسم كله، أو معرّف غير موجود) لا تغطيه إلا منحة المستأجر."""
        with tenant_scope(conn, subject.tenant_id):
            snap = record.load(conn, subject.tenant_id)
        unit = None if unit_of is None else unit_of(snap)
        resource = Resource(RESOURCE, subject.tenant_id, _str(resource_id),
                            unit_path=_path(snap, unit))  # fmt: skip
        require(subject, "org.read", resource)
        return snap, resource

    def graph(
        self, conn: Connection, subject: Subject, root: UUID | None = None,
        include_inactive: bool = False, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """الرسم كله، أو شجرة ``root`` (الوحدة وما تحتها، ووظائفها وأشخاصها، وعلاقاتها البينية).
        الوحدات غير النشطة ووظائفها خارجه ما لم يُطلب ``include_inactive`` (Q-237). أسماء الأشخاص
        ``***`` لمن لا يملك ``org.personal.read`` (Q-235)، وكشفها يُدقَّق خلف العقد.

        بلا تحقق من العقد لكل عنصر هنا (Q-273: كان أغلب زمن القراءة)؛ كل صف تُحقق منه عند كتابته
        (``_check_written``)."""
        snap, resource = self._read(conn, subject, root, lambda s: _known(s.units, root))
        units = [u for u in snap.units.values() if include_inactive or _active(u)]
        if root is not None:
            keep = _subtree(list(snap.units.values()), root)
            units = [u for u in units if u.id in keep]
        unit_ids = {u.id for u in units}
        positions = [p for p in snap.positions.values() if p.fields["unit_id"] in unit_ids]
        position_ids = {p.id for p in positions}
        people = [p for p in snap.people.values() if p.fields["position_id"] in position_ids
                  or (root is None and p.fields["position_id"] is None)]  # fmt: skip
        links = [{"from_unit_id": str(a), "kind": k, "to_unit_id": str(b)}
                 for a, k, b in sorted(snap.links, key=str)
                 if a in unit_ids and b in unit_ids]  # fmt: skip
        unmask = authorize(subject, PERSONAL_READ, resource).allowed
        docs = [snap.doc(p) for p in _sorted(people)]
        if unmask and docs and audit_wired(PERSONAL_READ_ACTION):
            with tenant_scope(conn, subject.tenant_id):
                self._audit(conn, subject, ip, PERSONAL_READ_ACTION, _str(root),
                            {"count": len(docs), "subtree": root is not None},
                            self._clock())  # fmt: skip
        return {
            "units": [snap.unit_doc(u, checked=False) for u in _sorted(units)],
            "positions": [snap.doc(p) for p in _sorted(positions)],
            "people": docs if unmask else [mask_personal(d) for d in docs],
            "links": links,
            "masked": not unmask,
        }

    def unit_names(self, conn: Connection, subject: Subject) -> list[dict[str, str]]:
        """أسماء الوحدات النشطة ليختار منها المستخدم (T-117): كلها لمن يقرأ الهيكل، ولمن منحته
        إدارة وحدته وما تحتها وحدها. لا يُعاد أصل الوحدة، فلا يظهر ما فوقها ولا ما بجانبها."""
        whole = authorize(subject, "org.read", Resource(RESOURCE, subject.tenant_id))
        with tenant_scope(conn, subject.tenant_id):
            if whole.allowed:
                return record.unit_names(conn)
            mine = reach(conn, subject, "org.read", RESOURCE)
            if not mine:
                raise PermissionDenied(whole)
            return record.unit_names(conn, mine)

    def unit_chain(self, conn: Connection, subject: Subject, unit_id: UUID) -> list[dict[str, Any]]:
        """الوحدة ثم آباؤها حتى القطاع."""
        snap, _ = self._read(conn, subject, unit_id, lambda s: _known(s.units, unit_id))
        rows = _chain(_by_id(snap.units), unit_id, "parent_id")
        return [snap.unit_doc(u) for u in rows]

    def reporting_chain(
        self, conn: Connection, subject: Subject, position_id: UUID
    ) -> list[dict[str, Any]]:
        """الوظيفة ثم من ترفع إليه حتى أعلى الخط."""
        snap, _ = self._read(conn, subject, position_id,
                             lambda s: _field(s.positions, position_id, "unit_id"))  # fmt: skip
        rows = _chain(_by_id(snap.positions), position_id, "reports_to_id")
        return [snap.doc(p, POSITION) for p in rows]

    # --- الاختصاصات و SOP و RACI (T-102e؛ DS-02.R001) ---

    def unit(self, conn: Connection, subject: Subject, unit_id: UUID) -> dict[str, Any]:
        """وثيقة ``organization-unit`` مع اختصاصاتها (``mandates``) وأرقام إجراءاتها
        (``sop_refs``)."""
        snap, _ = self._read(conn, subject, unit_id, lambda s: _known(s.units, unit_id))
        row = _by_id(snap.units).get(unit_id)
        if row is None:
            raise OrgNotFound("لا وحدة بهذا المعرّف")
        mandates = [
            {"code": m.code, "text_ar": m.fields["text_ar"]}
            for m in _sorted(list(snap.mandates.values()))
            if m.fields["unit_id"] == unit_id
        ]
        sops = [s.code for s in _sorted(list(snap.sops.values())) if s.fields["unit_id"] == unit_id]
        return snap.unit_doc(row, mandates, sops)  # fmt: skip

    def sops(
        self, conn: Connection, subject: Subject, unit_id: UUID | None = None,
        include_inactive: bool = False,
    ) -> list[dict[str, Any]]:  # fmt: skip
        """الإجراءات (أو إجراءات شجرة ``unit_id``)، ولكل إجراء عدد صفوف RACI التي تنتظر المراجعة.
        إجراءات الوحدات غير النشطة خارجها ما لم يُطلب ``include_inactive`` (Q-237)."""
        snap, _ = self._read(conn, subject, unit_id, lambda s: _known(s.units, unit_id))
        keep = None if unit_id is None else _subtree(list(snap.units.values()), unit_id)
        if not include_inactive:
            active = {u.id for u in snap.units.values() if _active(u)}
            keep = active if keep is None else keep & active
        flagged = _flagged(snap)
        return [{**snap.doc(s), "needs_review": flagged.get(s.id, 0)}
                for s in _sorted(list(snap.sops.values()))
                if keep is None or s.fields["unit_id"] in keep]  # fmt: skip

    def sop(self, conn: Connection, subject: Subject, sop_id: UUID) -> dict[str, Any]:
        """الإجراء بخطواته، ولكل خطوة ``task_class`` واختصاصها ومصفوفة RACI بعلامات المراجعة."""
        snap, _ = self._read(conn, subject, sop_id, lambda s: _field(s.sops, sop_id, "unit_id"))
        return _sop_doc(snap, sop_id)


def _sop_doc(snap: Snapshot, sop_id: UUID) -> dict[str, Any]:
    """شكل ``GET /org/sops/{id}`` (``organization-sop`` 1.0.0 المقترح)."""
    row = _by_id(snap.sops).get(sop_id)
    if row is None:
        raise OrgNotFound("لا إجراء بهذا المعرّف")
    mandate, position = snap.codes("mandates"), snap.codes("positions")
    steps = []
    for (_, number), st in sorted(snap.steps.items()):
        if st.fields["sop_id"] != sop_id:
            continue
        raci = [{"role": role, "position_id": str(p), "position_code": position[p],
                 "needs_review": r.needs_review, "review_reason": r.reason}
                for (step, role, p), r in sorted(snap.raci.items(), key=_raci_order(position))
                if step == st.id]  # fmt: skip
        steps.append({"id": str(st.id), "step_no": number, "title_ar": st.fields["title_ar"],
                      "mandate_code": mandate[st.fields["mandate_id"]],
                      "task_class": st.fields["task_class"], "raci": raci})  # fmt: skip
    return {**snap.doc(row), "steps": steps}


def _path(snap: Snapshot, unit: UUID | None) -> tuple[str, ...] | None:
    """وحدة المورد ثم آباؤها حتى القطاع، لقرار نطاق الإدارة؛ ``None`` لمورد بلا وحدة."""
    if unit is None:
        return None
    return tuple(str(u.id) for u in _chain(_by_id(snap.units), unit, "parent_id"))


def _managed_path(snap: Snapshot, unit: UUID | None) -> tuple[str, ...] | None:
    """مسار قرار ``org.manage``: وحداته النشطة وحدها، فمنحة الهيكل على وحدة صارت ``inactive`` لا
    تعدل شيئاً (Q-285 البند 2)، ومنحة على أصل نشط تبقى تغطي ما انحل تحته."""
    path = _path(snap, unit)
    units = _by_id(snap.units)
    return None if path is None else tuple(u for u in path if _active(units[UUID(u)]))


def _check_written(old: Graph, after: Graph, snap: Snapshot) -> None:
    """الوحدات والوظائف والأشخاص المُنشأة والمُحدَّثة تطابق عقودها كما حُفظت، قبل اعتماد المعاملة:
    مخالفة العقد تلغي الكتابة كلها، فلا تحتاج قراءة الرسم فحص كل عنصر (Q-273)."""
    for units in changed(old.units, after.units):
        for code in units:
            snap.unit_doc(snap.units[code])
    for positions in changed(old.positions, after.positions):
        for code in positions:
            snap.doc(snap.positions[code], POSITION)
    for people in changed(old.people, after.people):
        for code in people:
            snap.doc(snap.people[code], PERSON)


def _active(unit: Row) -> bool:
    return bool(unit.fields["status"] != "inactive")


@cache
def _personal_fields(contract: str) -> tuple[str, ...]:
    """حقول العقد الموسومة ``personal`` (غير التعدادية)، من العقد نفسه لا من قائمة في الكود."""
    props = load_schema(contract)["properties"]
    return tuple(name for name, prop in props.items()
                 if prop.get("x-sensitivity") == "personal" and "enum" not in prop)  # fmt: skip


def mask_personal(doc: Mapping[str, Any], contract: str = "person-profile") -> dict[str, Any]:
    """نسخة من الوثيقة بحقولها الشخصية ``MASK`` (نمط ``audit.read``، Q-235)؛ ``null`` يبقى."""
    out = dict(doc)
    for name in _personal_fields(contract):
        if out.get(name) is not None:
            out[name] = MASK
    return out


def _merged(
    before: Snapshot, parsed: Parsed, issues: list[Issue],
    removed: frozenset[tuple[str, int]] = frozenset(),
) -> tuple[Graph, Graph, list[Issue]]:  # fmt: skip
    """(الرسم المحفوظ، الرسم بعد الملف أو الطلب، الأخطاء): الهيكل ثم الاختصاصات و RACI، والفحص
    نفسه للاستيراد والكتابة (Q-248)."""
    old = before.graph()
    if issues:
        return old, old, issues
    structure, issues = merge(old, parsed)
    if issues:
        return old, structure, issues
    after, issues = merge_duties(old, structure, parsed)
    return old, drop_steps(after, removed), issues


def _touched(old: Mapping[str, Any], new: Mapping[str, Any], rows: Mapping[str, Row]) -> list[str]:
    """معرّفات المُنشأ والمُحدَّث بترتيب ثابت."""
    created, updated = changed(old, new)
    return sorted(str(rows[c].id) for c in created + updated)


def _by_id(rows: Mapping[Any, Row]) -> dict[UUID, Row]:
    return {r.id: r for r in rows.values()}


def _unit(snap: Snapshot, code: object) -> UUID | None:
    row = snap.units.get(str(code))
    return None if row is None else row.id


def _field_of(rows: Mapping[str, Row], code: str, name: str) -> UUID | None:
    row = rows.get(code)
    return None if row is None else row.fields[name]


def _known(rows: Mapping[Any, Row], node: UUID | None) -> UUID | None:
    """المعرّف إن كان عقدة محفوظة، وإلا ``None`` (مورد بلا وحدة)."""
    return node if node is not None and node in _by_id(rows) else None


def _field(rows: Mapping[Any, Row], node: UUID, name: str) -> UUID | None:
    row = _by_id(rows).get(node)
    return None if row is None else row.fields[name]


def _flagged(snap: Snapshot) -> dict[UUID, int]:
    """الإجراء ← عدد صفوف RACI المعلَّمة للمراجعة."""
    sop_of = {st.id: st.fields["sop_id"] for st in snap.steps.values()}
    found: dict[UUID, int] = {}
    for (step, _, _), review in snap.raci.items():
        if review.needs_review:
            found[sop_of[step]] = found.get(sop_of[step], 0) + 1
    return found


def _raci_order(position: Mapping[UUID, str]) -> Callable[[Any], tuple[int, str]]:
    return lambda item: ("RACI".index(item[0][1]), position[item[0][2]])


def _str(value: UUID | None) -> str | None:
    return None if value is None else str(value)


def _sorted(rows: list[Row]) -> list[Row]:
    return sorted(rows, key=lambda r: r.code)


def _subtree(units: list[Row], root: UUID) -> set[UUID]:
    children: dict[UUID, list[UUID]] = {}
    for u in units:
        if u.fields["parent_id"] is not None:
            children.setdefault(u.fields["parent_id"], []).append(u.id)
    if root not in {u.id for u in units}:
        raise OrgNotFound("لا وحدة بهذا المعرّف")
    keep, stack = set(), [root]
    while stack:
        node = stack.pop()
        keep.add(node)
        stack.extend(children.get(node, ()))
    return keep


def _chain(by_id: Mapping[UUID, Row], start: UUID, parent: str) -> list[Row]:
    if start not in by_id:
        raise OrgNotFound("لا عقدة بهذا المعرّف")
    chain: list[Row] = []
    node: UUID | None = start
    while node is not None and len(chain) <= len(by_id):  # الحد حارس ضد دورة لا تُفترض
        chain.append(by_id[node])
        node = by_id[node].fields[parent]
    return chain

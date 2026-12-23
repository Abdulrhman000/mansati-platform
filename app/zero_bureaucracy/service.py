"""خدمة خط الأساس لتصفير البيروقراطية (C25، T-201، T-200 ZB-1؛ DS-04.R002 إلى DS-04.R004).

**العلاقة بدليل الإجراء (organization.sops) [افتراض]:** الدليل هو المرجع لما يجب أن يُعمل (العنوان
والوحدة والخطوات واختصاصها و RACI)، والإجراء هنا طبقة قياس فوقه. الرقم واحد في السياقين: إن حمل
الهيكل دليلاً بالرقم فالإجراء مربوط به، وتُقرأ أسماؤه منه وقت القراءة، ولا يُقبل اسم أو وحدة أو خطوة
تخالفه (``held_by_sop`` و ``unknown_step``). وإجراء بلا دليل يُحصر هنا بعنوانه ووحدته، لأن الدليل
يلزمه اختصاص و RACI مكتمل، والحصر يسبقهما. وإن سُجل دليله لاحقاً رُبط به عند أول حفظ.

**النسخ:** ``save`` تستبدل محتوى المسودة، أو تفتح نسخة تالية بعد التجميد. لا يُنقل قياس قديم إلى
النسخة الجديدة ضمناً. ``freeze`` بإنسان لم يحرر المسودة، على ما قرأه بعينه (``content_sha256``)،
ويُرفض إن تغير الدليل بعد آخر حفظ. الناقص لا يمنع التجميد، ويبقى ظاهراً ومعدوداً في التدقيق.

**الصلاحيات** بوحدة الإجراء: ``zb.procedure.read`` و ``zb.procedure.manage`` و
``zb.baseline.freeze``.
**الحجب:** 409 ``contract_pending`` حتى يضم المعماري عقد ``procedure`` وأحداث التدقيق المقترحة.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from app.audit.api import Actor, append
from app.integration.api import FileImport, FileRejected, read_tables
from app.organization.api import SopOutline, reach, sop_outlines, unit_ids, unit_path, unit_status
from app.policy.api import PermissionDenied, Resource, Subject, authorize, require
from app.shared.config import Setting, load_defaults
from app.shared.contracts import list_contracts, load_schema
from app.shared.tenancy import Connection, tenant_scope
from app.zero_bureaucracy import document, record, sheets
from app.zero_bureaucracy.content import Draft, Issue, Step, code_of, parse
from app.zero_bureaucracy.estimates import EstimateSettings, Peer, resolve
from app.zero_bureaucracy.record import Procedure, Version
from app.zero_bureaucracy.view import (
    CONTRACT,
    identity,
    present,
    sop_digest,
    stale,
    stored,
    text_or_none,
    version_list,
)

RESOURCE = "zb_procedure"
READ, MANAGE, FREEZE = "zb.procedure.read", "zb.procedure.manage", "zb.baseline.freeze"
SAVED, FROZEN, REJECTED = "zb.procedure_saved", "zb.baseline_frozen", "zb.write_rejected"
Outcome = Literal["success", "failure"]


class ProcedureNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا إجراء أو لا نسخة بهذا المعرّف للمستأجر."""


class ZbConflict(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class ZbInvalid(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """الطلب أو الملف مرفوض كاملاً: أول الأخطاء بمواضعها، وعددها كلها."""

    def __init__(self, errors: list[dict[str, Any]], limit: int) -> None:
        self.total, self.errors = len(errors), errors[:limit]
        self.message = f"مرفوض ولم يُحفظ منه شيء: {self.total} خطأ"
        super().__init__(self.message)


@dataclass(frozen=True)
class ZbSettings:
    max_limit: int
    max_reported_errors: int
    estimate: EstimateSettings

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> ZbSettings:
        s = load_defaults() if settings is None else settings
        return cls(
            int(s["zero_bureaucracy.baseline.max_limit"].value),
            int(s["zero_bureaucracy.baseline.max_reported_errors"].value),
            EstimateSettings.from_defaults(s),
        )


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class _Context:
    """ما يلزم حفظ مجموعة إجراءات، مقروءاً مرة واحدة تحت القفل."""

    conn: Connection
    sops: dict[str, SopOutline]
    rows: dict[str, Procedure]
    versions: dict[UUID, list[Version]]
    units: dict[str, UUID]
    peers: dict[tuple[UUID, UUID | None], list[Peer]] = field(default_factory=dict)

    @classmethod
    def load(cls, conn: Connection, codes: list[str]) -> _Context:
        rows = record.procedures(conn, codes)
        found = record.versions(conn, [r.id for r in rows.values()])
        return cls(conn, sop_outlines(conn, codes), rows, found, unit_ids(conn))

    def homes(self, code: str | None, body: Mapping[str, Any]) -> set[UUID | None]:
        """وحدات يمسها الحفظ: وحدة الإجراء الآن، ووحدته بعده. ``None`` لوحدة غير معروفة."""
        sop, row = self.sops.get(code or ""), self.rows.get(code or "")
        after = sop.unit_id if sop is not None else self.units.get(str(body.get("unit_code")))
        now = {row.unit_id} if row is not None and row.unit_id is not None else set()
        return {after} | now

    def peers_of(self, unit: UUID, exclude: UUID | None) -> list[Peer]:
        key = (unit, exclude)
        if key not in self.peers:
            self.peers[key] = record.peers(self.conn, unit, exclude)
        return self.peers[key]


class BaselineService:
    def __init__(
        self, files: FileImport, settings: ZbSettings, clock: Callable[[], datetime] = _utcnow
    ) -> None:
        self.files, self.settings, self._clock = files, settings, clock

    # --- الحصر: نموذج أو ملف ---

    def save(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """ينشئ الإجراء أو يحدّث مسودته برقمه، ويفتح نسخة جديدة إن كان آخرها مجمّداً."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                code = code_of(body)
                ctx = _Context.load(conn, [] if code is None else [code])
                self._require_units(conn, subject, ctx.homes(code, body))
                _wired()
                draft, issues = self._check(ctx, body)
                if draft is None:
                    errors = [{"field": i.path, "code": i.code, "message": i.message}
                              for i in issues]  # fmt: skip
                    raise ZbInvalid(errors, self.settings.max_reported_errors)
                row, version = self._write(conn, subject, ip, ctx, draft, None)
                return self._document(conn, subject.tenant_id, row, version)
        except _REJECTIONS as exc:
            self._rejected(conn, subject, ip, "save", None, exc)
            raise

    def import_file(
        self, conn: Connection, subject: Subject, data: bytes, name: str, ip: str | None = None
    ) -> dict[str, Any]:
        """إجراءات ملف XLSX كلها أو لا شيء. الملف يُحفظ بالموصل نفسه (T-016) مرجعاً لمنشئها."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                self._holds_somewhere(conn, subject)
                _wired()
                entries, issues, ignored = sheets.read(read_tables(data, name, self.files.limits))
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                ctx = _Context.load(conn, [str(e.body["code"]) for e in entries])
                homes = {h for e in entries for h in ctx.homes(e.body["code"], e.body)}
                self._require_units(conn, subject, homes)
                drafts = []
                for entry in [] if issues else entries:  # سطر مرفوض لا يولّد أخطاء تابعة
                    draft, found = self._check(ctx, entry.body)
                    issues += [sheets.located(entry, i) for i in found]
                    if draft is not None:
                        drafts.append(draft)
                if issues:
                    order = [*dict.fromkeys(sheets.SHEETS.values())]
                    issues.sort(key=lambda i: (order.index(i.sheet) if i.sheet in order else -1,
                                               i.line))  # fmt: skip
                    raise ZbInvalid([i.as_dict() for i in issues],
                                    self.settings.max_reported_errors)  # fmt: skip
                system = Subject.for_system(subject.tenant_id, subject.license_state)
                kept = self.files.import_file(conn, system, data, name).file
                saved = []
                for draft in drafts:
                    row, version = self._write(conn, subject, ip, ctx, draft, kept.id)
                    saved.append({"id": str(row.id), "code": row.code, "version": version})
                return {"file_id": str(kept.id), "procedures": saved, "ignored_sheets": ignored}
        except (*_REJECTIONS, FileRejected) as exc:
            self._rejected(conn, subject, ip, "import", None, exc)
            raise

    def _check(self, ctx: _Context, body: Mapping[str, Any]) -> tuple[Draft | None, list[Issue]]:
        """الفحص الواحد للنموذج والملف: الشكل، ثم الدليل أو الوحدة، ثم التقديرات."""
        draft, issues = parse(body)
        if draft is None:
            return None, issues
        sop = ctx.sops.get(draft.code)
        draft, issues = _linked(draft, sop, ctx) if sop is not None else _alone(draft, ctx)
        if not issues:
            row = ctx.rows.get(draft.code)
            unit = sop.unit_id if sop is not None else ctx.units[str(draft.unit_code)]
            asks = any(f.method == "peer_median" for s in draft.steps for f in s.figures.values())
            peers = ctx.peers_of(unit, None if row is None else row.id) if asks else []
            draft, issues = resolve(draft, peers, self.settings.estimate)
        if not issues:
            return draft, []
        index = {st["step_no"]: i for i, st in enumerate(body.get("steps", []))}
        return None, [replace(i, path=_path(i.path, index)) for i in issues]

    def _write(
        self, conn: Connection, subject: Subject, ip: str | None, ctx: _Context, draft: Draft,
        file_id: UUID | None,
    ) -> tuple[Procedure, int]:  # fmt: skip
        sop, old, now = ctx.sops.get(draft.code), ctx.rows.get(draft.code), self._clock()
        unit = None if sop is not None else ctx.units[str(draft.unit_code)]
        row = record.save_procedure(
            conn, subject.tenant_id, subject.user_id, now, old, draft.code,
            None if sop is None else sop.id, draft.title_ar, unit,
        )  # fmt: skip
        history = ctx.versions.get(row.id)
        latest = history[-1] if history else None
        version = record.save_draft(conn, subject.tenant_id, subject.user_id, now, row.id, latest,
                                    draft, None if sop is None else sop_digest(sop),
                                    file_id)  # fmt: skip
        self._audit(conn, subject, ip, SAVED, row.id, {
            "code": row.code, "version": version, "linked_to_sop": sop is not None,
            "file_id": None if file_id is None else str(file_id), **_tally(draft.steps, draft),
        })  # fmt: skip
        return row, version

    # --- التجميد ---

    def freeze(
        self, conn: Connection, subject: Subject, procedure_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """يجمّد المسودة التي قرأها المجمِّد: ``version`` و ``content_sha256`` من القراءة نفسها."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                row, sop = _find(conn, procedure_id)
                history = record.versions(conn, [procedure_id]).get(procedure_id, [])
                latest = history[-1] if history else None
                mine = latest is not None and subject.user_id in latest.editors
                require(subject, FREEZE, _resource(conn, subject, row, sop),
                        {"submitted_by": subject.user_id} if mine else {})  # fmt: skip
                _wired()
                if row is None:
                    raise ProcedureNotFound("لا إجراء بهذا المعرّف")
                if latest is None or latest.frozen or body.get("version") != latest.version:
                    raise ZbConflict("not_the_draft", "هذه النسخة ليست المسودة الحالية للإجراء")
                if stale(latest, sop):
                    raise ZbConflict("sop_changed", "تغيّر دليل الإجراء بعد آخر حفظ؛ راجع المسودة "
                                     "واحفظها ثم جمّدها")  # fmt: skip
                draft = stored(conn, row, latest)
                if not draft.steps:
                    raise ZbConflict("no_steps", "لا تُجمّد نسخة بلا خطوات")
                title, unit, titles = identity(row, latest, sop)
                seal = document.digest(row.code, str(title), str(unit), text_or_none(row.sop_id),
                                       draft.steps, draft.volume, titles)  # fmt: skip
                if body.get("content_sha256") != seal:
                    raise ZbConflict("draft_changed", "تغيّرت المسودة بعد قراءتك؛ اقرأها ثم جمّدها")
                record.freeze(conn, latest.id, titles, str(title), unit, seal, subject.user_id,
                              self._clock())  # fmt: skip
                self._audit(conn, subject, ip, FROZEN, row.id, {
                    "code": row.code, "version": latest.version, "content_sha256": seal,
                    **_tally(draft.steps, draft),
                })  # fmt: skip
                return self._document(conn, subject.tenant_id, row, latest.version)
        except _REJECTIONS as exc:
            self._rejected(conn, subject, ip, "freeze", procedure_id, exc)
            raise

    # --- القراءة ---

    def procedures(
        self, conn: Connection, subject: Subject, limit: int | None = None, offset: int = 0
    ) -> dict[str, Any]:
        """إجراءات الجهة، أو إجراءات الوحدات التي تغطيها منح القارئ، برقمها وحالة آخر نسخها."""
        size, cap = self.settings.max_limit if limit is None else limit, self.settings.max_limit
        with tenant_scope(conn, subject.tenant_id):
            whole = authorize(subject, READ, Resource(RESOURCE, subject.tenant_id))
            mine = None if whole.allowed else reach(conn, subject, READ, RESOURCE)
            if mine is not None and not mine:
                raise PermissionDenied(whole)
            _wired()
            if not 1 <= size <= cap or offset < 0:
                error = {"field": "limit", "code": "invalid_page",
                         "message": f"حد الصفحة من 1 إلى {cap}، والإزاحة من صفر"}  # fmt: skip
                raise ZbInvalid([error], 1)
            rows = record.procedures(conn)
            sops = sop_outlines(conn, [r.code for r in rows.values() if r.sop_id], with_steps=False)
            found = []
            for code in sorted(rows):
                row, sop = rows[code], sops.get(code) if rows[code].sop_id else None
                unit = row.unit_id if sop is None else sop.unit_id
                if mine is None or str(unit) in mine:
                    title = row.title_ar if sop is None else sop.title_ar
                    doc = {"id": str(row.id), "code": code, "title_ar": title,
                           "unit_id": text_or_none(unit),
                           "sop_id": text_or_none(row.sop_id)}  # fmt: skip
                    found.append((row, doc))
            page = found[offset : offset + size]
            history = record.versions(conn, [row.id for row, _ in page])
            items = [{**doc, "versions": version_list(history[row.id])} for row, doc in page]
        return {"total": len(found), "limit": size, "offset": offset, "items": items}

    def procedure(
        self, conn: Connection, subject: Subject, procedure_id: UUID, version: int | None = None
    ) -> dict[str, Any]:
        """نسخة واحدة من الإجراء (الأخيرة افتراضياً) بأرقامها الموسومة وقائمة نسخه."""
        with tenant_scope(conn, subject.tenant_id):
            row, sop = _find(conn, procedure_id)
            require(subject, READ, _resource(conn, subject, row, sop))
            _wired()
            if row is None:
                raise ProcedureNotFound("لا إجراء بهذا المعرّف")
            return self._document(conn, subject.tenant_id, row, version)

    def _document(
        self, conn: Connection, tenant_id: UUID, row: Procedure, version: int | None
    ) -> dict[str, Any]:
        history = record.versions(conn, [row.id])[row.id]
        chosen = history[-1] if version is None else next(
            (v for v in history if v.version == version), None)  # fmt: skip
        if chosen is None:
            raise ProcedureNotFound("لا نسخة بهذا الرقم للإجراء")
        return {**present(conn, tenant_id, row, chosen), "versions": version_list(history)}

    # --- الصلاحية والتدقيق ---

    def _require_units(self, conn: Connection, subject: Subject, units: set[UUID | None]) -> None:
        for unit in sorted(units, key=str):
            path = None if unit is None else unit_path(conn, unit)
            require(subject, MANAGE, Resource(RESOURCE, subject.tenant_id, unit_path=path))

    def _holds_somewhere(self, conn: Connection, subject: Subject) -> None:
        """قبل قراءة الملف: للمستورد منحة على وحدة واحدة على الأقل. وحدات الملف تُفحص بعد قراءته."""
        whole = authorize(subject, MANAGE, Resource(RESOURCE, subject.tenant_id))
        if not whole.allowed and not reach(conn, subject, MANAGE, RESOURCE):
            raise PermissionDenied(whole)

    def _rejected(
        self, conn: Connection, subject: Subject, ip: str | None, operation: str,
        procedure_id: UUID | None, exc: Exception,
    ) -> None:  # fmt: skip
        """الرفض يُدقَّق بعد التراجع: العملية والرمز وعدد الأخطاء، بلا شيء من الطلب (نمط Q-256)."""
        code, errors = "not_found", 0
        if isinstance(exc, PermissionDenied):
            state = exc.decision.license_state
            code = "forbidden" if state is None else f"license_{state}"
        elif isinstance(exc, ZbInvalid):
            code, errors = "invalid_request", exc.total
        elif isinstance(exc, (ZbConflict, FileRejected)):
            code = exc.code
        with tenant_scope(conn, subject.tenant_id):
            self._audit(conn, subject, ip, REJECTED, procedure_id,
                        {"operation": operation, "code": code, "errors": errors},
                        "failure")  # fmt: skip

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str,
        procedure_id: UUID | None, details: Mapping[str, object], outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        if not _audited(action):
            return
        append(conn, tenant_id=subject.tenant_id, action=action, details=details, outcome=outcome,
               actor=Actor(type="user", id=str(subject.user_id), ip=ip), resource_type=RESOURCE,
               resource_id=text_or_none(procedure_id), now=self._clock())  # fmt: skip


_REJECTIONS = (PermissionDenied, ZbInvalid, ZbConflict, ProcedureNotFound)


def _linked(draft: Draft, sop: SopOutline, ctx: _Context) -> tuple[Draft, list[Issue]]:
    """إجراء له دليل: كل خطوات الدليل، ولا شيء يخالفه. تكرار ما فيه حرفياً مقبول ولا يُحفظ."""
    held = "محفوظ في دليل الإجراء بقيمة أخرى؛ عدّله في الهيكل المؤسسي"
    issues = []
    if draft.title_ar not in (None, sop.title_ar):
        issues.append(Issue("title_ar", "held_by_sop", f"العنوان {held}"))
    if draft.unit_code is not None and ctx.units.get(draft.unit_code) != sop.unit_id:
        issues.append(Issue("unit_code", "held_by_sop", f"الوحدة {held}"))
    titles, sent = {s.step_no: s.title_ar for s in sop.steps}, {s.step_no: s for s in draft.steps}
    for no, step in sent.items():
        if no not in titles:
            issues.append(Issue(f"step:{no}.step_no", "unknown_step",
                                "الخطوة ليست في دليل الإجراء؛ أضفها إليه أولاً"))  # fmt: skip
        elif step.title_ar not in (None, titles[no]):
            issues.append(Issue(f"step:{no}.title_ar", "held_by_sop", f"اسم الخطوة {held}"))
    steps = tuple(replace(sent.get(no, Step(no)), title_ar=None) for no in sorted(titles))
    return replace(draft, title_ar=None, unit_code=None, steps=steps), issues


def _alone(draft: Draft, ctx: _Context) -> tuple[Draft, list[Issue]]:
    """إجراء بلا دليل: عنوانه ووحدته النشطة وأسماء خطواته إلزامية."""
    issues = []
    if draft.title_ar is None:
        issues.append(Issue("title_ar", "required", "العنوان إلزامي لإجراء بلا دليل محفوظ"))
    unit = None if draft.unit_code is None else ctx.units.get(draft.unit_code)
    if draft.unit_code is None:
        issues.append(Issue("unit_code", "required", "رمز الوحدة إلزامي لإجراء بلا دليل محفوظ"))
    elif unit is None:
        issues.append(Issue("unit_code", "unknown_unit", "الوحدة غير موجودة في الهيكل"))
    elif unit_status(ctx.conn, unit) != "active":
        issues.append(Issue("unit_code", "inactive_unit", "الوحدة غير نشطة"))
    issues += [Issue(f"step:{s.step_no}.title_ar", "required", "اسم الخطوة إلزامي")
               for s in draft.steps if s.title_ar is None]  # fmt: skip
    return draft, issues


def _find(conn: Connection, procedure_id: UUID) -> tuple[Procedure | None, SopOutline | None]:
    row = record.procedure(conn, procedure_id)
    return row, None if row is None else sop_outlines(conn, [row.code]).get(row.code)


def _resource(
    conn: Connection, subject: Subject, row: Procedure | None, sop: SopOutline | None
) -> Resource:
    """بوحدة الإجراء الآن. إجراء غير موجود بلا وحدة، فمنحة الإدارة تلقى 403 لا 404."""
    unit = None if row is None else row.unit_id
    if row is not None and row.sop_id is not None and sop is not None:
        unit = sop.unit_id
    path = None if unit is None else unit_path(conn, unit)
    return Resource(RESOURCE, subject.tenant_id, text_or_none(None if row is None else row.id),
                    unit_path=path)  # fmt: skip


def _tally(steps: tuple[Step, ...], draft: Draft) -> dict[str, int]:
    """للتدقيق: الخطوات، وعدد الأرقام بأساسها. أعداد بلا نص ولا قيمة."""
    figures = [f for s in steps for f in s.figures.values()]
    figures += [] if draft.volume is None else [draft.volume]
    measured = sum(f.basis == "measured" for f in figures)
    return {"steps": len(steps), "measured": measured, "estimated": len(figures) - measured,
            "missing": 3 * len(steps) + 1 - len(figures)}  # fmt: skip


def _path(path: str, index: Mapping[int, int]) -> str:
    """``step:<رقم>`` ← موضع الخطوة في الطلب."""
    if not path.startswith("step:"):
        return path
    head, _, tail = path.removeprefix("step:").partition(".")
    return f"steps[{index[int(head)]}].{tail}"


def _audited(action: str) -> bool:
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def _wired() -> None:
    if CONTRACT not in list_contracts() or not all(map(_audited, (SAVED, FROZEN, REJECTED))):
        raise ZbConflict("contract_pending", "خط الأساس بانتظار ضم عقد الإجراء وأحداث تدقيقه")

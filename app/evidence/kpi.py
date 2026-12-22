"""سلاسل المؤشرات (C4، T-106؛ عقد ``kpi-series``؛ DS-07.R011).

- ``create_series`` (``evidence.submit`` على معيار البند): السلسلة ودليل من نوع ``kpi_series``
  يربطها بالبند ``draft``، فتمر بدورة الاعتماد نفسها؛ وخط الأساس إن وُجد بدليل مصدره.
- ``add_values`` و ``import_values`` (CSV أو XLSX عبر منفذ الموصلات، كله أو لا شيء، وأخطاء عربية
  بالسطر): قيم ما دام دليل السلسلة مسودة؛ بعد إرساله تُقفل (القاعدة ترفض أيضاً).
- **المصدر:** كل قيمة (وخط الأساس) ``source_evidence_item_id`` لدليل **ملف معتمد** غير مُحَل في
  المستأجر نفسه **وفي نطاق قراءة الفاعل** (لا يُربط ما لا يُرى). المصدر غير المعتمد لا يدخل.

- **المنهجية** (``kpi-series`` 1.1.0، Q-291 البند 2): المعادلة والمصدر إلزاميان فيها، والنطاق
  والعينة والوحدة المالكة ودورية القياس (``kpi-series`` 1.2.0) اختيارية، والوحدة من هيكل المستأجر
  نفسه. تُحفظ مع الإنشاء أو بعده (``set_methodology``، ``evidence.submit``) في أي حالة حية للسلسلة
  ما لم تُقفل فترتها: غيابها فجوة
  ``kpi_without_methodology``، والسلسلة المعتمدة قبل هذه الميزة لا سبيل آخر لتوثيقها. لا محو لها.

التدقيق ``kpi.updated`` (في العقد) بالعملية (``created`` أو ``values_added`` أو ``imported`` أو
``methodology_set``) والعدد أو الحقول.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID, uuid4

from app.evidence import record
from app.evidence.base import CREATED, KPI_UPDATED, guarded
from app.evidence.model import (
    FREQUENCIES,
    LOCKED,
    MAX_DESCRIPTION,
    MAX_TITLE,
    EvidenceConflict,
    EvidenceInvalid,
    day,
    decimal_text,
    period_bounds,
    text,
    uuid_of,
)
from app.evidence.record import Methodology, NewItem, Series
from app.evidence.service import Lifecycle, _current_node, upload_day
from app.integration.api import Table, read_tables
from app.organization.api import unit_path
from app.policy.api import Subject, require
from app.shared.tenancy import Connection

UNITS = ("percent", "count", "days", "hours", "currency", "score", "ratio")
DIRECTIONS = ("higher_is_better", "lower_is_better")
HEADERS = {
    "period": ("period", "الفترة"),
    "value": ("value", "القيمة"),
    "source_evidence_item_id": ("source_evidence_item_id", "الدليل"),
}


def _choice(value: object, field: str, allowed: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise EvidenceInvalid(f"invalid_{field}", f"الحقل {field} من: {'، '.join(allowed)}")
    return value


METHODOLOGY_FIELDS = ("formula_ar", "source_ar", "scope_ar", "sample_ar", "owner_unit_id")


def _fields() -> tuple[str, ...]:
    return (*METHODOLOGY_FIELDS, *(("frequency",) if record.holds_frequency() else ()))


MAX_FORMULA, MAX_METHOD_TEXT = 1000, 300


def _methodology(raw: object, required: bool = False) -> Methodology | None:
    if raw is None and not required:
        return None
    if not isinstance(raw, Mapping):
        raise EvidenceInvalid("invalid_methodology", "methodology كائن فيه المعادلة والمصدر")
    unknown = sorted(set(raw) - set(_fields()))
    if unknown:
        raise EvidenceInvalid(
            "invalid_methodology", f"حقول غير معروفة في methodology: {', '.join(unknown)}"
        )
    frequency = raw.get("frequency")
    if frequency is not None:
        _choice(frequency, "frequency", tuple(FREQUENCIES))
    return Methodology(
        text(raw.get("formula_ar"), "formula_ar", MAX_FORMULA) or "",
        text(raw.get("source_ar"), "source_ar", MAX_METHOD_TEXT) or "",
        text(raw.get("scope_ar"), "scope_ar", MAX_METHOD_TEXT, False),
        text(raw.get("sample_ar"), "sample_ar", MAX_METHOD_TEXT, False),
        uuid_of(raw.get("owner_unit_id"), "owner_unit_id"),
        frequency,
    )


def _check_owner(conn: Connection, m: Methodology | None) -> None:
    """الوحدة المالكة من هيكل المستأجر الحالي (RLS)؛ لا وحدة لمستأجر آخر."""
    if m is not None and m.owner_unit_id is not None and unit_path(conn, m.owner_unit_id) is None:
        raise EvidenceInvalid("invalid_owner_unit_id", "الوحدة المالكة غير موجودة في الهيكل")


def _value(raw: Mapping[str, Any]) -> tuple[str, str, UUID]:
    period = str(raw.get("period") or "")
    period_bounds(period)
    source = uuid_of(raw.get("source_evidence_item_id"), "source_evidence_item_id", True)
    assert source is not None  # noqa: S101
    return period, decimal_text(raw.get("value"), "value"), source


class Kpi(Lifecycle):
    def create_series(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        node_id = uuid_of(body.get("subcriterion_id"), "subcriterion_id", required=True)
        name = text(body.get("name_ar"), "name_ar", MAX_TITLE) or ""
        unit_kind = _choice(body.get("unit"), "unit", UNITS)
        direction = _choice(body.get("direction"), "direction", DIRECTIONS)
        target = None if body.get("target") is None else decimal_text(body["target"], "target")
        base = body.get("baseline")
        baseline = None if base is None else _value(base if isinstance(base, Mapping) else {})
        requirement = uuid_of(body.get("requirement_id"), "requirement_id")
        unit = uuid_of(body.get("unit_id"), "unit_id")
        description = text(body.get("description_ar"), "description_ar", MAX_DESCRIPTION, False)
        when = day(body.get("evidence_date"))
        methodology = _methodology(body.get("methodology"))
        now, tenant = self._clock(), subject.tenant_id
        with guarded(conn, tenant):
            node = _current_node(conn, node_id)  # type: ignore[arg-type]
            self._check_link(conn, node, requirement, unit)
            _check_owner(conn, methodology)
            require(
                subject, "evidence.submit", self._resource(conn, subject, node.criterion_key, unit)
            )
            if record.locked(conn, tenant, node.criterion_key, upload_day(conn, tenant, when, now)):
                raise LOCKED
            if baseline is not None:
                self._source(conn, subject, baseline[2])
            period, value, source = baseline or (None, None, None)
            series = Series(
                uuid4(), name, unit_kind, direction, target, period, value, source, methodology
            )
            record.insert_series(conn, tenant, series, subject.user_id, now)
            item = NewItem(
                uuid4(),
                "kpi_series",
                node.framework_id,
                node.id,
                node.criterion_key,
                requirement,
                unit,
                name,
                description,
                when,
                subject.user_id,
                now,
                kpi_series_id=series.id,
            )
            record.insert_item(conn, tenant, item)
            self._audit(
                conn,
                subject,
                ip,
                CREATED,
                item.id,
                {"criterion_key": node.criterion_key, "kind": "kpi_series"},
                now,
            )
            self._audit(
                conn,
                subject,
                ip,
                KPI_UPDATED,
                series.id,
                {"op": "created", "evidence_id": str(item.id)},
                now,
                resource_type="kpi_series",
            )
        return {
            "id": str(series.id),
            "evidence_id": str(item.id),
            "status": "draft",
            "criterion_key": node.criterion_key,
        }

    def add_values(
        self,
        conn: Connection,
        subject: Subject,
        series_id: UUID,
        body: object,
        ip: str | None = None,
    ) -> dict[str, Any]:
        raw = body.get("values") if isinstance(body, Mapping) else None
        if not isinstance(raw, list) or not raw:
            raise EvidenceInvalid("invalid_values", "values قائمة قيم غير فارغة")
        rows = [_value(v if isinstance(v, Mapping) else {}) for v in raw]
        return self._write(conn, subject, series_id, rows, "values_added", None, ip)

    def import_values(
        self,
        conn: Connection,
        subject: Subject,
        series_id: UUID,
        data: bytes,
        name: str,
        ip: str | None = None,
    ) -> dict[str, Any]:
        tables = read_tables(data, name, self.files.limits)
        rows = _parse(tables[0] if tables else Table("", ()), self.settings.max_reported_errors)
        return self._write(conn, subject, series_id, rows, "imported", (data, name), ip)

    def set_methodology(
        self,
        conn: Connection,
        subject: Subject,
        series_id: UUID,
        body: object,
        ip: str | None = None,
    ) -> dict[str, Any]:
        """يحفظ منهجية السلسلة كاملة بدل السابقة (``evidence.submit`` على دليلها)."""
        raw = body.get("methodology") if isinstance(body, Mapping) else None
        methodology = _methodology(raw, required=True)
        assert methodology is not None  # noqa: S101 - required
        now = self._clock()
        with guarded(conn, subject.tenant_id):
            it = record.series_item(conn, series_id, lock=True)
            require(subject, "evidence.submit", self._item_resource(conn, subject, it))
            if it.status == "rejected" or it.superseded_by is not None:
                raise EvidenceConflict("series_retired", "السلسلة مرفوضة أو حل محلها بديل")
            if record.item_locked(conn, subject.tenant_id, it):
                raise LOCKED
            _check_owner(conn, methodology)
            before = record.series(conn, series_id).methodology
            record.set_methodology(conn, series_id, methodology)
            new = methodology.document()
            old = {} if before is None else before.document()
            changed = [f for f in _fields() if old.get(f) != new[f]]
            if changed:
                details = {"op": "methodology_set", "fields": changed}
                self._audit(conn, subject, ip, KPI_UPDATED, series_id, details, now, "kpi_series")
        return {"id": str(series_id), "methodology": new, "changed": changed}

    def _write(
        self,
        conn: Connection,
        subject: Subject,
        series_id: UUID,
        rows: Sequence[tuple[str, str, UUID]],
        op: str,
        upload: tuple[bytes, str] | None,
        ip: str | None,
    ) -> dict[str, Any]:
        periods = [p for p, _, _ in rows]
        if len(set(periods)) != len(periods):
            raise EvidenceInvalid("duplicate_period", "فترة مكررة في القيم المرسلة")
        now = self._clock()
        with guarded(conn, subject.tenant_id):
            it = record.series_item(conn, series_id, lock=True)
            require(subject, "evidence.submit", self._item_resource(conn, subject, it))
            if it.status != "draft":
                raise EvidenceConflict("series_fixed", "قيم السلسلة تُقفل بإرسال دليلها")
            known = {p for _, p, _, _ in record.values(conn, [series_id])}
            if known & set(periods):
                raise EvidenceConflict("period_exists", "للفترة قيمة محفوظة؛ لا كتابة فوقها")
            for source in sorted({s for _, _, s in rows}):
                self._source(conn, subject, source)
            details: dict[str, object] = {"op": op, "count": len(rows)}
            if upload is not None:
                system = Subject.for_system(subject.tenant_id, subject.license_state)
                stored = self.files.import_file(conn, system, *upload).file
                details |= {"file_id": str(stored.id), "sha256": stored.sha256}
            record.insert_values(conn, subject.tenant_id, series_id, rows, subject.user_id, now)
            self._audit(
                conn, subject, ip, KPI_UPDATED, series_id, details, now, resource_type="kpi_series"
            )
        return {"id": str(series_id), "added": len(rows)}

    def _source(self, conn: Connection, subject: Subject, source: UUID) -> None:
        try:
            src = record.item(conn, source)
        except LookupError:
            raise EvidenceInvalid("invalid_source", "الدليل المصدر غير موجود في المستأجر") from None
        require(subject, "evidence.read", self._item_resource(conn, subject, src))
        if src.kind != "file" or not src.current:
            raise EvidenceInvalid("unapproved_source", "مصدر القيمة دليل ملف معتمد حالي فقط")


def _parse(table: Table, limit: int) -> list[tuple[str, str, UUID]]:
    if not table.rows:
        raise EvidenceInvalid("empty_table", "الملف بلا صفوف")
    header = [c.strip().lower() for c in table.rows[0]]
    where: dict[str, int] = {}
    for field, names in HEADERS.items():
        found = [i for i, h in enumerate(header) if h in names]
        if not found:
            raise EvidenceInvalid("missing_column", f"العمود {names[1]} ({names[0]}) غير موجود")
        where[field] = found[0]
    rows: list[tuple[str, str, UUID]] = []
    errors: list[dict[str, Any]] = []
    for line, cells in enumerate(table.rows[1:], start=2):
        if not any(c.strip() for c in cells):
            continue
        raw = {f: (cells[i].strip() if i < len(cells) else "") for f, i in where.items()}
        try:
            rows.append(_value(raw))
        except EvidenceInvalid as exc:
            errors.append({"line": line, "code": exc.code, "message": exc.message})
    if errors:
        raise EvidenceInvalid(
            "invalid_rows",
            f"رُفض الملف كاملاً ولم يُكتب منه شيء: {len(errors)} خطأ",
            errors[:limit],
            len(errors),
        )
    if not rows:
        raise EvidenceInvalid("empty_table", "الملف بلا قيم")
    return rows

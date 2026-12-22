"""خدمة مطابقة الحقائق بين الإدارات (C35، T-116؛ DS-02.R003، G-07).

``check`` تجمع الادعاءات من مصدرين وتقارنها (``facts.reconcile``)، ولا تكتب ولا تحسم:

1. **سلاسل المؤشرات** في سجل الأدلة: كل قيمة وخط أساس. الاسم نفسه للفترة نفسها حقيقة واحدة وإن
   اختلفت الإدارة أو المعيار. المسودة والمرسل يدخلان بحالتهما فيظهر التعارض قبل الاعتماد؛ والمرفوض
   وما حل محله بديل أو حُسم تعارضه لغيره لا يدخلون. وتعارض المعتمد يُحفظ ويُجمَّد ويُحسم في سجل الأدلة
   (``evidence/conflicts.py``)؛ وهذه المطابقة قراءة فقط.
2. **ادعاءات الطلب** من أدلة الملفات (عدد الموظفين، وتاريخ، واسم وحدة): قيمة ومعها معرّف دليلها.
   السجل لا يحمل محتوى الملف، فالقيمة يُدخلها قارئه.

**الأسماء:** مرادف الحقيقة في القاموس المؤسسي المعتمد (T-103، Q-292 البند 3) اسم لها نفسها، ويظهر
الاسم الأصلي في ``names_ar``. ما ليس في القاموس حقيقتان، ولا يُخمَّن مرادف.

**الصلاحية:** كل قراءة عبر واجهة سجل الأدلة العامة بفاعل الطلب، فنطاق ``evidence.read`` يسري كما هو؛
والنتيجة عما يراه الفاعل وحده (``scope: visible_to_actor``)، و ``nothing_checked`` ليست «لا تعارض».
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.evidence.api import EvidenceService
from app.organization.facts import (
    UNITS,
    Canonical,
    Claim,
    FactInvalid,
    Source,
    date_value,
    fold,
    number,
    period_key,
    reconcile,
    text_value,
)
from app.organization.knowledge_record import approved_synonyms
from app.policy.api import Subject
from app.shared.config import Setting, load_defaults
from app.shared.tenancy import Connection

KINDS = ("number", "date", "text")
FIELDS = {
    "fact_ar",
    "subject_ar",
    "period",
    "kind",
    "unit",
    "value",
    "source_evidence_item_id",
}
MAX_TEXT = 300


class ReconciliationInvalid(ValueError):
    """طلب مرفوض كله: ``code`` ثابت ورسالة عربية، و ``errors`` برقم الادعاء."""

    def __init__(self, code: str, message: str, errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.errors = code, message, errors or []


class LedgerChanged(Exception):  # noqa: N818 - يُعاد الطلب
    """تغيّر السجل أثناء قراءة صفحاته: لا نتيجة ناقصة، يُعاد الطلب."""


@dataclass(frozen=True)
class ReconciliationSettings:
    max_claims: int
    max_series: int

    def __post_init__(self) -> None:
        if min(self.max_claims, self.max_series) < 1:
            raise ValueError("إعدادات organization.reconciliation.* يجب أن تكون موجبة")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> ReconciliationSettings:
        s = load_defaults() if settings is None else settings
        return cls(
            int(s["organization.reconciliation.max_claims"].value),
            int(s["organization.reconciliation.max_series"].value),
        )


@dataclass(frozen=True)
class _Draft:
    """ادعاء من الطلب بعد فحصه وقبل قراءة دليله."""

    # الاسم، والموضوع، والفترة، والقيمة، والنص الأصلي
    fields: tuple[str, str | None, str | None, Canonical, str]
    evidence_id: UUID


class Reconciliation:
    def __init__(self, ledger: EvidenceService, settings: ReconciliationSettings) -> None:
        self.ledger, self.settings = ledger, settings

    def check(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        drafts = self._parse(body)
        claims = [
            *self._from_files(conn, subject, drafts, ip),
            *self._from_series(conn, subject, ip),
        ]
        out = reconcile(claims, approved_synonyms(conn, subject.tenant_id))
        status = "none_found" if claims else "nothing_checked"
        return {
            "status": "conflicts" if out["conflicts"] else status,
            "scope": "visible_to_actor",
            "claims": len(claims),
            **out,
        }

    # --- ادعاءات الطلب ---

    def _parse(self, body: Mapping[str, Any]) -> list[_Draft]:
        raw = body.get("claims", [])
        if not isinstance(raw, list) or set(body) - {"claims"}:
            raise ReconciliationInvalid("invalid_claims", "الطلب claims وحدها، قائمة ادعاءات")
        if len(raw) > self.settings.max_claims:
            raise ReconciliationInvalid(
                "too_many_claims", f"الادعاءات أكثر من الحد ({self.settings.max_claims})"
            )
        drafts, errors = [], []
        for i, entry in enumerate(raw, start=1):
            try:
                drafts.append(_draft(entry))
            except FactInvalid as exc:
                errors.append({"claim": i, "code": exc.code, "message": exc.message})
        if errors:
            raise ReconciliationInvalid("invalid_claims", "رُفض الطلب كاملاً: ادعاءات خطأ", errors)
        return drafts

    def _from_files(
        self, conn: Connection, subject: Subject, drafts: list[_Draft], ip: str | None
    ) -> list[Claim]:
        ids = dict.fromkeys(d.evidence_id for d in drafts)
        entries = {i: self.ledger.get(conn, subject, i, ip) for i in ids}
        errors = [
            {
                "claim": n,
                "code": "invalid_source",
                "message": "مصدر الادعاء دليل ملف غير مرفوض ولم يحل محله بديل",
            }
            for n, d in enumerate(drafts, start=1)
            if entries[d.evidence_id]["evidence"]["kind"] != "file"
            or _retired(entries[d.evidence_id])
        ]
        if errors:
            raise ReconciliationInvalid("invalid_claims", "رُفض الطلب كاملاً: مصادر خطأ", errors)
        return [Claim(*d.fields, _source(entries[d.evidence_id], "claim")) for d in drafts]

    # --- سلاسل المؤشرات ---

    def _from_series(self, conn: Connection, subject: Subject, ip: str | None) -> Iterator[Claim]:
        entries = [
            e
            for e in self._entries(conn, subject, ip)
            if e["evidence"]["kind"] == "kpi_series" and not _retired(e)
        ]
        if len(entries) > self.settings.max_series:
            raise ReconciliationInvalid(
                "too_many_series", f"سلاسل المؤشرات أكثر من الحد ({self.settings.max_series})"
            )
        docs = self.ledger.series_batch(
            conn, subject, [UUID(e["evidence"]["kpi_series_id"]) for e in entries]
        )
        for entry in entries:
            series_id = entry["evidence"]["kpi_series_id"]
            doc = docs[series_id]["series"]
            points = [("kpi_value", v) for v in doc["values"]]
            if doc["baseline"] is not None:
                points.append(("kpi_baseline", doc["baseline"]))
            for origin, p in points:
                yield Claim(
                    fact=doc["name_ar"],
                    subject=None,
                    period=p["period"],
                    value=number(p["value"], doc["unit"]),
                    raw=p["value"],
                    source=_source(entry, origin, series_id, p["source_evidence_item_id"]),
                )

    def _entries(self, conn: Connection, subject: Subject, ip: str | None) -> list[dict[str, Any]]:
        size = self.ledger.settings.max_limit
        found: dict[str, dict[str, Any]] = {}
        offset = 0
        while True:
            page = self.ledger.list_items(conn, subject, {}, size, offset, ip)
            found |= {e["evidence"]["id"]: e for e in page["items"]}
            offset += size
            if offset >= page["total"]:
                break
        if len(found) != page["total"]:
            raise LedgerChanged("تغيّر سجل الأدلة أثناء المطابقة؛ أعد الطلب")
        return list(found.values())


def _retired(entry: Mapping[str, Any]) -> bool:
    doc = entry["evidence"]
    retired = doc["status"] == "rejected" or doc["superseded_by"] is not None
    return retired or bool(entry["not_adopted"])  # حُسم تعارضه لغيره (T-116-cont)


def _source(
    entry: Mapping[str, Any], origin: str, series: str | None = None, cited: str | None = None
) -> Source:
    doc = entry["evidence"]
    return Source(
        evidence_item_id=doc["id"],
        origin=origin,
        status=doc["status"],
        counted=entry["counted"],
        evidence_date=doc["evidence_date"],
        criterion_key=entry["criterion_key"],
        unit_id=doc["unit_id"],
        kpi_series_id=series,
        cited_evidence_id=cited,
    )


def _text(entry: Mapping[str, Any], field: str) -> str:
    value = entry.get(field)
    if not isinstance(value, str) or not fold(value) or len(value) > MAX_TEXT:
        raise FactInvalid(f"invalid_{field}", f"الحقل {field} نص من 1 إلى {MAX_TEXT} حرف")
    return value.strip()


def _draft(entry: object) -> _Draft:
    if not isinstance(entry, Mapping) or set(entry) - FIELDS:
        raise FactInvalid("invalid_claim", f"حقول الادعاء: {'، '.join(sorted(FIELDS))}")
    fact = _text(entry, "fact_ar")
    subject = None if entry.get("subject_ar") is None else _text(entry, "subject_ar")
    raw = _text(entry, "value")
    kind, unit, period = entry.get("kind"), entry.get("unit"), None
    if kind not in KINDS:
        raise FactInvalid("invalid_kind", f"الحقل kind من: {'، '.join(KINDS)}")
    if kind == "number":
        if unit is not None and unit not in UNITS:
            raise FactInvalid("invalid_unit", f"الحقل unit من: {'، '.join(UNITS)}")
        period, value = period_key(_text(entry, "period")), number(raw, unit)
    elif unit is not None or entry.get("period") is not None:
        raise FactInvalid(
            "invalid_claim", "الفترة والوحدة للأرقام وحدها؛ ما يميز التاريخ أو الاسم في subject_ar"
        )
    else:
        value = date_value(raw) if kind == "date" else text_value(raw)
    try:
        evidence_id = UUID(_text(entry, "source_evidence_item_id"))
    except ValueError:  # ومنها FactInvalid
        raise FactInvalid("invalid_source", "كل ادعاء يحمل معرّف دليله") from None
    return _Draft((fact, subject, period, value, raw), evidence_id)

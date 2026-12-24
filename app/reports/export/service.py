"""خدمة التصدير (C8، T-113؛ DS-10.R019، DS-10.R021، DS-12.R006، A1).

ثلاثة ملفات على آخر نسخة منشورة من إطار، ضمن نطاق مُصدِّرها:

- ``drafts`` (DOCX): المسودات المعتمدة بملحق أدلتها. مسودة واحدة مخالفة ترفض الملف كله بقائمة
  المخالف (Q-295): غير معتمدة، أو مبطلة، أو تغيّر دليلها أو إطارها، أو على تعارض، أو
  فيها رقم بلا دليل.
- ``gaps`` (XLSX): آخر تشغيل لمحرك الفجوات وأدلته المحتسبة، بمجاميع بمعادلات. تشغيل قديم يُرفض.
- ``audit_report`` (DOCX): ملاحظات تدقيق على إطار أيزو كما كتبها المدقق في الطلب (لا سجل لها
  بعد) [افتراض]؛ بلا درجة ولا نسبة ولا وزن (Q-308).

الصلاحية ``export.create`` ومعها صلاحية قراءة كل مصدر. والملف لا يُحفظ [افتراض]: يُسلَّم في الاستجابة،
ويُسجَّل ``export.generated`` ببصمته وأعداده بلا محتوى. قبل ضم الإجراء إلى العقد: 409
``contract_pending``. والفاحص (``check``) يقرأ الملف الناتج نفسه قبل تسليمه.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol
from uuid import UUID

from app.audit.api import Actor, append
from app.drafting.api import (
    MARKER,
    EvidenceLookup,
    MarketNotSet,
    TenantMarkets,
    find_numbers,
    run_gates,
)
from app.evidence.api import EvidenceNotFound, EvidenceService
from app.framework.api import (
    ClauseConflict,
    FrameworkNotFound,
    NodeRef,
    Registry,
    cite,
    clause_statuses,
    effective_registry,
    governing,
    published,
    version_name,
)
from app.gap_engine.api import GapConflict, GapNotFound, GapService, confirmed_places
from app.identity.api import local_day, profile
from app.policy.api import PermissionDenied, Resource, Subject, authorize, require
from app.reports.export import content, docx, xlsx
from app.reports.export.check import FileCheck
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

ACTION = "export.create"
AUDIT = "export.generated"
MAX_FINDINGS = 300
MAX_DRAFTS = 300
_PERCENT_WORDS = re.compile(r"(?:ب|في )(?:المئة|المائة)")
_PDF_AR = (
    "تصدير PDF غير متاح في هذا الإصدار: يحتاج محول مستندات لم يُعتمد بعد. صدّر الملف بصيغته "
    "الأصلية ({format}) واحفظه PDF من برنامجك."
)


class ExportRefused(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """رفض بسببه وبالبنود المخالفة: لا ملف ناقص ولا حذف صامت."""

    def __init__(self, code: str, message: str, items: Sequence[Mapping[str, Any]] = ()) -> None:
        super().__init__(message)
        self.code, self.message, self.items = code, message, list(items)


class ExportInvalid(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class ExportNotFound(LookupError):
    pass


class DraftSource(Protocol):
    """``app.drafting.service.DraftingService.export_sections``."""

    def export_sections(
        self, conn: Connection, subject: Subject, framework_id: UUID,
        draft_ids: Collection[UUID] | None = None,
    ) -> list[dict[str, Any]]: ...  # fmt: skip


@dataclass(frozen=True)
class Ports:
    drafts: DraftSource
    evidence: EvidenceService
    gaps: GapService
    lookup: EvidenceLookup
    markets: TenantMarkets


@dataclass(frozen=True)
class ExportFile:
    name: str
    media_type: str
    data: bytes
    sha256: str
    classification: str = "confidential"


@dataclass(frozen=True)
class Scope:
    nodes: list[NodeRef]
    partial: bool
    header: content.Header
    registry: Registry


def only_format(asked: str, only: str) -> None:
    if asked == "pdf":
        raise ExportInvalid("pdf_unavailable", _PDF_AR.format(format=only.upper()))
    if asked != only:
        raise ExportInvalid("format_not_supported", f"صيغة هذا الملف {only.upper()} وحدها")


class ExportService:
    def __init__(
        self, ports: Ports, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._ports, self._clock = ports, clock

    # --- الملفات ---

    def drafts(
        self, conn: Connection, subject: Subject, framework_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> ExportFile:  # fmt: skip
        self._ports.evidence.ensure_conflicts(conn, subject.tenant_id)
        with tenant_scope(conn, subject.tenant_id):
            scope = self.scope(conn, subject, framework_id, "المسودات المعتمدة")
            only_format(body["format"], "docx")
            sections = self.approved_sections(conn, subject, framework_id, body.get("draft_ids"))
            annex = self.annex(conn, subject, cited_in(sections), ip)
            data, known = content.drafts(scope.header, scope.nodes, sections, annex)
            counts = {"drafts": len(sections), "evidence": len(annex)}
            return self._finish(conn, subject, framework_id, scope, "drafts", data, known, counts,
                                ip)  # fmt: skip

    def approved_sections(
        self, conn: Connection, subject: Subject, framework_id: UUID,
        ids: Sequence[UUID] | None, document_type: str | None = None,
    ) -> list[dict[str, Any]]:  # fmt: skip
        """ما اعتمده إنسان ويصلح للتصدير الآن، بيوم اعتماده. مسودة واحدة مخالفة، أو كُتبت لنوع مستند
        غير ``document_type``، ترفض الكل بقائمة المخالف (Q-295)."""
        sections = self._ports.drafts.export_sections(conn, subject, framework_id, ids)
        for s in sections:
            require(subject, ACTION, self._resource(subject, s["criterion_key"]))
        if not sections:
            raise ExportRefused("no_drafts", "لا مسودة على هذه النسخة من الإطار في نطاقك")
        codes = [s["node_code"] for s in sections]
        wrong = [
            {"draft_id": s["draft_id"], "node_code": s["node_code"], "code": code,
             "message_ar": message}
            for s in sections for code, message in s["problems"]
        ]  # fmt: skip
        wrong += [{"draft_id": s["draft_id"], "node_code": s["node_code"],
                   "code": "duplicate_node", "message_ar": "أكثر من مسودة للبند نفسه"}
                  for s in sections if codes.count(s["node_code"]) > 1]  # fmt: skip
        wrong += [{"draft_id": s["draft_id"], "node_code": s["node_code"],
                   "code": "other_document_type", "message_ar": "المسودة كُتبت لنوع مستند آخر"}
                  for s in sections if document_type not in (None, s["document_type"])]  # fmt: skip
        if wrong:
            raise ExportRefused(
                "drafts_not_exportable", "لا يُصدَّر الملف وفيه مسودة لا تصلح للتصدير", wrong
            )
        return [{**s, "approved_on": local_day(conn, subject.tenant_id, s["reviewed_at"])}
                for s in sections]  # fmt: skip

    def gaps(
        self, conn: Connection, subject: Subject, framework_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> ExportFile:  # fmt: skip
        evidence = self._ports.evidence
        evidence.ensure_conflicts(conn, subject.tenant_id)
        with tenant_scope(conn, subject.tenant_id):
            scope = self.scope(conn, subject, framework_id, "الفجوات والتغطية والأدلة")
            only_format(body["format"], "xlsx")
            try:
                view = self._ports.gaps.latest(conn, subject, framework_id)
            except GapNotFound as exc:
                raise ExportNotFound(str(exc)) from exc
            except GapConflict as exc:
                raise ExportRefused(exc.code, exc.message) from exc
            if view["stale"] or (view["suspension"] or {}).get("outdated"):
                raise ExportRefused(
                    "gap_run_outdated",
                    "تغيّر ما حُسبت به الفجوات (الإطار أو اختصاص الجهة أو الأدلة أو منهجية مؤشر أو"
                    " ربط ممارسة) بعد آخر حساب لها؛ أعد الحساب ثم صدّر",
                )
            keys = {n.criterion_key for n in scope.nodes}
            items = [i for i in self.counted(conn, subject, framework_id, ip)
                     if i["criterion_key"] in keys]  # fmt: skip
            series = {UUID(i["evidence"]["kpi_series_id"]): i["evidence"]["id"] for i in items
                      if i["evidence"]["kpi_series_id"]}  # fmt: skip
            read = evidence.series_batch(conn, subject, list(series)) if series else {}
            sources = {series[UUID(s)]: _sources(r["series"]) for s, r in read.items()}
            weights = {
                n.code: cite(n.weight_source.reference_id, n.weight_source.page,
                             n.weight_source.edition, registry=scope.registry)
                for n in scope.nodes if n.weight_source is not None
            }  # fmt: skip
            places = [g for g in confirmed_places(view)
                      if g["criterion_key"] in keys or not scope.partial]  # fmt: skip
            view = _within(view, {n.code for n in scope.nodes})
            try:
                data, known = content.gaps(scope.header, scope.nodes, view, places, items, sources,
                                           weights)  # fmt: skip
            except xlsx.CellTooLong as exc:
                raise ExportRefused("cell_too_long", "نص أطول من سعة خلية الجدول، ولا يُقص",
                                    [{"text": str(exc)}]) from exc  # fmt: skip
            counts = {"gaps": len(places), "evidence": len(items)}
            return self._finish(conn, subject, framework_id, scope, "gaps", data, known, counts,
                                ip)  # fmt: skip

    def audit_report(
        self, conn: Connection, subject: Subject, framework_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> ExportFile:  # fmt: skip
        self._ports.evidence.ensure_conflicts(conn, subject.tenant_id)
        with tenant_scope(conn, subject.tenant_id):
            scope = self.scope(conn, subject, framework_id, "تقرير تدقيق")
            only_format(body["format"], "docx")
            try:
                clauses = clause_statuses(conn, subject, framework_id)["clauses"]
            except ClauseConflict as exc:
                raise ExportRefused(exc.code, "تقرير التدقيق لمعايير أيزو وحدها") from exc
            codes = {n.code for n in scope.nodes}
            clauses = [c for c in clauses if c["code"] in codes]
            findings = [_finding(f, codes, body["report_date"]) for f in body["findings"]]
            self._gated(subject.tenant_id, findings)
            cited = [i for f in findings for i in f["evidence_item_ids"]]
            annex = self.annex(conn, subject, cited, ip, framework=scope.nodes[0].framework_code)
            data, known = content.audit_report(scope.header, clauses, findings,
                                               body["report_date"].isoformat(), annex)  # fmt: skip
            counts = {"findings": len(findings), "evidence": len(annex)}
            counts |= {f"findings_{c.lower()}": sum(f["category"] == c for f in findings)
                       for c in ("A", "B", "C")}  # fmt: skip
            return self._finish(conn, subject, framework_id, scope, "audit_report", data, known,
                                counts, ip)  # fmt: skip

    # --- مشترك ---

    @staticmethod
    def _resource(subject: Subject, key: str | None = None) -> Resource:
        return Resource("export", subject.tenant_id, criterion_id=key)

    def scope(self, conn: Connection, subject: Subject, framework_id: UUID, title: str) -> Scope:
        """بنود النسخة المنشورة في نطاق المُصدِّر؛ المنع قبل كشف وجود الإطار، ثم العقد."""
        whole = authorize(subject, ACTION, self._resource(subject))
        try:
            nodes = published(conn, framework_id)
        except FrameworkNotFound as exc:
            if not whole.allowed:
                raise PermissionDenied(whole) from exc
            raise ExportNotFound(str(exc)) from exc
        if not whole.allowed:
            keys = {k for k in {n.criterion_key for n in nodes}
                    if authorize(subject, ACTION, self._resource(subject, k)).allowed}  # fmt: skip
            nodes = [n for n in nodes if n.criterion_key in keys]
            if not nodes:
                raise PermissionDenied(whole)
        for key in sorted({n.criterion_key for n in nodes}):
            require(subject, "framework.read",
                    Resource("framework", subject.tenant_id, str(framework_id),
                             criterion_id=key))  # fmt: skip
        if AUDIT not in load_schema("audit-event")["properties"]["action"]["enum"]:
            raise ExportRefused("contract_pending", "التصدير بانتظار اعتماد حدث التدقيق")
        registry = effective_registry(conn)
        tenant = profile(conn, subject.tenant_id)
        first = nodes[0]
        header = content.Header(
            title=title, tenant=tenant.name, framework=version_name(conn, first.version_id),
            code=first.framework_code, version_no=first.version_no, partial=not whole.allowed,
            digits=tenant.digits,
            references=[cite(i, registry=registry) for i in sorted(governing(conn, framework_id))],
        )  # fmt: skip
        return Scope(nodes, not whole.allowed, header, registry)

    def counted(
        self, conn: Connection, subject: Subject, framework_id: UUID, ip: str | None = None
    ) -> list[dict[str, Any]]:
        """أدلة الإطار المحتسبة الآن في نطاق القارئ. ``conn`` داخل ``tenant_scope``."""
        evidence = self._ports.evidence
        size = evidence.settings.max_limit
        out: list[dict[str, Any]] = []
        while True:
            page = evidence.list_items(
                conn,
                subject,
                {"framework_id": str(framework_id), "counted": "1"},
                size,
                len(out),
                ip,
            )
            out += page["items"]
            if len(out) >= page["total"] or not page["items"]:
                return out  # fmt: skip

    def annex(
        self, conn: Connection, subject: Subject, cited: Sequence[str], ip: str | None,
        framework: str | None = None,
    ) -> dict[str, content.Annexed]:  # fmt: skip
        """الأدلة المذكورة بترتيب ورودها، وبعد كل مؤشر أدلة الملفات التي جاءت منها قيمه."""
        out: dict[str, content.Annexed] = {}
        wrong = []
        queue = list(dict.fromkeys(cited))
        while queue:
            item = queue.pop(0)
            if item in out:
                continue
            try:
                got = self._ports.evidence.get(conn, subject, UUID(item), ip)
            except (EvidenceNotFound, ValueError):
                wrong.append({"evidence_item_id": item, "code": "evidence_not_found",
                              "message_ar": "لا دليل بهذا المعرّف"})  # fmt: skip
                continue
            if framework is not None and not got["criterion_key"].startswith(f"{framework}:"):
                wrong.append({"evidence_item_id": item, "code": "other_framework",
                              "message_ar": "الدليل على إطار آخر"})  # fmt: skip
            elif not got["counted"]:
                code = "unresolved_conflict" if got["disputed"] else "evidence_not_approved"
                wrong.append({"evidence_item_id": item, "code": code,
                              "message_ar": "الدليل غير معتمد أو لا يُحتسب الآن"})  # fmt: skip
            doc = got["evidence"]
            sources = _sources(got["kpi_series"]) if got["kpi_series"] else []
            out[item] = content.Annexed(item, doc["title_ar"], doc["evidence_date"] or "",
                                        doc["file"]["sha256"] if doc["file"] else None,
                                        tuple(sources))  # fmt: skip
            queue = sources + queue
        if wrong:
            raise ExportRefused("evidence_not_usable", "في الملف دليل لا يصلح للإسناد", wrong)
        return out

    def _gated(self, tenant_id: UUID, findings: Sequence[Mapping[str, Any]]) -> None:
        """نص المدقق يمر بالبوابة والمدقق الرقمي كأي نص، ولا نسبة فيه (Q-308)."""
        wrong: list[dict[str, Any]] = []
        for finding in findings:
            for name in content.FINDING_TEXTS:
                text, at = finding[name], {"clause_code": finding["clause_code"], "field": name}
                if _PERCENT_WORDS.search(text) or any(
                    t.kind == "percent" for t in find_numbers(text)
                ):
                    wrong.append({**at, "code": "percentage_in_report",
                                  "message_ar": "لا نسبة في تقرير التدقيق"})  # fmt: skip
                try:
                    outcome = run_gates(tenant_id, text, self._ports.lookup, self._ports.markets)
                except MarketNotSet as exc:
                    raise ExportRefused("market_not_set", str(exc)) from exc
                wrong += [{**at, "code": g["rule_id"], "message_ar": g["message_ar"]}
                          for g in outcome.gate_findings() if g["severity"] == "block"]  # fmt: skip
        if wrong:
            raise ExportRefused("findings_not_exportable", "في نص الملاحظات ما يمنع التصدير", wrong)

    def _finish(
        self, conn: Connection, subject: Subject, framework_id: UUID, scope: Scope, kind: str,
        data: bytes, known: Collection[str], counts: Mapping[str, int], ip: str | None,
    ) -> ExportFile:  # fmt: skip
        """يفحص الملف الناتج (A1)، ثم يسجل بصمته وأعداده بلا محتوى."""
        check = FileCheck(subject.tenant_id, self._ports.lookup, known)
        extension = "xlsx" if kind == "gaps" else "docx"
        problems = check.xlsx(data) if extension == "xlsx" else check.docx(data)
        if problems:
            raise ExportRefused("file_check_failed", "في الملف الناتج رقم أو دليل لا يصح إسناده",
                                [p.as_dict() for p in problems])  # fmt: skip
        sha = hashlib.sha256(data).hexdigest()
        header = scope.header
        details = {"kind": kind, "format": extension, "version_no": header.version_no,
                   "partial": header.partial, "sha256": sha, "size_bytes": len(data),
                   "classification": "confidential", "counts": dict(counts)}  # fmt: skip
        append(conn, tenant_id=subject.tenant_id,
               actor=Actor(type="user", id=str(subject.user_id), ip=ip), action=AUDIT,
               resource_type="framework", resource_id=str(framework_id), details=details,
               now=self._clock())  # fmt: skip
        code = re.sub(r"[^A-Za-z0-9.-]+", "-", header.code)
        name = f"mansati-{kind.replace('_', '-')}-{code}-v{header.version_no}.{extension}"
        media = xlsx.MEDIA_TYPE if extension == "xlsx" else docx.MEDIA_TYPE
        return ExportFile(name, media, data, sha)


def cited_in(sections: Sequence[Mapping[str, Any]]) -> list[str]:
    """أدلة المسودات كما وردت: وسوم نصها، ثم أدلة ادعاءاتها."""
    return [i for s in sections for i in (
        *(m[2] for m in MARKER.finditer(s["text_ar"]) if m[1] == "EV"),
        *s["evidence_item_ids"])]  # fmt: skip


def _sources(series: Mapping[str, Any]) -> list[str]:
    """أدلة الملفات التي جاءت منها قيم السلسلة وخط أساسها، بلا تكرار."""
    values = [*([series["baseline"]] if series["baseline"] else []), *series["values"]]
    return list(dict.fromkeys(str(v["source_evidence_item_id"]) for v in values))


def _within(view: Mapping[str, Any], codes: Collection[str]) -> dict[str, Any]:
    """تغطية البنود التي في نطاق التصدير وحدها."""
    criteria = [c for c in view["coverage"]["criteria"] if c["code"] in codes]
    return {**view, "coverage": {**view["coverage"], "criteria": criteria}}


def _finding(raw: Mapping[str, Any], codes: Collection[str], report_date: date) -> dict[str, Any]:
    if raw["clause_code"] not in codes:
        raise ExportInvalid("unknown_clause", f"لا بند برمز {raw['clause_code']} في نطاقك من "
                            "النسخة المنشورة")  # fmt: skip
    closed: date | None = raw.get("closed_on")
    if closed is not None and closed > report_date:
        raise ExportInvalid("closed_after_report", "تاريخ إغلاق الملاحظة بعد تاريخ التقرير")
    out = {name: " ".join(raw[name].split()) for name in content.FINDING_TEXTS}
    if not all(out.values()):
        raise ExportInvalid("empty_text", "نص الملاحظة وسببها وتصحيحها وإجراؤها كلها مطلوبة")
    cited = [m[2].lower() for text in out.values() for m in MARKER.finditer(text) if m[1] == "EV"]
    ids = dict.fromkeys([*(str(i) for i in raw["evidence_item_ids"]), *cited])
    return {**out, "clause_code": raw["clause_code"], "category": raw["category"],
            "evidence_item_ids": list(ids), "due_on": raw["due_on"].isoformat(),
            "closed_on": None if closed is None else closed.isoformat()}  # fmt: skip

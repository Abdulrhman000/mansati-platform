"""خدمة التقارير المميزة (C27، T-207؛ DS-05.R008، A1).

الصلاحية ``export.create`` على الجهة كلها [افتراض]: تقرير يغطي بعض الإدارات بلا أن يذكر ذلك يضلل.
ومعها صلاحية كل مصدر في سياقه: الدفتر، والفرز، والأدلة، والفجوات، والمقترحات، والمسودات. التقرير من
السجلات وحدها، ولا نص من نموذج فيه غير مسودات اعتمدها إنسان، موسومة ``llm_assisted``. الملف
لا يُحفظ: يُفحص (``ReportCheck``) ثم يُسلَّم ويُسجَّل ``export.generated`` ببصمته وبصمة قالبه وأعداده.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.audit.api import Actor, append
from app.drafting.api import EvidenceLookup
from app.evidence.api import EvidenceService
from app.identity.api import profile
from app.policy.api import Resource, Subject, require
from app.register.api import RegisterChoice, choose_for_reader, tenant_matrix
from app.reports.export import docx
from app.reports.export.service import (
    ACTION,
    AUDIT,
    ExportFile,
    ExportNotFound,
    ExportRefused,
    ExportService,
    cited_in,
    only_format,
)
from app.reports.premium import document, justify, pack, readings, sources
from app.reports.premium.check import ReportCheck
from app.reports.premium.sources import Sources
from app.reports.premium.story import Story
from app.reports.premium.templates import Template, templates
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "report"


class ReportService:
    def __init__(
        self, exports: ExportService, evidence: EvidenceService, lookup: EvidenceLookup,
        src: Sources, cards: justify.CardSource,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:  # fmt: skip
        self._exports, self._evidence, self._lookup = exports, evidence, lookup
        self._sources, self._cards, self._clock = src, cards, clock

    def templates(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            self._require(subject)
            return {"items": [t.listed() for t in templates().values()]}

    def proof(
        self, conn: Connection, subject: Subject, template_id: str, body: Mapping[str, Any]
    ) -> dict[str, Any]:
        """درج إثبات التقرير وما ينقصه، قبل إصدار ملفه. قراءة بلا كتابة."""
        with tenant_scope(conn, subject.tenant_id):
            template, choice, story = self._gathered(conn, subject, template_id, body)
            shown = document.highlights(template, story, choice.register)
            return {
                "template": template.listed(), "register": choice.register,
                "situation": choice.situation,
                "register_matrix": {"source": choice.matrix_source,
                                    "version": choice.matrix_version},
                "summary_ar": template.summary[choice.register]["text_ar"],
                "summary_figures": [f.label for f in shown],
                "figures": [f.as_dict() for f in story.figures],
                "missing": [vars(m) for m in story.missing],
                "recommendations_ar": document.recommendations(template, story),
                "drafts": [] if story.prose is None else [
                    {"draft_id": s["draft_id"], "node_code": s["node_code"],
                     "approved_on": s["approved_on"].isoformat()} for s in story.prose.sections],
                "cards": [c.as_dict() for c in story.cards],
                "llm_assisted": story.prose is not None,
            }  # fmt: skip

    def generate(
        self, conn: Connection, subject: Subject, template_id: str, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> ExportFile:  # fmt: skip
        self._evidence.ensure_conflicts(conn, subject.tenant_id)
        with tenant_scope(conn, subject.tenant_id):
            template, choice, story = self._gathered(conn, subject, template_id, body)
            only_format(body["format"], "docx")
            prose = story.prose
            cited = [*story.cited(), *cited_in(prose.sections if prose else [])]
            annex = self._exports.annex(conn, subject, cited, ip)
            tenant = profile(conn, subject.tenant_id)
            matrix = tenant_matrix(conn)
            reader = (f"{matrix.audiences[choice.register].label_ar} "
                      f"({matrix.situations[choice.situation]})")  # fmt: skip
            references = prose.references if prose else story.references
            header = document.ReportHeader(template, tenant.name, tenant.digits, reader,
                                           story.details, references)  # fmt: skip
            data, known = document.build(header, story, choice.register, annex)
            system = Subject.for_system(subject.tenant_id, subject.license_state)

            def record(record_id: UUID) -> dict[str, object]:
                return self._sources.ledger.hub.get(conn, system, record_id).explain()

            check = ReportCheck(subject.tenant_id, self._lookup, known, story.figures, record)
            if problems := check.report(data):
                raise ExportRefused("file_check_failed", "في الملف الناتج رقم لا يصح إسناده",
                                    [p.as_dict() for p in problems])  # fmt: skip
            return self._delivered(conn, subject, template, choice, story, data, len(annex), ip)

    def _require(self, subject: Subject) -> None:
        require(subject, ACTION, Resource("export", subject.tenant_id))

    def _gathered(
        self, conn: Connection, subject: Subject, template_id: str, body: Mapping[str, Any]
    ) -> tuple[Template, RegisterChoice, Story]:
        self._require(subject)
        template = templates().get(template_id)
        if template is None:
            raise ExportNotFound("لا قالب تقرير بهذا المعرّف")
        choice = choose_for_reader(
            conn, subject, template.document_type, reader_code=body.get("reader_code"),
            audience_level=body.get("audience_level"), situation=body.get("situation"),
        )  # fmt: skip
        story = self._story(conn, subject, template, body)
        justify.attach(self._cards, conn, subject, choice.register, story)
        return template, choice, story

    def _story(
        self, conn: Connection, subject: Subject, template: Template, body: Mapping[str, Any]
    ) -> Story:
        src, now = self._sources, self._clock()
        match template.id:
            case "return-certificate":
                return sources.certificate(src, conn, subject, body["entry_id"])
            case "quarterly-saving-summary":
                story = sources.quarter(src, conn, subject, body["period"], now)
                readings.readiness(src, conn, subject, story)
                return story
            case "monthly-leadership":
                return readings.month(src, conn, subject, body["period"], now)
            case "early-warning":
                return readings.warnings(src, conn, subject, now)
            case "submission-file":
                return readings.submission(self._exports, conn, subject, body["framework_id"],
                                           body["draft_ids"], template.document_type)  # fmt: skip
            case "excellence-evidence-pack":
                months = body["from_month"], body["to_month"]
                return pack.pack(src, self._exports, conn, subject, body["framework_id"], months,
                                 now)  # fmt: skip
            case _:
                return sources.portfolio(src, conn, subject)

    def _delivered(
        self, conn: Connection, subject: Subject, template: Template, choice: RegisterChoice,
        story: Story, data: bytes, evidence: int, ip: str | None,
    ) -> ExportFile:  # fmt: skip
        sha = hashlib.sha256(data).hexdigest()
        details = {
            "kind": template.id, "format": "docx", "template_version": template.version,
            "template_sha256": template.sha256, "register": choice.register,
            "register_matrix_source": choice.matrix_source,
            "register_matrix_version": choice.matrix_version, "sha256": sha,
            "size_bytes": len(data), "classification": "confidential",
            "counts": {"figures": len(story.figures), "evidence": evidence,
                       "missing": len(story.missing),
                       "drafts": len(story.prose.sections) if story.prose else 0},
            "cards": [{"kind": c.proposal.kind, "id": str(c.proposal.id), "sha256": c.sha256}
                      for c in story.cards if c.card],
        }  # fmt: skip
        append(conn, tenant_id=subject.tenant_id,
               actor=Actor(type="user", id=str(subject.user_id), ip=ip), action=AUDIT,
               resource_type=RESOURCE,
               resource_id=None if story.subject_id is None else str(story.subject_id),
               details=details, now=self._clock())  # fmt: skip
        name = f"mansati-{template.id}-v{template.version}.docx"
        return ExportFile(name, docx.MEDIA_TYPE, data, sha)

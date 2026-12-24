"""مستورد أداة Excel (C25، T-203؛ DS-04، T-200 §2): ملف الأداة يصير **مسودة** قواعد للجهة.

لا يعتمد شيئاً ولا يفعّله: المسودة تمر باعتماد نسخة القواعد القائم، بيد غير من استورد (المستورد من
محرريها). والملف يُحفظ مشفراً بموصل الملفات نفسه (T-016) وبحدوده وباقته، ومعه حساب كل ما فيه: ما
استُورد وموضعه، وما لم يُستورد وسببه، وما تغير عن آخر نسخة. مشكلة واحدة ترفض الملف كله بمواضعها.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.engines.api import RuleSet
from app.integration.api import FileImport, FileRejected, read_book
from app.policy.api import Resource, Subject, require
from app.shared.contracts import list_contracts
from app.shared.tenancy import Connection, tenant_scope
from app.zero_bureaucracy import record
from app.zero_bureaucracy import triage_record as store
from app.zero_bureaucracy.base import (
    READ,
    REJECTIONS,
    RESOURCE,
    Audited,
    ProcedureNotFound,
    ZbConflict,
    ZbInvalid,
    require_wired,
    utcnow,
)
from app.zero_bureaucracy.document import json_digest
from app.zero_bureaucracy.tool_file import ToolRead, read_tool, tool_map, wanted_sheets
from app.zero_bureaucracy.triage import (
    EVENTS,
    RULES_MANAGE,
    RULES_SAVED,
    base_rules,
    places,
    platform_rules,
    platform_version,
    rules_view,
)

RULES_CONTRACT = "zb-ruleset"
IDENTITY = ("code", "phrase", "field", "key")


class ToolImportService(Audited):
    def __init__(
        self, files: FileImport, max_reported_errors: int,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:  # fmt: skip
        self.files, self._limit, self._clock = files, max_reported_errors, clock

    def import_tool(
        self, conn: Connection, subject: Subject, data: bytes, name: str,
        base_sha256: str | None = None, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``base_sha256`` بصمة آخر نسخة قواعد قُرئت، أو بلا قيمة إن لم تكن للجهة نسخة."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                require(subject, RULES_MANAGE, Resource(RESOURCE, subject.tenant_id))
                _require_contract()
                book = read_book(data, name, self.files.limits, wanted_sheets())
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                latest, platform = base_rules(conn, base_sha256), platform_rules()
                base = platform if latest is None else latest.content
                read = read_tool(book, base, platform)
                if read.content is None:
                    raise ZbInvalid(read.problems, self._limit)
                content = self._valid(read.content)
                system = Subject.for_system(subject.tenant_id, subject.license_state)
                kept = self.files.import_file(conn, system, data, name).file
                now, sha256 = self._clock(), json_digest(content)
                # ما لا يقوله الملف باقٍ على نسخة المنصة التي بُنيت عليها النسخة السابقة
                based_on = platform_version() if latest is None else latest.platform_version
                number = store.save_rules(conn, subject.tenant_id, subject.user_id, now, latest,
                                          content, sha256, based_on)  # fmt: skip
                report = _report(read, changes(base, content), latest is None)
                store.insert_import(conn, subject.tenant_id, subject.user_id, now, number, sha256,
                                    kept.id, hashlib.sha256(data).hexdigest(), report)  # fmt: skip
                self._audit(conn, subject, ip, RULES_SAVED, None, {
                    "version": number, "content_sha256": sha256, "origin": "tool_import",
                    "file_id": str(kept.id), "items": len(read.items),
                    "imported": sum(i["status"] == "imported" for i in read.items),
                })  # fmt: skip
                return _view(conn, number)
        except (*REJECTIONS, FileRejected) as exc:
            self._rejected(conn, subject, ip, "tool_import", None, exc)
            raise

    def report(
        self, conn: Connection, subject: Subject, version: int | None = None
    ) -> dict[str, Any]:
        """نسخة القواعد بحساب آخر استيراد لها، ليقرأه من يعتمدها."""
        with tenant_scope(conn, subject.tenant_id):
            require(subject, READ, Resource(RESOURCE, subject.tenant_id))
            _require_contract()
            return _view(conn, version)

    def _valid(self, content: Mapping[str, Any]) -> dict[str, Any]:
        try:
            return RuleSet.model_validate(content).model_dump(mode="json")
        except ValidationError as exc:
            raise ZbInvalid(places(exc, "content"), self._limit) from None


def _require_contract() -> None:
    require_wired(*EVENTS)
    if RULES_CONTRACT not in list_contracts():
        raise ZbConflict("contract_pending", "استيراد الأداة بانتظار ضم عقد نسخة القواعد")


def _view(conn: Connection, version: int | None) -> dict[str, Any]:
    rules = rules_view(store.rulesets(conn), version)
    made = store.latest_import(conn, rules["version"])
    if made is None:
        raise ProcedureNotFound("نسخة القواعد هذه لم تُستورد من ملف")
    return {**rules, "import": {**made, "edited_after":
                                made["content_sha256"] != rules["content_sha256"]}}  # fmt: skip


def _report(read: ToolRead, changed: list[dict[str, Any]], first: bool) -> dict[str, Any]:
    known = tool_map()
    used = {row["reason"] for row in (*read.items, *read.sheets)} - {None}
    return {
        "tool_version": read.tool_version, "notice_ar": known["ksa_notice_ar"],
        "compared_to": "platform" if first else "latest", "changes": changed,
        "items": read.items, "sheets": read.sheets,
        "reasons": {code: known["reasons"][code] for code in sorted(used)},
    }  # fmt: skip


def changes(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[dict[str, Any]]:
    """كل قيمة تغيرت بين نسختين، ولو كانت حذفاً. نص المصدر وحده ليس تغييراً."""
    before, after = flat(old), flat(new)
    return [{"field": at, "before": before.get(at), "after": after.get(at)}
            for at in sorted(before.keys() | after.keys())
            if before.get(at) != after.get(at)]  # fmt: skip


def flat(node: Any, at: str = "") -> dict[str, str | None]:
    if isinstance(node, Mapping):
        pairs = [(str(k), v) for k, v in node.items() if not str(k).endswith("source_ar")]
    elif isinstance(node, list):
        pairs = [(_name(v, i), v) for i, v in enumerate(node)]
    else:
        return {at: None if node is None else str(node)}
    found: dict[str, str | None] = {}
    for key, value in pairs:
        found |= flat(value, f"{at}.{key}" if at else key)
    return found


def _name(node: Any, index: int) -> str:
    keys = [k for k in IDENTITY if isinstance(node, Mapping) and k in node]
    return str(node[keys[0]]) if keys else str(index)

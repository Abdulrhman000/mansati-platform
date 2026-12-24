"""ما يقرؤه من يعتمد نسخة القواعد، والتنبيه بنسخة منصة أحدث (C25، T-203-cont، Q-342 البند 4؛ DS-04).

- ``review``: آخر نسخة، وفرقها عن **السارية** لا عن آخر مسودة، وما يخالف نسخة المنصة، وحساب ملف
  الأداة إن استُوردت.
- ``platform``: هل للمنصة نسخة أحدث مما بُنيت عليه السارية، وفروقها، وما غيّرته الجهة بيدها. لمن
  يدير القواعد.
- ``adopt``: مسودة بها، تمر بالاعتماد نفسه. لا شيء يُطبَّق وحده، وما غيّرته الجهة يبقى ما لم يُطلب
  غيره بالاسم.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.engines.api import RuleSet
from app.policy.api import Resource, Subject, require
from app.shared.tenancy import Connection, tenant_scope
from app.zero_bureaucracy import record
from app.zero_bureaucracy import triage_record as store
from app.zero_bureaucracy.base import (
    READ,
    REJECTIONS,
    RESOURCE,
    Audited,
    ZbConflict,
    ZbInvalid,
    require_wired,
    utcnow,
)
from app.zero_bureaucracy.document import json_digest
from app.zero_bureaucracy.rules_labels import AREAS, described, label
from app.zero_bureaucracy.rules_merge import Unit, merge, units
from app.zero_bureaucracy.tool_file import IMPORTED, MATCHED, NOT_IMPORTED
from app.zero_bureaucracy.tool_import import changes
from app.zero_bureaucracy.triage import (
    EVENTS,
    RULES_MANAGE,
    RULES_SAVED,
    base_rules,
    places,
    platform_rules,
    platform_version,
)
from app.zero_bureaucracy.triage_record import StoredRules


class RulesReviewService(Audited):
    def __init__(self, max_reported_errors: int, clock: Callable[[], datetime] = utcnow) -> None:
        self._limit, self._clock = max_reported_errors, clock

    def review(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require(subject, READ, Resource(RESOURCE, subject.tenant_id))
            require_wired(*EVENTS)
            return _review(conn, subject)

    def platform(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require(subject, RULES_MANAGE, Resource(RESOURCE, subject.tenant_id))
            require_wired(*EVENTS)
            history = store.rulesets(conn)
            ours, latest = _in_force(history), history[-1] if history else None
            found = [] if ours is None else _compare(ours)[2]
            draft = None if latest is None or latest.approved else latest.version
            return {
                "platform_version": platform_version(), "in_force": _based(ours),
                "newer": _pending(ours), "draft_version": draft,
                "base_sha256": None if latest is None else latest.content_sha256,
                "differences": [_shown(u) for u in found],
            }  # fmt: skip

    def adopt(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """``platform_version`` و ``base_sha256`` كما قُرئا. و ``take`` ما تُقدَّم فيه قيمة المنصة على
        تعديل الجهة. ومسودة مفتوحة لا تُستبدل إلا بـ ``replace_draft``."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                require(subject, RULES_MANAGE, Resource(RESOURCE, subject.tenant_id))
                require_wired(*EVENTS)
                latest = base_rules(conn, body.get("base_sha256"))
                ours = _in_force(store.rulesets(conn))
                if latest is None or ours is None or not _pending(ours):
                    raise ZbConflict("platform_current", "لا نسخة منصة أحدث مما يسري عندك")
                if body.get("platform_version") != platform_version():
                    raise ZbConflict("platform_changed", "تغيّرت نسخة المنصة بعد قراءتك؛ اقرأ "
                                     "الفروق من جديد")  # fmt: skip
                if not latest.approved and body.get("replace_draft") is not True:
                    raise ZbConflict("draft_open", f"المسودة رقم {latest.version} تنتظر الاعتماد؛ "
                                     "اعتمدها أولاً، أو اطلب استبدالها صراحة")  # fmt: skip
                base, new, found = _compare(ours)
                made = merge(base, new, ours.content, self._taken(body.get("take", []), found))
                content = self._valid(made.content)
                sha256 = json_digest(content)
                number = store.save_rules(conn, subject.tenant_id, subject.user_id, self._clock(),
                                          latest, content, sha256, platform_version())  # fmt: skip
                self._audit(conn, subject, ip, RULES_SAVED, None, {
                    "version": number, "content_sha256": sha256, "origin": "platform_adoption",
                    "platform_version": platform_version(), "kept": len(made.kept),
                    "replaced_draft": None if latest.approved else latest.content_sha256,
                })  # fmt: skip
                return {**_review(conn, subject), "kept": made.kept,
                        "kept_ar": [label(f) for f in made.kept], "moved": made.moved}  # fmt: skip
        except REJECTIONS as exc:
            self._rejected(conn, subject, ip, "platform_adopt", None, exc)
            raise

    def _taken(self, given: Any, found: list[Unit]) -> set[str]:
        open_ = {u.field for u in found if u.state == "conflict"}
        texts = isinstance(given, list) and all(isinstance(v, str) for v in given)
        if not texts or set(given) - open_:
            message = "القائمة لما غيّرته الجهة والمنصة معاً وحده"
            raise ZbInvalid([{"field": "take", "code": "unknown_field", "message": message}],
                            self._limit)  # fmt: skip
        return set(given)

    def _valid(self, content: Mapping[str, Any]) -> dict[str, Any]:
        try:
            return _dump(content)
        except ValidationError as exc:
            raise ZbInvalid(places(exc, "content"), self._limit) from None


def _dump(content: Mapping[str, Any]) -> dict[str, Any]:
    return RuleSet.model_validate(content).model_dump(mode="json")


def _in_force(history: list[StoredRules]) -> StoredRules | None:
    return next((r for r in reversed(history) if r.approved), None)


def _base_of(rules: StoredRules) -> tuple[int, bool]:
    """نسخة المنصة التي بُنيت عليها، وهل استُنتجت: ما حُفظ قبل تسجيلها أقرب نسخة إليه [افتراض]."""
    if rules.platform_version is not None:
        return rules.platform_version, False
    published = range(platform_version(), 0, -1)
    return min(published, key=lambda n: len(changes(_dump(platform_rules(n)), rules.content))), True


def _compare(rules: StoredRules) -> tuple[dict[str, Any], dict[str, Any], list[Unit]]:
    base, new = _dump(platform_rules(_base_of(rules)[0])), _dump(platform_rules())
    return base, new, [u for u in units(base, new, rules.content) if u.state is not None]


def _pending(rules: StoredRules | None) -> bool:
    """للمنصة نسخة أحدث فيها قيمة ليست في السارية. تغيّر نص المصدر وحده لا يُنبَّه إليه."""
    if rules is None or _base_of(rules)[0] == platform_version():
        return False
    return any(u.state in ("update", "conflict") and u.leaves for u in _compare(rules)[2])


def _based(rules: StoredRules | None) -> dict[str, Any] | None:
    if rules is None:
        return None
    base, inferred = _base_of(rules)
    return {"version": rules.version, "platform_version": base, "inferred": inferred,
            "approved_at": None if rules.approved_at is None
            else rules.approved_at.isoformat()}  # fmt: skip


def _shown(unit: Unit) -> dict[str, Any]:
    row = unit.as_dict()
    return {**row, "label_ar": label(unit.field), "changes": described(row["changes"])}


def _account(made: dict[str, Any], sha256: str) -> dict[str, Any]:
    """حساب ملف الأداة كما حُفظ، بأعداده وأسماء ما فيه."""
    items = made["items"]
    counts = {s: sum(i["status"] == s for i in items) for s in (IMPORTED, MATCHED, NOT_IMPORTED)}
    return {
        **made, "edited_after": made["content_sha256"] != sha256, "areas": dict(AREAS),
        "counts": {**counts, "sheets": len(made["sheets"])},
        "items": [{**i, "target_ar": None if i["target"] is None else label(i["target"])}
                  for i in items],
    }  # fmt: skip


def _review(conn: Connection, subject: Subject) -> dict[str, Any]:
    history = store.rulesets(conn)
    ours, latest = _in_force(history), history[-1] if history else None
    if latest is None:
        return {"latest": None, "in_force": None, "changes": [], "from_platform": [],
                "platform_version": platform_version(), "import": None}  # fmt: skip
    platform = _dump(platform_rules())
    before = platform if ours is None else ours.content
    made = store.latest_import(conn, latest.version)
    return {
        "latest": {"version": latest.version, "status": latest.status,
                   "content_sha256": latest.content_sha256,
                   "edited_by_reader": subject.user_id in latest.editors},
        "in_force": _based(ours), "platform_version": platform_version(),
        "changes": described(changes(before, latest.content)),
        "from_platform": described(changes(platform, latest.content)),
        "import": None if made is None else _account(made, latest.content_sha256),
    }  # fmt: skip

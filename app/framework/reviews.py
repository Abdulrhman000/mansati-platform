"""مراجعة المراجع كل ستة أشهر (C3، T-119؛ DS-06.R002، DS-06.R004): تذكير لإنسان، لا جلب آلي.

- ``listing`` (``framework.read``): سجل المراجع الساري للمستأجر، وما استحقت مراجعته، والطبعة الجديدة
  التي تنتظر قراراً. هذا هو التذكير داخل التطبيق؛ لا كود يفتح رابطاً ولا ينزّل دليلاً.
- ``review`` (``framework.reference_verify``): إنسان يقارن بموقع الناشر ويسجل: لا تغيير، فيُجدَّد
  الموعد؛ أو طبعة جديدة برابطها، فتنتظر.
- ``decide`` (``framework.reference_approve``): إنسان آخر يعتمد الطبعة أو يرفضها. قبل الاعتماد يبقى
  الوكلاء على السارية، وبعده تصير السابقة ملغاة ويظهر تحذيرها حيث ذُكرت.

الكتابتان مدقَّقتان، وقبل ضم إجراءيهما إلى العقد: 409 ``contract_pending``. ما يسجله مستأجر يخصه.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from functools import partial
from typing import Any
from uuid import UUID, uuid4

from pydantic import TypeAdapter, ValidationError

from app.audit.api import Actor, append
from app.framework import record
from app.framework.registry import (
    Edition,
    Https,
    Reference,
    Registry,
    Verified,
    default_registry,
    entity_document,
)
from app.identity.api import entity_jurisdiction, local_day
from app.policy.api import Awaiting, Deciding, Resource, Subject, require
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "reference"
VERIFY, APPROVE = "framework.reference_verify", "framework.reference_approve"
REVIEWED, DECIDED = "framework.reference_reviewed", "framework.reference_decided"
OUTCOMES = ("unchanged", "new_edition")
DECISIONS = ("approved", "rejected")
NOTE_AR = "يُراجع كل مرجع كل ستة أشهر على موقع ناشره. الدليل نفسه يُنزَّل من ناشره، ولا يُعرض هنا."

_REVIEWS = (
    "SELECT r.id, r.reference_id, r.base_edition, r.outcome, r.edition, r.source_url,"
    " r.reviewed_by, r.reviewed_at, d.decision, d.reason, d.decided_by, d.decided_at,"
    " identity.local_day(r.tenant_id, r.reviewed_at)"
    " FROM framework.reference_reviews r LEFT JOIN framework.reference_decisions d"
    " ON d.tenant_id = r.tenant_id AND d.review_id = r.id"
)


class ReviewRejected(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """``kind``: ``invalid`` (422) أو ``conflict`` (409) أو ``missing`` (404)."""

    def __init__(self, code: str, message: str, kind: str = "conflict") -> None:
        super().__init__(message)
        self.code, self.message, self.kind = code, message, kind


def effective(conn: Connection) -> Registry:
    """السجل المنشور ومعه ما اعتمده المستأجر، داخل ``tenant_scope``."""
    rows = conn.execute(
        _REVIEWS + " WHERE r.outcome = 'unchanged' OR d.decision = 'approved'"
        " ORDER BY coalesce(d.order_seq, r.order_seq)"
    ).fetchall()
    return default_registry().with_verified(Verified(r[1], r[12], r[2], r[4], r[5]) for r in rows)


def listing(conn: Connection, subject: Subject, now: datetime) -> dict[str, Any]:
    require(subject, "framework.read", _resource(subject))
    with tenant_scope(conn, subject.tenant_id):
        registry = effective(conn)
        rows = conn.execute(_REVIEWS + " WHERE r.outcome = 'new_edition' AND d.review_id IS NULL")
        entity = entity_jurisdiction(conn, subject.tenant_id)
        waiting = {r[1]: _document(r) for r in rows.fetchall()}
        today = local_day(conn, subject.tenant_id, now)
    items = [row.document(today) | {"pending_review": waiting.get(i)}
             for i, row in registry.rows.items()]  # fmt: skip
    return {"registry_version": registry.version, "note_ar": NOTE_AR,
            "entity_jurisdiction": entity_document(entity),
            "review_due": [i["reference_id"] for i in items if i["review_due"]],
            "references": items}  # fmt: skip


def one(conn: Connection, subject: Subject, reference_id: str, now: datetime) -> dict[str, Any]:
    require(subject, "framework.read", _resource(subject, reference_id))
    with tenant_scope(conn, subject.tenant_id):
        row = _row(effective(conn), reference_id)
        found = conn.execute(_REVIEWS + " WHERE r.reference_id = %s ORDER BY r.seq DESC LIMIT 100",
                             (reference_id,)).fetchall()  # fmt: skip
        today = local_day(conn, subject.tenant_id, now)
    return row.document(today) | {"reviews": [_document(r) for r in found]}


def awaiting(conn: Connection, subject: Subject) -> Awaiting:
    """الطبعات الجديدة التي يبت فيها الفاعل ولم يسجلها (صندوق الاعتماد، T-211-cont)."""
    out, deciding = Awaiting(), Deciding(subject, APPROVE)
    with tenant_scope(conn, subject.tenant_id):
        registry = effective(conn)
        rows = conn.execute(_REVIEWS + " WHERE r.outcome = 'new_edition' AND d.review_id IS NULL")
        for r in rows.fetchall():
            verdict = deciding.verdict(r[1], partial(_resource, subject, r[1]))
            mine = verdict == "yes" and r[6] == subject.user_id
            out.add("own" if mine else verdict, partial(_waiting, _document(r), registry))
    return out


def _waiting(r: Mapping[str, Any], registry: Registry) -> dict[str, Any]:
    row = _row(registry, r["reference_id"])
    held = row.edition or "لم تُثبَّت"
    return {"id": r["id"], "reference_id": r["reference_id"], "title_ar": row.title_ar,
            "text_ar": f"الطبعة السارية: {held}. الطبعة المسجلة: {r['edition']}.",
            "since": r["reviewed_at"], "source_url": r["source_url"],
            "approval_blocked_ar": None if row.edition == r["base_edition"]
            else "تغيرت الطبعة السارية بعد التسجيل، فهذه تُرفض ويُسجَّل تحقق جديد"}  # fmt: skip


def review(
    conn: Connection, subject: Subject, reference_id: str, body: Mapping[str, Any],
    clock: Callable[[], datetime], ip: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    _human(subject)
    require(subject, VERIFY, _resource(subject, reference_id))
    outcome, edition, url = _checked(body)
    with tenant_scope(conn, subject.tenant_id):
        conn.execute(record.LOCK, (str(subject.tenant_id),))
        row = _row(effective(conn), reference_id)
        _wired()
        if conn.execute(
            _REVIEWS + " WHERE r.reference_id = %s AND r.outcome = 'new_edition'"
            " AND d.review_id IS NULL",
            (reference_id,),
        ).fetchone():
            raise ReviewRejected("review_pending", "طبعة جديدة لهذا المرجع تنتظر القرار")
        if body.get("base_edition") != row.edition:
            raise ReviewRejected("edition_changed", "اذكر الطبعة السارية التي قارنت بها "
                                 f"(base_edition = {row.edition})")  # fmt: skip
        if edition is not None and edition in (row.edition, *row.superseded_editions):
            raise ReviewRejected(
                "edition_known", "هذه الطبعة في السجل، سارية أو ملغاة؛ ليست جديدة", "invalid"
            )
        review_id, now = uuid4(), clock()
        conn.execute(
            "INSERT INTO framework.reference_reviews (tenant_id, id, reference_id, base_edition,"
            " outcome, edition, source_url, reviewed_by, reviewed_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (subject.tenant_id, review_id, reference_id, row.edition, outcome, edition, url,
             subject.user_id, now),
        )  # fmt: skip
        _audit(conn, subject, ip, REVIEWED, reference_id,
               {"review_id": str(review_id), "outcome": outcome, "base_edition": row.edition,
                "edition": edition}, now)  # fmt: skip
        return _document(_load(conn, review_id))


def decide(
    conn: Connection, subject: Subject, reference_id: str, review_id: UUID,
    body: Mapping[str, Any], clock: Callable[[], datetime], ip: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    _human(subject)
    require(subject, APPROVE, _resource(subject, reference_id))
    decision, reason = body.get("decision"), body.get("reason")
    if decision not in DECISIONS:
        raise ReviewRejected("invalid_decision", "القرار approved أو rejected", "invalid")
    text = reason.strip() if isinstance(reason, str) else None
    if (reason is not None and (text is None or not 3 <= len(text) <= 500)) or (
        decision == "rejected" and text is None
    ):
        raise ReviewRejected("reason_required", "الرفض بسبب مكتوب من 3 إلى 500 حرف", "invalid")
    with tenant_scope(conn, subject.tenant_id):
        conn.execute(record.LOCK, (str(subject.tenant_id),))
        found = _load(conn, review_id)
        if found is None or found[1] != reference_id or found[3] != "new_edition":
            raise ReviewRejected("not_found", "لا طبعة جديدة بهذا المعرّف", "missing")
        _wired()
        if found[8] is not None:
            raise ReviewRejected("already_decided", "سُجل القرار على هذه الطبعة")
        if found[6] == subject.user_id:
            raise ReviewRejected("separation_of_duties", "يعتمد الطبعة غير من سجلها")
        if decision == "approved" and _row(effective(conn), reference_id).edition != found[2]:
            raise ReviewRejected("edition_changed", "تغيرت الطبعة السارية بعد التسجيل؛ ارفضها "
                                 "وسجّل تحققاً جديداً")  # fmt: skip
        now = clock()
        conn.execute(
            "INSERT INTO framework.reference_decisions (tenant_id, review_id, decision, reason,"
            " decided_by, decided_at) VALUES (%s, %s, %s, %s, %s, %s)",
            (subject.tenant_id, review_id, decision, text, subject.user_id, now),
        )
        _audit(conn, subject, ip, DECIDED, reference_id,
               {"review_id": str(review_id), "decision": decision, "base_edition": found[2],
                "edition": found[4], "has_reason": text is not None}, now)  # fmt: skip
        return _document(_load(conn, review_id))


def _checked(body: Mapping[str, Any]) -> tuple[str, str | None, str | None]:
    outcome, edition, url = body.get("outcome"), body.get("edition"), body.get("source_url")
    if outcome not in OUTCOMES:
        raise ReviewRejected("invalid_outcome", "النتيجة unchanged أو new_edition", "invalid")
    if outcome == "unchanged":
        if edition is not None or url is not None:
            raise ReviewRejected("invalid_outcome", "لا طبعة ولا رابط مع unchanged", "invalid")
        return outcome, None, None
    try:
        return (outcome, TypeAdapter(Edition).validate_python(edition),
                TypeAdapter(Https).validate_python(url))  # fmt: skip
    except ValidationError as exc:
        raise ReviewRejected("invalid_edition", "الطبعة الجديدة باسمها ورابط ناشرها https",
                             "invalid") from exc  # fmt: skip


def _load(conn: Connection, review_id: UUID) -> Any:
    return conn.execute(_REVIEWS + " WHERE r.id = %s", (review_id,)).fetchone()


def _document(r: Any) -> dict[str, Any]:
    decided = None if r[8] is None else {
        "decision": r[8], "reason": r[9], "decided_by": str(r[10]),
        "decided_at": r[11].isoformat()}  # fmt: skip
    return {"id": str(r[0]), "reference_id": r[1], "base_edition": r[2], "outcome": r[3],
            "edition": r[4], "source_url": r[5], "reviewed_by": str(r[6]),
            "reviewed_at": r[7].isoformat(), "decision": decided}  # fmt: skip


def _row(registry: Registry, reference_id: str) -> Reference:
    row = registry.rows.get(reference_id)
    if row is None:
        raise ReviewRejected("not_found", "لا مرجع بهذا المعرّف في السجل", "missing")
    return row


def _resource(subject: Subject, reference_id: str | None = None) -> Resource:
    return Resource(RESOURCE, subject.tenant_id, reference_id)


def _human(subject: Subject) -> None:
    if subject.system:
        raise ReviewRejected("human_only", "مراجعة المراجع قرار إنسان")


def _wired() -> None:
    if not {REVIEWED, DECIDED} <= set(load_schema("audit-event")["properties"]["action"]["enum"]):
        raise ReviewRejected("contract_pending", "تسجيل المراجعة بانتظار اعتماد حدث التدقيق")


def _audit(
    conn: Connection, subject: Subject, ip: str | None, action: str, reference_id: str,
    details: Mapping[str, object], now: datetime,
) -> None:  # fmt: skip
    append(conn, tenant_id=subject.tenant_id,
           actor=Actor(type="user", id=str(subject.user_id), ip=ip), action=action,
           resource_type=RESOURCE, resource_id=reference_id, details=details, now=now)  # fmt: skip

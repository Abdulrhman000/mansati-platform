"""كشف تعارض أرقام المؤشرات وحفظه تحت RLS (C4، C35؛ T-116-cont؛ migrations/0047؛ DS-02.R003).

``refresh`` هي المدخل الوحيد لفتح تعارض: تقرأ كل سلسلة **معتمدة قائمة**، وتقارنها بمقارنة T-116
نفسها (``facts.reconcile`` ومرادفات القاموس المعتمد)، وتفتح تعارضاً واحداً للاسم الواحد بكل
فتراته المختلفة، أو تضم المصدر الجديد إلى تعارض مفتوح للاسم نفسه. لا تختار قيمة ولا تغلق
تعارضاً: الإغلاق قرار بشري في ``conflicts.py``. تعمل داخل معاملة من غيّر السجل (الاعتماد،
والقرار، والقاموس) تحت قفل واحد للمستأجر (``hold``)، فلا يفلت تعارض بين اعتمادين متزامنين.

- المسودة والمرسل لا يفتحان تعارضاً (لا يُحتسبان أصلاً)، ويظهران في ``POST /org/reconciliation``.
- من يحمل فترة مختلفاً عليها يدخل التعارض ولو وافقت قيمته إحدى القيم: الأصل يعتمده القرار لا التشابه.
- ``ensure`` فحص واحد للأدلة السابقة لهذه الهجرة، قبل أول صياغة أو تشغيل فجوات.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import Actor, append, define_event, publish_event
from app.evidence.base import audit_wired
from app.evidence.model import EvidenceNotFound
from app.evidence.record import series_many, standing_sql
from app.organization.api import Claim, Source, approved_synonyms, number, reconcile, term_key
from app.shared.tenancy import Connection, tenant_scope

OPENED, RESOLVED = "evidence.conflict_opened", "evidence.conflict_resolved"
SYSTEM = Actor(type="system", id="evidence.conflicts")


class ConflictChanged(BaseModel):
    """حمولة ``evidence.conflict_opened`` و ``evidence.conflict_resolved`` (الإصدار 1): معرّفات
    وأعداد بلا رقم ولا اسم. ``unit_ids`` الإدارات المعنية التي يصلها التنبيه."""

    model_config = ConfigDict(extra="forbid")
    conflict_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    unit_ids: list[str]
    evidence_ids: list[str]
    outcome: str | None = None


define_event(OPENED, ConflictChanged)
define_event(RESOLVED, ConflictChanged)


@dataclass(frozen=True)
class Entry:
    """رقم واحد في سلسلة معتمدة قائمة."""

    evidence_id: UUID
    series_id: UUID
    name_ar: str
    unit: str
    origin: str
    period: str
    value: str
    cited_evidence_id: UUID
    submitters: tuple[UUID, ...]

    @property
    def canonical(self) -> str:
        c = number(self.value, self.unit)
        return f"{c.family}:{c.text}"

    def claim(self) -> Claim:
        return Claim(
            fact=self.name_ar,
            subject=None,
            period=self.period,
            value=number(self.value, self.unit),
            raw=self.value,
            source=Source(
                evidence_item_id=str(self.evidence_id), origin=self.origin, status="approved",
                counted=True, evidence_date=None, criterion_key="", unit_id=None,
                kpi_series_id=str(self.series_id),
            ),
        )  # fmt: skip


@dataclass(frozen=True)
class Origin:
    """مصدر رقم محفوظ في تعارض، ومعه معيار دليله ووحدته الآن لقرار النطاق."""

    entry: Entry
    canonical: str
    criterion_key: str
    unit_id: UUID | None
    standing: bool
    """دليله معتمد حالي لم يخسر قراراً: ما يجوز اعتماده أو تسميته."""


@dataclass(frozen=True)
class Decision:
    outcome: str
    reason_ar: str
    adopted_evidence_id: UUID | None
    definition: dict[str, Any] | None
    approved_values: list[dict[str, Any]] | None
    owner_unit_id: UUID | None
    owner_position_id: UUID | None
    decided_by: UUID
    decided_at: datetime


@dataclass(frozen=True)
class Conflict:
    id: UUID
    fact_key: str
    fact_ar: str
    reason: str
    previous_id: UUID | None
    opened_at: datetime
    sources: tuple[Origin, ...]
    decision: Decision | None
    renames: tuple[tuple[UUID, str, str], ...]
    """(السلسلة، الاسم القديم، الاسم الجديد)."""

    @property
    def open(self) -> bool:
        return self.decision is None


def hold(conn: Connection, tenant_id: UUID) -> None:
    """يسلسل كشف التعارض وحسمه في المستأجر. يؤخذ **قبل** أي كتابة تدقيق في المعاملة، فترتيب القفلين
    واحد في كل مسار (قفل التعارض ثم سلسلة التدقيق)."""
    sql = "SELECT pg_advisory_xact_lock(hashtext('evidence.conflicts:' || %s))"
    conn.execute(sql, (str(tenant_id),))


_STANDING = f"""
SELECT i.id, i.kpi_series_id, i.submitted_by, s.created_by
  FROM evidence.items i JOIN evidence.kpi_series s ON s.id = i.kpi_series_id
 WHERE {standing_sql("i")} ORDER BY i.created_at, i.id
"""  # noqa: S608 - شرط ثابت من سياق الأدلة


def standing(conn: Connection) -> list[Entry]:
    """أرقام السلاسل المعتمدة القائمة كلها (قيمها وخطوط أساسها) بأسمائها السارية."""
    rows = conn.execute(_STANDING).fetchall()
    ids = [r[1] for r in rows]
    series = {s.id: s for s in series_many(conn, ids)}
    points: dict[UUID, list[tuple[str, str, UUID, UUID]]] = {}
    for sid, period, value, cited, by in conn.execute(
        "SELECT series_id, period, value, source_evidence_item_id, created_by"
        " FROM evidence.kpi_values WHERE series_id = ANY(%s) ORDER BY series_id, period",
        (ids,),
    ).fetchall():
        points.setdefault(sid, []).append((period, value, cited, by))
    out: list[Entry] = []
    for item, sid, submitter, creator in rows:
        s = series[sid]
        found = [("kpi_value", *p) for p in points.get(sid, [])]
        if s.baseline_value is not None and s.baseline_period and s.baseline_evidence_id:
            base = (s.baseline_period, s.baseline_value, s.baseline_evidence_id, creator)
            found.append(("kpi_baseline", *base))
        for origin, period, value, cited, by in found:
            people = tuple(dict.fromkeys((submitter, creator, by)))
            out.append(
                Entry(item, sid, s.name_ar, s.unit, origin, period, value, cited, people)
            )  # fmt: skip
    return out


def _contested(entries: Sequence[Entry], synonyms: Mapping[str, str]) -> dict[str, dict[str, str]]:
    """مفتاح الاسم ← فترة مختلف عليها بين سلسلتين فأكثر ← سبب الاختلاف."""
    out: dict[str, dict[str, str]] = {}
    for c in reconcile((e.claim() for e in entries), synonyms)["conflicts"]:
        members = {s["kpi_series_id"] for v in c["values"] for s in v["sources"]}
        if len(members) > 1:  # سلسلة تناقض نفسها ليست خلافاً بين مصدرين
            out.setdefault(term_key(c["names_ar"][0], synonyms), {})[c["period"]] = c["reason"]
    return out


def refresh(conn: Connection, tenant_id: UUID, now: datetime) -> list[UUID]:
    """يفتح ما ظهر من تعارضات ويضم المصادر الجديدة إلى المفتوح؛ يعيد ما فُتح أو اتسع."""
    hold(conn, tenant_id)
    synonyms = approved_synonyms(conn, tenant_id)
    entries = standing(conn)
    contested = _contested(entries, synonyms)
    opened = {c.id: c for c in conflicts(conn, state="open")}
    owner = {o.entry.evidence_id: c.id for c in opened.values() for o in c.sources}
    keyed = {c.fact_key: c.id for c in opened.values()}
    groups: dict[str, list[Entry]] = {}
    for e in entries:
        groups.setdefault(term_key(e.name_ar, synonyms), []).append(e)
    changed: list[UUID] = []
    for key, group in groups.items():
        found = contested.get(key, {})
        mine = {owner[e.evidence_id] for e in group if e.evidence_id in owner}
        current = next((c for c in reversed(opened) if c in mine), None)  # أول ما فُتح
        current = current or keyed.get(key)
        periods = set(found)
        if current is not None:
            periods |= {o.entry.period for o in opened[current].sources}
        known = {
            (o.entry.evidence_id, o.entry.origin, o.entry.period)
            for c in opened.values()
            for o in c.sources
        }
        new = [
            e
            for e in group
            if e.period in periods and (e.evidence_id, e.origin, e.period) not in known
        ]
        if not new:
            continue
        if current is None:
            current = uuid4()
            reasons = set(found.values())
            reason = "not_comparable" if "not_comparable" in reasons else "values_differ"
            name = new[0].name_ar
            conn.execute(
                "INSERT INTO evidence.conflicts (tenant_id, id, fact_key, fact_ar, reason,"
                " previous_id, opened_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (tenant_id, current, key, name, reason,
                 _previous(conn, [e.evidence_id for e in new]), now),
            )  # fmt: skip
        _add(conn, tenant_id, current, new, now)
        changed.append(current)
    conn.execute(
        "INSERT INTO evidence.conflict_scans (tenant_id, scanned_at) VALUES (%s, %s)"
        " ON CONFLICT DO NOTHING",
        (tenant_id, now),
    )
    for conflict_id in changed:
        announce(conn, tenant_id, OPENED, conflict(conn, conflict_id), SYSTEM, now)
    return changed


def ensure(conn: Connection, tenant_id: UUID, now: datetime) -> None:
    """فحص الأدلة السابقة للهجرة 0047 مرة واحدة، في معاملته هو: من يقرأ باتصال آخر بعدها
    (``LedgerLookup``) يرى نتيجته."""
    with tenant_scope(conn, tenant_id):
        if conn.execute("SELECT 1 FROM evidence.conflict_scans").fetchone() is None:
            refresh(conn, tenant_id, now)


def announce(
    conn: Connection, tenant_id: UUID, event: str, c: Conflict, actor: Actor, now: datetime
) -> None:
    """حدث النطاق إلى صندوق الصادر، وحدث التدقيق حين يضمه العقد: معرّفات وأعداد فقط."""
    units = sorted({str(o.unit_id) for o in c.sources if o.unit_id is not None})
    evidence = sorted({str(o.entry.evidence_id) for o in c.sources})
    outcome = None if c.decision is None else c.decision.outcome
    payload = ConflictChanged(
        conflict_id=str(c.id), unit_ids=units, evidence_ids=evidence, outcome=outcome
    )
    aggregate = ("evidence_conflict", str(c.id))
    publish_event(conn, tenant_id, event, payload, aggregate=aggregate, actor=actor, now=now)
    if not audit_wired(event):
        return
    details: dict[str, Any] = {"sources": len(c.sources), "evidence_ids": evidence}
    if c.previous_id is not None:
        details["previous_id"] = str(c.previous_id)
    if c.decision is not None:
        adopted = c.decision.adopted_evidence_id
        details |= {
            "outcome": outcome,
            "adopted_evidence_id": None if adopted is None else str(adopted),
            "renamed": [str(s) for s, _, _ in c.renames],
        }
    append(
        conn, tenant_id=tenant_id, actor=actor, action=event, resource_type="evidence_conflict",
        resource_id=str(c.id), details=details, now=now,
    )  # fmt: skip


def _previous(conn: Connection, evidence_ids: Collection[UUID]) -> UUID | None:
    """آخر تعارض محسوم كان أحد الأدلة طرفاً فيه: هذا إعادة فتح له."""
    row = conn.execute(
        "SELECT d.conflict_id FROM evidence.conflict_decisions d JOIN evidence.conflict_sources s"
        " ON s.conflict_id = d.conflict_id WHERE s.evidence_id = ANY(%s)"
        " ORDER BY d.decided_seq DESC LIMIT 1",
        (list(evidence_ids),),
    ).fetchone()
    return None if row is None else row[0]


def _add(
    conn: Connection, tenant_id: UUID, conflict_id: UUID, new: Sequence[Entry], now: datetime
) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO evidence.conflict_sources (tenant_id, conflict_id, evidence_id, series_id,"
            " origin, period, name_ar, unit, value, canonical, cited_evidence_id, submitters,"
            " added_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (tenant_id, conflict_id, e.evidence_id, e.series_id, e.origin, e.period, e.name_ar,
                 e.unit, e.value, e.canonical, e.cited_evidence_id, list(e.submitters), now)
                for e in new
            ],
        )  # fmt: skip


# --- القراءة ---

_OPEN = (
    "NOT EXISTS (SELECT 1 FROM evidence.conflict_decisions d WHERE d.conflict_id = conflicts.id)"
)
_STATES = {"open": _OPEN, "resolved": f"NOT {_OPEN}", "all": "TRUE"}
_SOURCES = f"""
SELECT s.conflict_id, s.evidence_id, s.series_id, s.name_ar, s.unit, s.origin, s.period, s.value,
       s.cited_evidence_id, s.submitters, s.canonical, i.criterion_key, i.unit_id,
       {standing_sql("i")}
  FROM evidence.conflict_sources s JOIN evidence.items i ON i.id = s.evidence_id
 WHERE s.conflict_id = ANY(%s) ORDER BY s.period, s.added_at, i.created_at, s.evidence_id, s.origin
"""  # noqa: S608 - شرط ثابت من سياق الأدلة


def conflicts(
    conn: Connection, ids: Collection[UUID] | None = None, state: str = "all"
) -> list[Conflict]:
    """التعارضات بمصادرها وقراراتها، الأحدث أولاً."""
    rows = conn.execute(
        "SELECT id, fact_key, fact_ar, reason, previous_id, opened_at FROM evidence.conflicts"  # noqa: S608
        f" WHERE (%(ids)s::uuid[] IS NULL OR id = ANY(%(ids)s)) AND {_STATES[state]}"
        " ORDER BY order_seq DESC",
        {"ids": None if ids is None else list(ids)},
    ).fetchall()
    wanted = [r[0] for r in rows]
    sources: dict[UUID, list[Origin]] = {}
    for r in conn.execute(_SOURCES, (wanted,)).fetchall():
        entry = Entry(
            r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], submitters=tuple(r[9])
        )  # fmt: skip
        sources.setdefault(r[0], []).append(Origin(entry, *r[10:14]))
    decisions = {
        r[0]: Decision(*r[1:])
        for r in conn.execute(
            "SELECT conflict_id, outcome, reason_ar, adopted_evidence_id, definition,"
            " approved_values, owner_unit_id, owner_position_id, decided_by, decided_at"
            " FROM evidence.conflict_decisions WHERE conflict_id = ANY(%s)",
            (wanted,),
        ).fetchall()
    }
    renames: dict[UUID, list[tuple[UUID, str, str]]] = {}
    for cid, sid, old, new in conn.execute(
        "SELECT conflict_id, series_id, old_name_ar, new_name_ar FROM evidence.kpi_renames"
        " WHERE conflict_id = ANY(%s) ORDER BY seq",
        (wanted,),
    ).fetchall():
        renames.setdefault(cid, []).append((sid, old, new))
    return [
        Conflict(r[0], r[1], r[2], r[3], r[4], r[5], tuple(sources.get(r[0], ())),
                 decisions.get(r[0]),
                 tuple(renames.get(r[0], ())))
        for r in rows
    ]  # fmt: skip


def conflict(conn: Connection, conflict_id: UUID) -> Conflict:
    found = conflicts(conn, [conflict_id])
    if not found:
        raise EvidenceNotFound("لا تعارض بهذا المعرّف")
    return found[0]


def agreed_definitions(conn: Connection) -> dict[str, dict[str, Any]]:
    """دليل السلسلة المعتمدة ← تعريف قياسها الذي حسمه إنسان في آخر قرار دمج، ومعه ``has_owner``."""
    rows = conn.execute(
        "SELECT DISTINCT ON (adopted_evidence_id) adopted_evidence_id::text, definition"
        " FROM evidence.conflict_decisions WHERE outcome = 'merge'"
        " ORDER BY adopted_evidence_id, decided_seq DESC"
    ).fetchall()  # fmt: skip
    return {r[0]: {**r[1], "has_owner": True} for r in rows}  # المالك إلزامي في قرار الدمج


def insert_decision(
    conn: Connection, tenant_id: UUID, conflict_id: UUID, d: Decision,
    renames: Sequence[tuple[UUID, str, str]],
) -> None:  # fmt: skip
    definition = None if d.definition is None else Jsonb(d.definition)
    approved = None if d.approved_values is None else Jsonb(d.approved_values)
    conn.execute(
        "INSERT INTO evidence.conflict_decisions (tenant_id, conflict_id, outcome, reason_ar,"
        " adopted_evidence_id, definition, approved_values, owner_unit_id, owner_position_id,"
        " decided_by, decided_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (tenant_id, conflict_id, d.outcome, d.reason_ar, d.adopted_evidence_id, definition,
         approved, d.owner_unit_id, d.owner_position_id, d.decided_by, d.decided_at),
    )  # fmt: skip
    for series_id, old, new in renames:
        conn.execute(
            "INSERT INTO evidence.kpi_renames (tenant_id, conflict_id, series_id, old_name_ar,"
            " new_name_ar) VALUES (%s, %s, %s, %s, %s)",
            (tenant_id, conflict_id, series_id, old, new),
        )

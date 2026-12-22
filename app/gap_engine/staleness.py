"""هل يصف آخر تشغيل للفجوات الحال الآن؟ (C5، T-117؛ DS-03.R026، DS-06.R007؛ Q-322).

كل سبب مقارنة **حال بحال**: ما حفظه سجل التشغيل بما هو قائم الآن، لا بالأوقات. فما عاد كما كان، أو
تغيّر ولا يدخل في الحساب، لا يجعله قديماً.

- ``framework_version`` و ``entity_jurisdiction``: للإطار كله، فلكل قارئ.
- ``evidence_changed``: المحتسب والموقوف من الأدلة.
- ``kpi_methodology``: ما يقرؤه الحساب من منهجية المؤشر: وجود المعادلة والمصدر والمالك والدورية.
  إعادة صياغة معادلة موثقة لا تغيّر نتيجة، والسجل لا يحفظ نصها. ومؤشر تغيّر احتسابه سببه
  ``evidence_changed`` وحده.
- ``practice_links`` و ``practice_rejected``: ربط أُضيف أو أُزيل، واقتراح في التشغيل رفضه إنسان بعده.

**النطاق:** الثلاثة الأخيرة وتغيّر الأدلة تُفحص على ما يراه القارئ (``Reader``) وحده. ``scope_note``
جملة ثابتة لكل من نطاقه دون الجهة، لا تتوقف على شيء تغيّر، فلا تكشف ما هو خارج نطاقه.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from app.engines.api import DecisionRecord
from app.evidence.api import agreed_definitions, counting, methodologies
from app.framework.api import NodeRef, default_registry, enforceable
from app.gap_engine import assessments
from app.gap_engine.scope import Reader
from app.gap_engine.sources import METHODOLOGY, agreed_methodology, has_text, practice_units
from app.identity.api import entity_jurisdiction
from app.organization.api import current_graph, unit_ids
from app.policy.api import Subject
from app.shared.tenancy import Connection

STALE_AR = {
    "framework_version": "نُشرت نسخة أحدث من الإطار؛ أعد تشغيل الفجوات",
    "entity_jurisdiction": "تغيّر اختصاص الجهة فتغيّر ما يُعد مخالفة؛ أعد تشغيل الفجوات",
    "evidence_changed": "تغيّر ما يُحتسب من الأدلة بعد هذا التشغيل: اعتُمد دليل أو حل محله بديل، أو"
    " أُوقف احتسابه أو عاد، أو فُتح تعارض أرقام أو حُسم؛ أعد تشغيل الفجوات",
    "kpi_methodology": "تغيّر ما وُثّق من منهجية مؤشر محتسب بعد هذا التشغيل؛ أعد تشغيل الفجوات",
    "practice_links": "رُبط إجراء أو اختصاص ببند أو فُك ربطه بعد هذا التشغيل؛ أعد تشغيل الفجوات",
    "practice_rejected": "رُفض بند مقترح لممارسة بعد هذا التشغيل؛ أعد تشغيل الفجوات",
}
SCOPE_AR = "فحص قِدَم هذا الحساب يخص ما في نطاقك وحده."


def scope_note(reader: Reader) -> str | None:
    return None if reader.keys is None else SCOPE_AR


def stale_reasons(
    conn: Connection, subject: Subject, reader: Reader, nodes: Sequence[NodeRef],
    run: tuple[UUID, str | None], record: DecisionRecord, review: DecisionRecord | None,
    links: Sequence[tuple[str, str]],
) -> list[dict[str, str]]:  # fmt: skip
    """``run``: نسخة الإطار واختصاص الجهة اللذان حُسب بهما. ``links``: الربط القائم الآن."""
    version_id, entity = run
    code, registry = nodes[0].framework_code, default_registry()
    now = entity_jurisdiction(conn, subject.tenant_id)
    seen = {n.code for n in nodes if reader.keys is None or n.criterion_key in reader.keys}
    then = {e["evidence_item_id"]: e["status"] for e in record.inputs["evidence"]
            if e["status"] in ("approved", "suspended")}  # fmt: skip
    rows = [(i, state) for i, key, unit, state in counting(conn, code, [UUID(i) for i in then])
            if reader.sees(key, unit)]  # fmt: skip
    steady = [i for i, state in rows if state is not None and state == then.get(i)]
    checks = {
        "framework_version": version_id != nodes[0].version_id,
        # تغيّر لا يمس إلزام هذا الإطار لا يجعله قديماً: إعادة التشغيل تعطي النتيجة نفسها.
        "entity_jurisdiction":
        enforceable(code, entity, registry) != enforceable(code, now, registry),
        "evidence_changed": any(state != then.get(i) for i, state in rows),
        "kpi_methodology": _methodology_changed(conn, steady, record, review),
        "practice_links": _links_changed(conn, subject, reader, seen, record, links),
        "practice_rejected": _rejected(conn, reader, seen, nodes[0].framework_id, record),
    }  # fmt: skip
    return [{"code": c, "message_ar": STALE_AR[c]} for c, changed in checks.items() if changed]


def _methodology_changed(
    conn: Connection, steady: Sequence[str], record: DecisionRecord, review: DecisionRecord | None
) -> bool:
    counted = set(steady)
    documented = {k["evidence_item_id"]: k["methodology_documented"]
                  for k in record.inputs["kpis"] if k["evidence_item_id"] in counted}  # fmt: skip
    if not documented:
        return False
    reviewed = {} if review is None else {
        k["evidence_item_id"]: k for k in review.inputs["kpis"]}  # fmt: skip
    ruled = agreed_definitions(conn)
    for item, method in methodologies(conn, [UUID(i) for i in documented]).items():
        agreed = ruled.get(item, {})
        merged = agreed_methodology({"methodology": method}, agreed)
        has = {f: has_text(merged, f) for f in (*METHODOLOGY, "owner_unit_id", "frequency")}
        if all(has[f] for f in METHODOLOGY) != documented[item]:
            return True
        if (old := reviewed.get(item)) is None:
            continue
        facts = {"has_formula": has["formula_ar"], "has_source": has["source_ar"],
                 "has_owner": has["owner_unit_id"] or bool(agreed.get("has_owner"))}  # fmt: skip
        if old["has_frequency"] is not None:  # ``None``: العقد وقت التشغيل بلا دورية
            facts["has_frequency"] = has["frequency"]
        if any(old[name] != value for name, value in facts.items()):
            return True
    return False


def _links_changed(
    conn: Connection, subject: Subject, reader: Reader, seen: set[str], record: DecisionRecord,
    links: Sequence[tuple[str, str]],
) -> bool:  # fmt: skip
    then = {(p["practice"], c) for p in record.inputs["practices"] for c in p["linked_node_codes"]}
    changed = then ^ set(links)
    if not changed:
        return False
    units = {p["practice"]: p.get("unit_id") for p in record.inputs["practices"]}
    if any(practice not in units for practice, _ in changed):
        # ممارسة ليست في التشغيل: تغيّر النتيجة إن كانت الآن قائمة، ولا تغيّرها إن بقيت خارجه.
        ids = unit_ids(conn)
        for practice, unit in practice_units(current_graph(conn, subject.tenant_id)).items():
            units.setdefault(practice, None if unit not in ids else str(ids[unit]))
    return any(_visible(reader, seen, units[p], c) for p, c in changed if p in units)


def _rejected(
    conn: Connection, reader: Reader, seen: set[str], framework_id: UUID, record: DecisionRecord
) -> bool:
    refused = set(assessments.rejections(conn, framework_id))
    return bool(refused) and any(
        (p["practice"], c) in refused and _visible(reader, seen, p.get("unit_id"), c)
        for p in record.inputs["practices"] for c in p["candidate_node_codes"])  # fmt: skip


def _visible(reader: Reader, seen: set[str], unit: str | None, code: str) -> bool:
    """كما تُعرض الروابط: من معيار البند، أو من وحدة الممارسة."""
    return reader.keys is None or code in seen or reader.unit(unit)

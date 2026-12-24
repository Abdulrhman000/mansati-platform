"""صندوق الاعتماد (C30، T-211؛ DS-08.R001): ما ينتظر قرار القارئ هو، من كل سياق بقاعدته.

لا قرار هنا ولا اعتماد جماعي: كل عنصر بنوعه ومعرّفه، والبت في مساره القائم بصلاحيته وفصل مهامه.
``own`` عدد ما للقارئ منحة قراره ويمنعه فصل المهام، فيقرره غيره.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.cockpit.base import Ports, section
from app.policy.api import Awaiting, Subject
from app.shared.tenancy import Connection

SHOWN = 50
"""حد عرض لكل نوع كحدود القوائم الأخرى، لا إعداد جهة؛ ``total`` العدد كله."""
KINDS = {
    "evidence": "أدلة بانتظار الاعتماد", "evidence_conflict": "تعارض أرقام معتمدة",
    "draft": "مسودات بانتظار المراجعة", "proposal": "مقترحات استشارية",
    "agent_build": "فرق وكلاء بانتظار الاعتماد", "promotion_request": "طلبات ترقية وكلاء",
    "agent_notice": "اقتراحات تخفيض أو إيقاف وكلاء", "roi_entry": "قيود وفر بانتظار الاعتماد",
    "roi_reference": "مراجع قياس بانتظار الاعتماد",
}  # fmt: skip
NOT_COVERED = [
    "قرارات مسارات التصفير وقواعد الفرز", "سياسات النضج والبحث والتطوير ومصفوفة السجل",
    "روابط سلاسل المؤشرات وإقرارات عدم استعمال نموذج", "القاموس والدروس والملفات القيادية",
    "ربط المستخدمين بوظائفهم", "مراجعات المراجع ونشر الأطر", "وجهة تصدير سجل التدقيق",
]  # fmt: skip


def inbox(ports: Ports, conn: Connection, subject: Subject) -> dict[str, Any]:
    def one(service: Any, name: str = "awaiting") -> Callable[[], Awaiting]:
        return lambda: getattr(service, name)(conn, subject)

    def part(service: Any, key: str) -> Callable[[], Awaiting]:
        return lambda: service.awaiting(conn, subject)[key]

    p = ports
    sources: dict[str, tuple[Any, Callable[[], Awaiting]]] = {
        "evidence": (p.evidence, one(p.evidence)),
        "evidence_conflict": (p.evidence, one(p.evidence, "awaiting_conflicts")),
        "draft": (p.drafting, one(p.drafting)),
        "proposal": (p.advisor, one(p.advisor)),
        "agent_build": (p.studio, one(p.studio)),
        "promotion_request": (p.maturity, part(p.maturity, "promotions")),
        "agent_notice": (p.maturity, part(p.maturity, "notices")),
        "roi_entry": (p.ledger, part(p.ledger, "entries")),
        "roi_reference": (p.ledger, part(p.ledger, "references")),
    }  # fmt: skip
    groups = [{"kind": kind, "title_ar": KINDS[kind], "total": None, "own": 0, "items": [],
               **section(lambda read=read: _shown(read()), service)}  # type: ignore[misc]
              for kind, (service, read) in sources.items()]  # fmt: skip
    return {"groups": groups, "shown_per_group": SHOWN, "not_covered_ar": NOT_COVERED}


def _shown(found: Awaiting) -> dict[str, Any]:
    rows = sorted(found.items, key=lambda i: (i["since"], i["id"]))
    return {"total": len(rows), "own": found.own, "items": rows[:SHOWN]}

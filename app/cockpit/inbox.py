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
    "series_link": "ربط سلاسل المؤشرات بالإجراءات",
    "no_model_statement": "إقرارات عدم استعمال نموذج",
    "zb_decision": "مسارات خطوات الإجراءات", "zb_ruleset": "قواعد الفرز",
    "maturity_policy": "سياسة نضج الوكلاء", "rnd_policy": "سياسة البحث والتطوير",
    "register_matrix": "مصفوفة السجل", "lexicon": "مصطلحات القاموس المؤسسي",
    "lesson": "الدروس المستفادة", "persona": "الملفات القيادية",
    "position_link": "ربط المستخدمين بوظائفهم", "position_ending": "إنهاء ربط وظيفي",
    "reference_review": "طبعات جديدة للمراجع", "framework_draft": "أطر جاهزة للنشر",
    "siem_destination": "وجهة تصدير سجل التدقيق",
    "retention_policy": "مدد الاحتفاظ بالبيانات",
    "retention_run": "حذف بيانات مضت مدتها",
    "tenant_exit": "تصدير بيانات الجهة أو حذفها",
}  # fmt: skip
NOT_COVERED = [
    "تجميد خط أساس إجراء: مسودته بلا علامة تقديم فلا يُعرف أن محررها انتهى، ولا شاشة له بعد",
    "نشر فريق وكلاء اكتملت موافقاته: تنفيذ لا قرار، ولا شاشة له بعد",
    "تكييف خطة فريق كتبه نموذج: قبوله لمحرر الخطة قبل تقديمها، ولا شاشة له بعد",
    "مراجعة بنود إطار مستخرجة من دليله: عمل على المسودة في شاشة الأطر، وتظهر هنا حين تصلح للنشر",
    "تأكيد دليل أُوقف احتسابه بعد تغيّر بنده: من شاشة الدليل نفسه",
    "الروابط المقترحة بين البنود، وجوانب كفاءة المؤشر التي يحكم فيها إنسان: من نتائج شاشة الفجوات",
    "دراسات البحث والتطوير: طلب البناء والإغلاق من شاشتها، وإدخال أرقام الأثر بلا شاشة بعد",
]
"""ما ينتظر إنساناً وليس قرار معتمد مستقل، بسببه ومكانه."""


def inbox(ports: Ports, conn: Connection, subject: Subject) -> dict[str, Any]:
    def one(service: Any, name: str = "awaiting") -> Callable[[], Awaiting]:
        return lambda: getattr(service, name)(conn, subject)

    read_once: dict[int, dict[str, Awaiting]] = {}

    def part(service: Any, key: str) -> Callable[[], Awaiting]:
        """قسم من قراءة واحدة لخدمة ترد أنواعاً عدة."""

        def read() -> Awaiting:
            if id(service) not in read_once:
                read_once[id(service)] = service.awaiting(conn, subject)
            return read_once[id(service)][key]

        return read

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
        "series_link": (p.ledger, part(p.ledger, "series_links")),
        "no_model_statement": (p.ledger, part(p.ledger, "statements")),
        "zb_decision": (p.triage, part(p.triage, "decisions")),
        "zb_ruleset": (p.triage, part(p.triage, "rulesets")),
        "maturity_policy": (p.maturity_policy, one(p.maturity_policy)),
        "rnd_policy": (p.rnd_policy, one(p.rnd_policy)),
        "register_matrix": (p.register, one(p.register)),
        **{k: (p.knowledge, part(p.knowledge, k)) for k in ("lexicon", "lesson", "persona")},
        "position_link": (p.holders, part(p.holders, "links")),
        "position_ending": (p.holders, part(p.holders, "endings")),
        "reference_review": (p.frameworks, part(p.frameworks, "reviews")),
        "framework_draft": (p.frameworks, part(p.frameworks, "drafts")),
        "siem_destination": (p.siem, one(p.siem)),
        "retention_policy": (p.retention, part(p.retention, "policies")),
        "retention_run": (p.retention, part(p.retention, "runs")),
        "tenant_exit": (p.tenant_exit, one(p.tenant_exit)),
    }  # fmt: skip
    groups = [{"kind": kind, "title_ar": KINDS[kind], "total": None, "own": 0, "items": [],
               **section(lambda read=read: _shown(read()), service)}  # type: ignore[misc]
              for kind, (service, read) in sources.items()]  # fmt: skip
    return {"groups": groups, "shown_per_group": SHOWN, "not_covered_ar": NOT_COVERED}


def _shown(found: Awaiting) -> dict[str, Any]:
    rows = sorted(found.items, key=lambda i: (i["since"], i["id"]))
    return {"total": len(rows), "own": found.own, "items": rows[:SHOWN]}

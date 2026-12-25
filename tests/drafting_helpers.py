"""مساعدات اختبارات الصياغة (T-111): خدمة على بوابة النماذج الحقيقية بنقل مبرمج بلا شبكة، ومخرج
نموذج صالح من أدلة السياق الفعلي، وتشغيل مهمتها في العامل."""

from __future__ import annotations

import copy
import json
from datetime import timedelta

from app.audit.jobs import REGISTRY, JobWorker
from app.drafting import jobs
from app.drafting.base import DraftSettings, Ports
from app.drafting.critic import TASK_TYPE as CRITIC_TASK
from app.drafting.service import DraftingService
from app.evidence.api import LedgerLookup
from app.identity.api import TenantMarkets
from app.model_gateway.caps import ConfigCapSource
from app.model_gateway.routing import parse_routing
from app.model_gateway.transport import HttpTransport
from tests.evidence_helpers import T0
from tests.integration.test_events_pg import JOBS, LICENCE, Clock, drain
from tests.unit.test_model_gateway import CHAIN_PUB_LOCAL, Harness, Scripted
from tests.unit.test_model_gateway_adapters import ok_body
from tests.unit.test_model_gateway_routing import document


class Model:
    """نقل المحول المحلي: ``reply`` دالة من السياق المرسل إلى مخرج، أو استثناء. طلبات الناقد
    (T-112) تُعرف بحدّها، ولها قائمتها ``critic_calls`` ومجيبها ``critic`` (بلا ملاحظات افتراضاً)."""

    def __init__(self, reply, critic=None):
        self.reply, self.calls = reply, []
        self.critic, self.critic_calls = critic or (lambda sent: {"notes": []}), []

    def post_json(self, url, body, headers, timeout):
        user = body["messages"][-1]["content"]
        context = json.loads(user.split("\n", 1)[1].rsplit("\n", 1)[0])
        if user.startswith("<critique_text>"):
            self.critic_calls.append(body)
            out = self.critic(context)
        else:
            self.calls.append(body)
            out = self.reply(context)
        if isinstance(out, Exception):
            raise out
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        return json.loads(ok_body(text))


def output(context, **changes):
    """مخرج يجتاز البوابات: ادعاء وجود، وجملة واقعة، والرقم الأول من كل مؤشر بوسمه."""
    items = context["approved_evidence"]
    ids = [e["id"] for e in items]
    text = "تتوفر وثيقة للبند [[CL:C1]]."
    for e in items:
        if e["kpi"]:
            value = e["kpi"]["values"][-1]["value"]
            text += f"\nسجل المؤشر القيمة {value} [[EV:{e['id']}]]."
    return {
        "summary_ar": "تتوفر وثيقة للبند [[CL:C1]].",
        "claims": [{"key": "C1", "statement_ar": "تتوفر وثيقة للبند", "evidence": ids,
                    "entity_wide": False, "assessment_ar": "الوثيقة موجودة",
                    "recommendation_ar": "إضافة مؤشر يقيس العمل بالوثيقة"}],
        "reasoning": [{"text_ar": "الدليل المرفق وثيقة للبند", "refs": ["CL:C1", f"EV:{ids[0]}"]}],
        "text_ar": text, **changes,
    }  # fmt: skip


def _routing(endpoint=None, timeout=30):
    """توجيه الاختبار، ومعه نوع الناقد بسلسلة الصياغة نفسها. ``endpoint`` عنوان المحول المحلي."""
    doc = document()
    if endpoint is not None:
        doc["adapters"]["local"]["endpoint"] = endpoint
    doc["task_types"]["draft_subcriterion"]["timeout_seconds"] = timeout
    route = doc["task_types"]["draft_subcriterion"]
    route["fallback_chain"] = CHAIN_PUB_LOCAL
    doc["task_types"][CRITIC_TASK] = copy.deepcopy(route)
    return parse_routing(doc, "development")


def drafting(database, world, reply=output, critic=None, stub=None, **ports):
    """يعيد (الخدمة، النقل المحلي، حزمة البوابة). ``stub`` (``ModelStub``) يحل محل النقل المبرمج
    بنقل HTTP الحقيقي إلى خادم قائم، بمهلة ثانية واحدة."""
    if stub is None:
        model, config = Model(reply, critic), _routing()
    else:
        model = HttpTransport(max_response_bytes=10**6, allow_insecure_http=True)
        config = _routing(stub.endpoint, 1)
    caps = ConfigCapSource(timedelta(hours=24), 10**6, 10**6, 10**6)
    harness = Harness(config, caps=caps, local=model, pub=Scripted(ok_body("{}")))
    wired = {"org": world.get("org_service"), "gaps": world.get("gaps"),
             "gateway": harness.gateway, "connect": database.app_conn,
             "licences": LICENCE, **ports}  # fmt: skip
    built = Ports(world["svc"], LedgerLookup(database.app_conn), TenantMarkets(database.app),
                  **wired)  # fmt: skip
    clock = world.setdefault("clock", Clock(T0))
    return DraftingService(built, DraftSettings.from_defaults(), clock=clock), model, harness


def work(database, world, service, provider=None):
    """ينفذ مهام الطابور المستحقة الآن بعامل حقيقي. ``provider`` بدل الخدمة الجاهزة."""
    jobs.configure(provider or (lambda: service))
    worker = JobWorker(database.app_conn, REGISTRY, JOBS, licensing=LICENCE, worker_id="w-draft",
                       clock=world["clock"])  # fmt: skip
    try:
        return drain(worker)
    finally:
        worker.close()
        jobs.configure(None)

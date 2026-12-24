"""مقترح إطار من وثيقة عبر بوابة النماذج (C3 «استخراج ``llm_assisted`` يُراجع بنداً ببند»، C9؛
DS-03.R027، DS-06.R002).

- **المنفذ** ``Extractor``: نص الوثيقة ← ``Proposal`` (نص النموذج، أو «معلق»، أو «مرفوض» برمز).
  ``GatewayExtractor`` ينفذه بـ ``ModelGateway.generate`` بنوع المهمة ``framework_extraction`` داخل
  مهمة الطابور (``jobs.py``، Q-263)، وهو ليس في عقد ``model-invocation`` 1.1.0 بعد (مقترح 1.2.0)،
  فلا يُوصَل حتى يُضم (``gateway_ready``)؛ الاختبارات تحقن بديلاً. رفض البوابة بالسياسة (التصنيف،
  أو G2، أو الحاجز، أو السقف) يصير «مرفوضاً» برمزه: لا تُعاد المحاولة لأن الانتظار لا يغيّره.
- **القراءة** (``parse_proposal``) حتمية: JSON بقائمة ``nodes``، وكل بند يمر بفحوص سطر البنود نفسها
  (``xlsx.read_row``) وبفحص البنية. المقبول يصير عقداً ``llm_assisted`` بحالة ``pending``: لا نشر حتى
  يقبل إنسان كل بند (CLAUDE.md §3.2)، والأوزان تُصحَّح في المراجعة.
- الموجّه ثابت في الكود (لا يُعدَّل وقت التشغيل، CLAUDE.md §3.3)، ويطلب العناوين كما في الوثيقة.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from app.framework.issues import Issue
from app.framework.model import Node, check_structure
from app.framework.xlsx import node_of, read_row

TASK_TYPE = "framework_extraction"
SHEET = "مقترح النموذج"
_FIELDS = ("code", "title_ar", "title_en", "kind", "parent_code", "weight", "clause_ref")
SYSTEM_PROMPT = (
    "أنت مساعد يستخرج بنية إطار تقييم مؤسسي من نص وثيقة. أعد JSON فقط بالشكل: "
    '{"nodes": [{"code": "1.1", "title_ar": "...", "kind": "criterion", "parent_code": "1", '
    '"weight": "20"}]}. القيم المسموحة لـ kind: dimension و criterion و subcriterion و requirement '
    "و accelerator و outcome. انقل العناوين كما وردت في الوثيقة حرفياً دون صياغة جديدة، ولا تضف "
    "بنداً غير موجود فيها. إن لم تذكر الوثيقة وزناً فاترك weight فارغاً (null) ولا تقدّر وزناً."
)


@dataclass(frozen=True)
class Proposal:
    status: Literal["generated", "drafting_pending", "refused"]
    text: str | None
    invocation_id: UUID | None = None
    message: str | None = None
    retry_after: datetime | None = None
    code: str | None = None
    """رمز الرفض بالسياسة (``refused``)، مثل ``no_eligible_adapter``."""


Heartbeat = Callable[[], object]


class Extractor(Protocol):
    def propose(
        self, text: str, framework_type: str, classification: str, tenant_id: UUID, *,
        heartbeat: Heartbeat | None = None,
    ) -> Proposal: ...  # fmt: skip


class Gateway(Protocol):
    """``ModelGateway.generate`` من ``app.model_gateway.api``."""

    def generate(self, task_type: str, messages: Any, max_tokens: int, data_classification: Any,
                 register: str | None, *, ctx: Any) -> Any: ...  # fmt: skip


@dataclass(frozen=True)
class GatewayExtractor:
    gateway: Gateway
    max_tokens: int

    def propose(
        self, text: str, framework_type: str, classification: str, tenant_id: UUID, *,
        heartbeat: Heartbeat | None = None,
    ) -> Proposal:  # fmt: skip
        from app.model_gateway.api import CallContext, GatewayError, TokenCapReached

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"نوع الإطار: {framework_type}\n\n{text}"},
        ]
        try:
            ctx = CallContext(tenant_id, agent_id=None, procedure_id=None,  # إطار مرجعي
                              heartbeat=heartbeat)  # fmt: skip
            result = self.gateway.generate(TASK_TYPE, messages, self.max_tokens, classification,
                                           None, ctx=ctx)  # fmt: skip
        except GatewayError as exc:
            return Proposal("refused", None, code=exc.reason)
        except TokenCapReached:
            return Proposal("refused", None, code="token_cap_reached")
        return Proposal(result.status, result.text, result.invocation_id, result.message,
                        result.retry_after)  # fmt: skip


def gateway_ready() -> bool:
    """هل يضم عقد ``model-invocation`` نوع المهمة؟ لا استدعاء لنوع خارج العقد."""
    from app.shared.contracts import load_schema

    enum = load_schema("model-invocation")["properties"]["task_type"]["enum"]
    return TASK_TYPE in enum


def _json(text: str) -> Any:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no object")
    return json.loads(text[start : end + 1])


def parse_proposal(text: str, max_depth: int) -> tuple[list[Node], list[Issue]]:
    """نص النموذج ← عقد مقترحة بحالة ``pending``، أو أخطاء برقم البند في المقترح."""
    try:
        data = _json(text)
        items = data["nodes"]
        if not isinstance(items, list) or not items:
            raise ValueError("no nodes")
    except (ValueError, KeyError, TypeError, RecursionError):
        return [], [Issue(SHEET, 0, "unreadable_proposal",
                          "تعذّرت قراءة مقترح النموذج بنيةً للإطار؛ لم يُكتب شيء")]  # fmt: skip
    issues: list[Issue] = []
    nodes: list[Node] = []
    for index, item in enumerate(items, start=1):
        texts = _texts(item)
        row = None if texts is None else read_row("nodes", texts, index, issues, SHEET)
        if texts is None:
            issues.append(Issue(SHEET, index, "invalid_item", "البند ليس كائناً بحقول نصية"))
        if row is not None:
            nodes.append(replace(node_of(row, index), llm_assisted=True, review_status="pending"))
    if not issues:
        issues = check_structure(nodes, max_depth, {n.code: n.ordinal for n in nodes})
        issues = [replace(i, sheet=SHEET) for i in issues]
    return nodes, issues


def _texts(item: Any) -> Mapping[str, str | None] | None:
    if not isinstance(item, Mapping):
        return None
    out: dict[str, str | None] = {}
    for name in _FIELDS:
        value = item.get(name)
        if value is not None and not isinstance(value, (str, int, float)):
            return None
        out[name] = None if value is None else str(value)
        if any(c == "\x00" or "\ud800" <= c <= "\udfff" for c in out[name] or ""):
            return None  # محرف لا يُحفظ في القاعدة ولا في UTF-8
    return out

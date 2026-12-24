"""أمر ``run`` لأداة G2: فقرات × سجلات × مرشحين ← CSV للمراجع البشري (T-010؛ DS-05.R007، P-09).

- **النص العام وحده:** كل فقرة في ملف المدخلات تحمل ``"classification": "public"``، وإلا يُرفض الملف
  كاملاً قبل أي استدعاء (``NotPublic``). البوابة نفسها تستدعي ``probe`` بتصنيف ``public``.
- **كل مرشح بعينه:** ``ModelGateway.probe`` بنوع المهمة ``g2_evaluation``، فيُتجاوز شرط
  ``g2_certified`` وحده (هو ما يُقاس) وتبقى الرخصة والاعتماد السيادي والسقف والقاطع والحواجز والسجل.
- **الموجّه ثابت في الكود** (CLAUDE.md §3.3): وصف السجل من DS-05.R001 و DS-05.R006 و C26، ومنع إضافة
  أي رقم أو معلومة غير موجودة في الفقرة (CLAUDE.md §3.1).
- **الرفض لمرشح** (اعتماد سيادي، أو سقف، أو حاجز، أو تعذر) يُكتب صفاً برمزه وبلا نص؛ المراجع لا يقيّمه
  و ``certify`` يحسبه فقرة لم تنجح. رفض الرخصة يوقف التشغيل كله.
- **أعمدة المعيار** فارغة يملؤها المراجع: معايير mvp-acceptance A4 الخمسة (DS-05 لا يعرّف معياراً).
"""

from __future__ import annotations

import csv
import json
import re
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from uuid import UUID

from app.audit.api import Actor
from app.model_gateway.adapters import Message
from app.model_gateway.interface import CallContext, GatewayError, GenerationResult
from app.model_gateway.routing import ChainEntry, RoutingConfig

TASK_TYPE = "g2_evaluation"
PARAGRAPHS_PATH = Path(__file__).with_name("paragraphs.json")
G2_ACTOR = Actor(type="system", id="model_gateway.g2")

# سجلات الجمهور: audience_level في C26 (02-component-specs)، والوصف من DS-05.R001 و DS-05.R006.
REGISTERS: dict[str, str] = {
    "top_leadership": (
        "القيادة العليا وملفات الجوائز والرقابة: لغة مستشار مؤسسي رصينة ومؤنسنة، تحترم المصطلحات "
        "الإدارية المعتمدة في القطاع الحكومي، بليغة وخالية من الحشو."
    ),
    "department_head": (
        "مدير إدارة: لغة مؤسسية رصينة وعملية، تختصر المقدمات وتبرز ما يخص إدارته وما يُطلب منها."
    ),
    "executive_staff": (
        "موظف تنفيذي: خطاب زميل ومساعد، ودي وعملي وتعاوني بلغة فريق العمل اليومية، يختصر المقدمات."
    ),
    "customer": (
        "متعامل: خطاب موظف خدمة إنساني دافئ ومبسط ومباشر، يشرح الخطوات بوضوح بلا مصطلحات تقنية، "
        "ويتعاطف مع استعجال المتعامل."
    ),
}
SYSTEM_PROMPT = (
    "أعد صياغة الفقرة التي يرسلها المستخدم بالعربية للجمهور التالي:\n{register}\n"
    "حافظ على المعنى كاملاً، ولا تضف رقماً أو اسماً أو معلومة ليست في الفقرة، "
    "وادخل في صلب الموضوع بلا عبارات افتتاحية أو ختامية آلية. أعد الفقرة المعاد صياغتها وحدها."
)
# معيار المراجع: mvp-acceptance A4 (Rubric خماسي)، بأسمائه كما وردت.
RUBRIC = ("الدقة", "الإسناد", "الأسلوب المؤسسي", "الاتساق", "الوضوح")
NOTES = "ملاحظات المراجع"
COLUMNS = (
    "paragraph_id",
    "register",
    "adapter",
    "model",
    "status",
    "source_text",
    "output",
    "latency_ms",
    "input_tokens",
    "output_tokens",
    *RUBRIC,
    NOTES,
)
_ID = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _cell(text: str) -> str:
    """نص النموذج غير موثوق: بادئة ' تمنع تفسيره صيغة في جداول البيانات (CSV injection)."""
    return "'" + text if text.startswith(_FORMULA_START) else text


class G2InputError(ValueError):
    """ملف فقرات أو سجل أو مرشح غير صالح: لا استدعاء."""


class NotPublic(G2InputError):
    """فقرة غير موسومة ``public``: أداة G2 لا ترسل غيرها."""


@dataclass(frozen=True)
class Paragraph:
    id: str
    text: str


@dataclass(frozen=True)
class Row:
    paragraph: Paragraph
    register: str
    entry: ChainEntry
    status: str
    output: str
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None


class Prober(Protocol):
    routing: RoutingConfig

    def probe(
        self,
        entry: ChainEntry,
        messages: Sequence[Message],
        max_tokens: int,
        register: str,
        *,
        ctx: CallContext,
        task_type: str = ...,
    ) -> GenerationResult: ...


def load_paragraphs(path: Path) -> list[Paragraph]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise G2InputError(f"تعذرت قراءة ملف الفقرات: {path.name}") from exc
    if not isinstance(document, list) or not document:
        raise G2InputError("ملف الفقرات قائمة غير فارغة")
    paragraphs: list[Paragraph] = []
    for index, item in enumerate(document):
        if not isinstance(item, dict):
            raise G2InputError(f"الفقرة {index}: يجب أن تكون كائناً")
        if item.get("classification") != "public":
            raise NotPublic(f"الفقرة {index}: غير موسومة public؛ لا يُرسل إلا نص عام")
        pid, text = item.get("id"), item.get("text")
        if not isinstance(pid, str) or not _ID.match(pid):
            raise G2InputError(f"الفقرة {index}: معرّف غير صالح")
        if not isinstance(text, str) or not text.strip():
            raise G2InputError(f"الفقرة {pid}: نص فارغ")
        if any(p.id == pid for p in paragraphs):
            raise G2InputError(f"معرّف فقرة مكرر: {pid}")
        paragraphs.append(Paragraph(pid, text.strip()))
    return paragraphs


def select_registers(names: Iterable[str] | None) -> list[str]:
    chosen = list(REGISTERS) if names is None else list(dict.fromkeys(names))
    unknown = sorted(set(chosen) - set(REGISTERS))
    if unknown or not chosen:
        raise G2InputError(f"سجل غير معروف: {', '.join(unknown)}؛ المعروف: {', '.join(REGISTERS)}")
    return chosen


def select_candidates(routing: RoutingConfig, names: Iterable[str] | None) -> list[ChainEntry]:
    """``adapter/model``؛ بلا اختيار ← كل زوج معرّف في ملف التوجيه."""
    known = routing.candidates()
    if names is None:
        return known
    chosen: list[ChainEntry] = []
    for name in dict.fromkeys(names):
        adapter, _, model = name.partition("/")
        entry = ChainEntry(adapter, model)
        if entry not in known:
            raise G2InputError(f"مرشح غير معرّف في ملف التوجيه: {name}")
        chosen.append(entry)
    if not chosen:
        raise G2InputError("لا مرشح")
    return chosen


def messages_for(paragraph: Paragraph, register: str) -> list[Message]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT.format(register=REGISTERS[register])},
        {"role": "user", "content": paragraph.text},
    ]


def run_matrix(
    gateway: Prober,
    paragraphs: Sequence[Paragraph],
    registers: Sequence[str],
    candidates: Sequence[ChainEntry],
    *,
    tenant_id: UUID,
    max_tokens: int,
    monotonic: Callable[[], float] = time.monotonic,
) -> list[Row]:
    """كل مرشح × سجل × فقرة بالترتيب. ``LicenseDenied`` يمر إلى المستدعي فيوقف التشغيل."""
    ctx = CallContext(tenant_id, actor=G2_ACTOR, agent_id=None, procedure_id=None)  # تقييم النموذج
    rows: list[Row] = []
    for entry in candidates:
        for register in registers:
            for paragraph in paragraphs:
                tick = monotonic()
                try:
                    result = gateway.probe(
                        entry,
                        messages_for(paragraph, register),
                        max_tokens,
                        register,
                        ctx=ctx,
                        task_type=TASK_TYPE,
                    )
                except GatewayError as exc:
                    rows.append(Row(paragraph, register, entry, exc.code, "", None, None, None))
                    continue
                latency = max(0, round((monotonic() - tick) * 1000))
                rows.append(
                    Row(
                        paragraph,
                        register,
                        entry,
                        result.status,
                        result.text or "",
                        latency,
                        result.input_tokens,
                        result.output_tokens,
                    )
                )
    return rows


def write_csv(rows: Iterable[Row], path: Path) -> None:
    """UTF-8 بعلامة BOM كي يعرض Excel العربية؛ أعمدة المعيار فارغة للمراجع."""
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow(
                [
                    row.paragraph.id,
                    row.register,
                    row.entry.adapter,
                    row.entry.model,
                    row.status,
                    row.paragraph.text,
                    _cell(row.output),
                    "" if row.latency_ms is None else row.latency_ms,
                    "" if row.input_tokens is None else row.input_tokens,
                    "" if row.output_tokens is None else row.output_tokens,
                    *([""] * (len(RUBRIC) + 1)),
                ]
            )

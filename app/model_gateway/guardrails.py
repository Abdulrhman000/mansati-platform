"""حواجز المدخلات والمخرجات في البوابة (C9، T-025b؛ DS-11.R002، DS-11.R003).

قواعد حتمية فقط، بلا مصنفات تعلم آلي ولا مكتبات جديدة:

- **المدخلات (قبل الرخصة وأي استدعاء):** مجموع أحرف المحتوى ≤ ``max_input_chars``، وعدد الرسائل ≤
  ``max_messages`` (حدود المحتوى، الدفاع المعماري في V1.0 وفق السجل K-22). الإخفاء قبل
  ``hosted_public`` في ``pii.py``.
- **المخرجات (بعد كل رد):** طول النص ≤ ``max_output_chars``؛ ورد محول ``hosted_public`` لا يحمل أي
  نمط بيانات شخصية مكشوف (كل ما أُرسل إليه مخفى، فظهور نمط فيه تسرب أو اختلاق).

الرفض ``GuardrailRefused`` رفض سياسة برمز ثابت، لا "الصياغة معلقة": الانتظار لا يصلحه.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.model_gateway.adapters import Message
from app.model_gateway.interface import GatewayError
from app.model_gateway.invocations import OutputViolation
from app.model_gateway.pii import find_pii
from app.shared.config import Setting, load_defaults


class GuardrailRefused(GatewayError):
    """رفض حاجز: ``input_too_large`` أو ``too_many_messages`` أو ``output_too_large`` أو
    ``output_pii_leak``."""


@dataclass(frozen=True)
class GuardrailSettings:
    max_input_chars: int
    max_messages: int
    max_output_chars: int

    def __post_init__(self) -> None:
        if min(self.max_input_chars, self.max_messages, self.max_output_chars) < 1:
            raise ValueError("حدود الحواجز يجب أن تكون موجبة")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> GuardrailSettings:
        settings = load_defaults() if settings is None else settings

        def value(key: str) -> int:
            return int(settings[f"model_gateway.guardrails.{key}"].value)

        return cls(value("max_input_chars"), value("max_messages"), value("max_output_chars"))


def check_input(messages: Sequence[Message], settings: GuardrailSettings) -> None:
    if len(messages) > settings.max_messages:
        raise GuardrailRefused("too_many_messages")
    if sum(len(m["content"]) for m in messages) > settings.max_input_chars:
        raise GuardrailRefused("input_too_large")


def output_violation(
    text: str, settings: GuardrailSettings, *, hosted: bool
) -> OutputViolation | None:
    """رمز المخالفة أو ``None``؛ المستدعي يسجل الاستدعاء ثم يرفض."""
    if len(text) > settings.max_output_chars:
        return "output_too_large"
    if hosted and find_pii(text):
        return "output_pii_leak"
    return None

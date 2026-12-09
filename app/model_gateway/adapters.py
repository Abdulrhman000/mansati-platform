"""محولات النماذج: بروتوكول واحد بصيغة OpenAI Chat Completions، ومحول ``mock`` (C9، T-009b).

DS-10.R002: واجهة موحدة مع احترام خصائص كل نموذج؛ ``reasoning_effort`` لا يُرسل إلا لنموذج صرّح
إعداده بدعمه (``supports_reasoning_effort``)، فلا تُفترض قدرة لم تُكتشف.

الفئات الثلاث البعيدة (``local`` و ``sovereign_private`` و ``hosted_public``) تتكلم البروتوكول نفسه
عبر ``HttpTransport``؛ الفرق بينها في قواعد التوجيه (``gateway.py``) لا في النقل.

**الأسرار (CLAUDE.md §3.8):** المفتاح يُقرأ عند بناء المحول من متغير البيئة أو ملف سر Compose المسمى
في التوجيه، ويُحفظ في ``Secret`` لا يظهر في ``repr`` ولا في السجلات ولا في الأخطاء. مصدر مسمى لا قيمة
له ← ``AdapterConfigError`` (فشل مغلق، لا استدعاء بلا مفتاح).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.model_gateway.routing import AdapterClass, AdapterSpec, ModelSpec, RoutingConfig
from app.model_gateway.transport import AdapterError, HttpTransport, Transport

Message = Mapping[str, str]


class AdapterConfigError(ValueError):
    """مصدر مفتاح مسمى في التوجيه بلا قيمة."""


class Secret:
    """قيمة سرية لا تظهر في ``repr`` ولا ``str``."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret(***)"

    __str__ = __repr__


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int | None
    output_tokens: int | None


class Adapter(Protocol):
    spec: AdapterSpec

    def complete(
        self,
        model: ModelSpec,
        messages: Sequence[Message],
        max_tokens: int,
        reasoning_effort: str,
        timeout: float,
    ) -> Completion: ...


def _token_count(usage: Mapping[str, Any], name: str) -> int | None:
    value = usage.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def parse_completion(document: Mapping[str, Any]) -> Completion:
    """``choices[0].message.content`` نصاً، و ``usage`` إن وُجد. غير ذلك ← ``bad_response``."""
    choices = document.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise AdapterError("bad_response")
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise AdapterError("bad_response")
    usage = document.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    return Completion(
        content, _token_count(usage, "prompt_tokens"), _token_count(usage, "completion_tokens")
    )


class OpenAICompatibleAdapter:
    def __init__(self, spec: AdapterSpec, transport: Transport, api_key: Secret | None) -> None:
        if spec.endpoint is None:
            raise AdapterConfigError(f"المحول {spec.name} بلا عنوان")
        self.spec = spec
        self._transport = transport
        self._api_key = api_key

    def __repr__(self) -> str:
        return f"OpenAICompatibleAdapter({self.spec.name!r}, {self.spec.adapter_class.value})"

    def complete(
        self,
        model: ModelSpec,
        messages: Sequence[Message],
        max_tokens: int,
        reasoning_effort: str,
        timeout: float,
    ) -> Completion:
        body: dict[str, Any] = {
            "model": model.name,
            "messages": [dict(m) for m in messages],
            "max_tokens": max_tokens,
            "stream": False,
        }
        if model.supports_reasoning_effort:
            body["reasoning_effort"] = reasoning_effort
        headers = {}
        if self._api_key is not None:
            headers["Authorization"] = f"Bearer {self._api_key.reveal()}"
        url = f"{self.spec.endpoint}/chat/completions"
        return parse_completion(self._transport.post_json(url, body, headers, timeout))


MockScript = Callable[[ModelSpec, Sequence[Message], int], Completion]


def _echo(model: ModelSpec, messages: Sequence[Message], max_tokens: int) -> Completion:
    words = sum(len(m.get("content", "").split()) for m in messages)
    text = "نص تجريبي حتمي من محول mock"
    return Completion(text, words, min(len(text.split()), max_tokens))


class MockAdapter:
    """محول حتمي بلا شبكة للاختبار والتطوير. ``script`` يحدد الرد أو يرفع ``AdapterError``."""

    def __init__(self, spec: AdapterSpec, script: MockScript = _echo) -> None:
        self.spec = spec
        self._script = script

    def complete(
        self,
        model: ModelSpec,
        messages: Sequence[Message],
        max_tokens: int,
        reasoning_effort: str,
        timeout: float,
    ) -> Completion:
        return self._script(model, messages, max_tokens)


def read_api_key(spec: AdapterSpec, env: Mapping[str, str]) -> Secret | None:
    if spec.api_key_env is not None:
        value = env.get(spec.api_key_env, "")
        if not value:
            raise AdapterConfigError(f"المحول {spec.name}: متغير المفتاح {spec.api_key_env} فارغ")
        return Secret(value)
    if spec.api_key_file is not None:
        try:
            value = Path(spec.api_key_file).read_text(encoding="utf-8").strip()
        except OSError:
            value = ""
        if not value:
            raise AdapterConfigError(f"المحول {spec.name}: ملف المفتاح غير مقروء أو فارغ")
        return Secret(value)
    return None


TransportFactory = Callable[[AdapterSpec], Transport]


def build_adapters(
    config: RoutingConfig,
    *,
    max_response_bytes: int,
    env: Mapping[str, str] | None = None,
    transport_factory: TransportFactory | None = None,
) -> dict[str, Adapter]:
    """محول لكل نقطة في التوجيه. ``transport_factory`` يُحقن في الاختبارات."""
    env = os.environ if env is None else env

    def http(spec: AdapterSpec) -> Transport:
        return HttpTransport(
            max_response_bytes=max_response_bytes, allow_insecure_http=spec.allow_insecure_http
        )

    factory = transport_factory or http
    adapters: dict[str, Adapter] = {}
    for spec in config.adapters.values():
        if spec.adapter_class is AdapterClass.MOCK:
            adapters[spec.name] = MockAdapter(spec)
        else:
            adapters[spec.name] = OpenAICompatibleAdapter(
                spec, factory(spec), read_api_key(spec, env)
            )
    return adapters

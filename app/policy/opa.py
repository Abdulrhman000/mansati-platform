"""محول OPA لنقطة القرار (C21، S10؛ T-018a؛ DS-11.R010): فشل مغلق في كل حالة.

OPA عملية جانبية على الشبكة الداخلية (``compose.yaml``، الصورة المعتمدة في
``04-tech-stack-and-dependencies.md``)، يُستدعى بـ HTTP من المكتبة القياسية (لا مكتبة جديدة):

- **التحميل** (أول قرار، أو بعد قرار غير معرّف): الحزمة تُقرأ ويُتحقق من بصمتها وإصدارها
  (``app/policy/bundle.py``)، ثم تُرفع وحداتها وجداولها إلى OPA (``PUT /v1/policies`` و
  ``PUT /v1/data``)، ثم تُقرأ ثانيةً وتُقارن بما رُفع حرفياً. أي اختلاف ← ``policy_bundle_invalid``.
- **القرار:** ``POST /v1/data/mansati/authz/result`` (و ``capability`` و ``quota`` لقرارات C15؛
  T-018e). نتيجة غير معرّفة (OPA أُعيد تشغيله بلا سياسات) ← إعادة تحميل مرة واحدة ثم
  ``policy_undefined``. إصدار في النتيجة غير المحمَّل ←
  ``policy_version_mismatch``.
- **الأعطال:** OPA غير متاح ← ``policy_unavailable``؛ تجاوز المهلة (``policy.opa.*`` في
  ``config/defaults.toml``) ← ``policy_timeout``؛ رد غير 2xx أو غير JSON أو أكبر من الحد ←
  ``policy_error``؛ لا عنوان مُعدّ ← ``policy_unconfigured``. كلها ``PolicyFailure`` يحولها
  ``authorize()`` إلى رفض بسبب داخلي مميز.
- لا وكيل من البيئة ولا تحويل (نمط ``app/model_gateway/transport.py``)، و ``http`` فقط داخلياً.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote

from app.policy.bundle import Bundle, BundleInvalid, load_bundle
from app.shared.config import load_defaults

URL_ENV = "MANSATI_OPA_URL"
DECISION_PATH = "/v1/data/mansati/authz/result"
QUERIES = frozenset({"authz", "capability", "quota", "attribution", "promotion"})
"""حزم القرار: ``authorize()`` (authz)، و ``capability_check`` و ``quota_check`` (C15؛ T-018e)، ومنع
ازدواج الوفر (C31؛ T-205)."""
DATA_PATH = "/v1/data/mansati/tables"
FAILURE_CODES = frozenset(
    {"policy_unconfigured", "policy_unavailable", "policy_timeout", "policy_error",
     "policy_undefined", "policy_version_mismatch", "policy_bundle_invalid", "policy_log_full"}
)  # fmt: skip
"""``policy_log_full``: القرار لا يتسع له سجل القرارات (``app/policy/decision_log.py``؛ T-018f)."""


class PolicyFailure(Exception):
    """تعذّر القرار. ``code`` من ``FAILURE_CODES``؛ المستدعي يرفض (فشل مغلق)."""

    def __init__(self, code: str) -> None:
        if code not in FAILURE_CODES:  # pragma: no cover - خطأ برمجي
            raise ValueError(code)
        super().__init__(code)
        self.code = code


class PolicyEngine(Protocol):
    def decide(self, document: Mapping[str, Any], query: str = "authz") -> Mapping[str, Any]:
        """نتيجة ``data.mansati.<query>.result`` للمدخل؛ ``query`` من ``QUERIES``."""
        ...


class Opener(Protocol):
    def open(self, fullurl: Any, data: Any = None, timeout: float | None = None) -> Any: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def default_opener() -> Opener:
    opener: Opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    return opener


@dataclass(frozen=True)
class OpaSettings:
    url: str
    decision_timeout_seconds: float
    load_timeout_seconds: float
    max_response_bytes: int

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> OpaSettings:
        url = (os.environ if env is None else env).get(URL_ENV, "").rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise PolicyFailure("policy_unconfigured")
        s = load_defaults()
        return cls(
            url=url,
            decision_timeout_seconds=float(s["policy.opa.decision_timeout_ms"].value) / 1000,
            load_timeout_seconds=float(s["policy.opa.load_timeout_ms"].value) / 1000,
            max_response_bytes=int(s["policy.opa.max_response_bytes"].value),
        )


class OpaEngine:
    def __init__(
        self,
        settings: OpaSettings,
        *,
        bundle_loader: Callable[[], Bundle] = load_bundle,
        opener: Opener | None = None,
    ) -> None:
        self.settings = settings
        self._bundle_loader = bundle_loader
        self._opener = opener if opener is not None else default_opener()
        self._lock = threading.Lock()
        self._loaded: str | None = None

    @property
    def loaded_revision(self) -> str | None:
        return self._loaded

    def decide(self, document: Mapping[str, Any], query: str = "authz") -> Mapping[str, Any]:
        if query not in QUERIES:  # pragma: no cover - خطأ برمجي
            raise ValueError(query)
        expected = self._ensure_loaded()
        result = self._query(document, query)
        if result is None:
            self._invalidate(expected)
            expected = self._ensure_loaded()
            result = self._query(document, query)
            if result is None:
                raise PolicyFailure("policy_undefined")
        if result.get("revision") != expected:
            raise PolicyFailure("policy_version_mismatch")
        return result

    def _query(self, document: Mapping[str, Any], query: str) -> Mapping[str, Any] | None:
        path = DECISION_PATH if query == "authz" else f"/v1/data/mansati/{query}/result"
        body = self._call("POST", path, {"input": document},
                          self.settings.decision_timeout_seconds)  # fmt: skip
        result = _result(body)
        if result is None:
            return None
        if not isinstance(result, dict):
            raise PolicyFailure("policy_error")
        return result

    def _invalidate(self, revision: str) -> None:
        with self._lock:
            if self._loaded == revision:
                self._loaded = None

    def _ensure_loaded(self) -> str:
        with self._lock:
            if self._loaded is None:
                self._loaded = self._load()
            return self._loaded

    def _load(self) -> str:
        try:
            bundle = self._bundle_loader()
        except BundleInvalid as exc:
            raise PolicyFailure("policy_bundle_invalid") from exc
        timeout = self.settings.load_timeout_seconds
        for rel, text in bundle.modules.items():
            path = f"/v1/policies/{quote(rel)}"
            self._call("PUT", path, text, timeout)
            stored = _result(self._call("GET", path, None, timeout))
            if not isinstance(stored, dict) or stored.get("raw") != text:
                raise PolicyFailure("policy_bundle_invalid")
        self._call("PUT", DATA_PATH, dict(bundle.data), timeout)
        if _result(self._call("GET", DATA_PATH, None, timeout)) != bundle.data:
            raise PolicyFailure("policy_bundle_invalid")
        return bundle.revision

    def _call(self, method: str, path: str, payload: object, timeout: float) -> Any:
        if isinstance(payload, str):
            data, kind = payload.encode("utf-8"), "text/plain"
        elif payload is not None:
            data, kind = json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json"
        else:
            data, kind = None, ""
        request = urllib.request.Request(  # noqa: S310 - العنوان من الإعداد ومفحوص المخطط
            self.settings.url + path, data=data, method=method
        )
        if kind:
            request.add_header("Content-Type", kind)
        limit = self.settings.max_response_bytes
        try:
            with self._opener.open(request, timeout=timeout) as response:
                raw = response.read(limit + 1)
        except TimeoutError as exc:
            raise PolicyFailure("policy_timeout") from exc
        except urllib.error.HTTPError as exc:
            raise PolicyFailure("policy_error") from exc
        except urllib.error.URLError as exc:
            code = (
                "policy_timeout" if isinstance(exc.reason, TimeoutError) else "policy_unavailable"
            )
            raise PolicyFailure(code) from exc
        except OSError as exc:
            raise PolicyFailure("policy_unavailable") from exc
        if len(raw) > limit:
            raise PolicyFailure("policy_error")
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise PolicyFailure("policy_error") from exc


def _result(body: Any) -> Any:
    """حقل ``result`` من رد OPA؛ غيابه = غير معرّف (``None``)، ورد ليس كائناً خطأ."""
    if not isinstance(body, dict):
        raise PolicyFailure("policy_error")
    return body.get("result")

"""نقل HTTP لمحولات النماذج بالمكتبة القياسية، بلا SDK لمزود (C9، T-009b؛ DS-10.R009، DS-11.R003).

نمط T-019a (``app/identity/oidc.py``):
- **HTTPS فقط**، عدا محول ``local`` صرّح إعداده بـ ``allow_insecure_http`` (شبكة داخلية معزولة).
- **لا تحويل:** رد 3xx يُرفض (``redirect_refused``) ولا يُتبع إلى عنوان آخر.
- **لا وكيل من البيئة:** ``HTTP_PROXY`` وأخواته تُهمل، فلا يخرج الطلب عبر وسيط لم يُعدّ في التوجيه.
- **مهلة** لكل طلب من ``task_types.*.timeout_seconds``، و**حد لحجم الرد**
  (``model_gateway.http.max_response_bytes``)؛ ما زاد فشل مغلق دون تحليل.
- **الأخطاء** ``AdapterError`` برمز ثابت قصير؛ لا يحمل نص الطلب ولا الرد ولا الترويسات (المفتاح).

النقل يُحقن في المحول، فالاختبارات لا تمس الشبكة؛ و ``HttpTransport`` نفسه يقبل ``opener`` محقوناً.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Any, Protocol


class AdapterError(Exception):
    """فشل استدعاء محول. ``code`` رمز ثابت يُسجَّل في ``model_invocation.error_code``."""

    def __init__(self, code: str, *, timeout: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.timeout = timeout


class Transport(Protocol):
    def post_json(
        self, url: str, body: Mapping[str, Any], headers: Mapping[str, str], timeout: float
    ) -> dict[str, Any]: ...


class Opener(Protocol):
    def open(self, fullurl: Any, data: Any = None, timeout: float | None = None) -> Any: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def default_opener() -> Opener:
    """بلا تحويل، وبلا وكيل من متغيرات البيئة."""
    opener: Opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    return opener


class HttpTransport:
    def __init__(
        self,
        *,
        max_response_bytes: int,
        allow_insecure_http: bool = False,
        opener: Opener | None = None,
    ) -> None:
        if max_response_bytes < 1:
            raise ValueError("حد حجم الرد يجب أن يكون موجباً")
        self.max_response_bytes = max_response_bytes
        self.allow_insecure_http = allow_insecure_http
        self._opener = opener if opener is not None else default_opener()

    def _check_url(self, url: str) -> None:
        if url.startswith("https://"):
            return
        if url.startswith("http://") and self.allow_insecure_http:
            return
        raise AdapterError("insecure_url")

    def post_json(
        self, url: str, body: Mapping[str, Any], headers: Mapping[str, str], timeout: float
    ) -> dict[str, Any]:
        self._check_url(url)
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=data, method="POST")  # noqa: S310 - مفحوص أعلاه
        request.add_header("Content-Type", "application/json")
        request.add_header("Accept", "application/json")
        for name, value in headers.items():
            request.add_header(name, value)
        try:
            with self._opener.open(request, timeout=timeout) as response:
                payload = response.read(self.max_response_bytes + 1)
        except urllib.error.HTTPError as exc:
            exc.close()
            code = "redirect_refused" if 300 <= exc.code < 400 else f"http_{exc.code}"
            raise AdapterError(code) from None
        except TimeoutError as exc:
            raise AdapterError("timeout", timeout=True) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise AdapterError("timeout", timeout=True) from None
            raise AdapterError("unavailable") from None
        except OSError:
            raise AdapterError("unavailable") from None
        if len(payload) > self.max_response_bytes:
            raise AdapterError("response_too_large")
        return parse_json_object(payload)


def parse_json_object(payload: bytes) -> dict[str, Any]:
    try:
        value = json.loads(payload)
    except ValueError:
        raise AdapterError("bad_response") from None
    if not isinstance(value, dict):
        raise AdapterError("bad_response")
    return value

"""نقل HTTP لمحولات النماذج بالمكتبة القياسية، بلا SDK لمزود (C9، T-009b؛ DS-10.R009، DS-11.R003).

نمط T-019a (``app/identity/oidc.py``):
- **HTTPS فقط**، عدا محول ``local`` صرّح إعداده بـ ``allow_insecure_http`` (شبكة داخلية معزولة).
- **لا تحويل:** رد 3xx يُرفض (``redirect_refused``) ولا يُتبع إلى عنوان آخر.
- **لا وكيل من البيئة:** ``HTTP_PROXY`` وأخواته تُهمل، فلا يخرج الطلب عبر وسيط لم يُعدّ في التوجيه.
- **مهلة** لكل طلب من ``task_types.*.timeout_seconds``: مهلة واحدة للاتصال
  والإرسال والترويسات والمتن معاً، فخدمة تقطّر ترويساتها أو متنها تنتهي ``timeout`` (T-214،
  T-214-cont). خارجها: حل الاسم في النظام، ومصافحة TLS مقطّرة (مهلتها لكل قراءة)؛ و**حد لحجم الرد**
  (``model_gateway.http.max_response_bytes``)؛ ما زاد فشل مغلق دون تحليل.
- **كل عطل من الخدمة** (قطع، أو رد ليس HTTP، أو JSON مشوه أو مفرط التداخل) ``AdapterError``، فيُعد في
  القاطع وتُعلَّق الصياغة ولا تموت مهمتها.
- **الأخطاء** ``AdapterError`` برمز ثابت قصير؛ لا يحمل نص الطلب ولا الرد ولا الترويسات (المفتاح).

النقل يُحقن في المحول، فالاختبارات لا تمس الشبكة؛ و ``HttpTransport`` نفسه يقبل ``opener`` محقوناً.
"""

from __future__ import annotations

import http.client
import io
import json
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from functools import partial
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


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("انتهت مهلة الطلب")
    return left


class _TimedReader(io.RawIOBase):
    """يقرأ من المقبس بما بقي من مهلة الطلب، لا بمهلة جديدة لكل قراءة."""

    def __init__(self, sock: socket.socket, deadline: float) -> None:
        self._sock, self._deadline = sock, deadline
        self._raw = sock.makefile("rb", buffering=0)

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int | None:
        self._sock.settimeout(_remaining(self._deadline))
        return self._raw.readinto(buffer)

    def close(self) -> None:
        self._raw.close()
        super().close()


class _TimedResponse(http.client.HTTPResponse):
    def __init__(self, sock: socket.socket, *args: Any, deadline: float, **kwargs: Any) -> None:
        super().__init__(sock, *args, **kwargs)
        self.fp.close()
        self.fp = io.BufferedReader(_TimedReader(sock, deadline))


class _TimedConnection(http.client.HTTPConnection):
    """مهلة الطلب تبدأ عند إنشاء الاتصال (اتصال جديد لكل طلب في ``urllib``)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._deadline = time.monotonic() + kwargs["timeout"]
        self.response_class = partial(  # type: ignore[assignment]
            _TimedResponse, deadline=self._deadline)  # fmt: skip

    def connect(self) -> None:
        super().connect()
        self.sock.settimeout(_remaining(self._deadline))


class _TimedHttpsConnection(_TimedConnection, http.client.HTTPSConnection):
    pass


class _TimedHttp(urllib.request.HTTPHandler):
    def http_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(_TimedConnection, req)


class _TimedHttps(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(_TimedHttpsConnection, req)


def default_opener() -> Opener:
    """بلا تحويل، وبلا وكيل من متغيرات البيئة، وبمهلة واحدة للطلب كله."""
    opener: Opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _NoRedirect, _TimedHttp, _TimedHttps
    )
    return opener


class HttpTransport:
    def __init__(
        self,
        *,
        max_response_bytes: int,
        allow_insecure_http: bool = False,
        opener: Opener | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_response_bytes < 1:
            raise ValueError("حد حجم الرد يجب أن يكون موجباً")
        self.max_response_bytes = max_response_bytes
        self.allow_insecure_http = allow_insecure_http
        self._opener = opener if opener is not None else default_opener()
        self._monotonic = monotonic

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
        deadline = self._monotonic() + timeout
        try:
            with self._opener.open(request, timeout=timeout) as response:
                payload = self._read(response, deadline)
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
        except (OSError, http.client.HTTPException):  # قطع أثناء الرد، أو رد ليس HTTP
            raise AdapterError("unavailable") from None
        if len(payload) > self.max_response_bytes:
            raise AdapterError("response_too_large")
        return parse_json_object(payload)

    def _read(self, response: Any, deadline: float) -> bytes:
        """المتن حتى نهايته أو حتى بايت واحد فوق الحد. ``read1`` تعود بما وصل، فتُفحص المهلة بعد كل
        قراءة؛ والقراءة الأخيرة نفسها لا تتجاوز مهلة المقبس."""
        parts: list[bytes] = []
        left = self.max_response_bytes + 1
        while left > 0:
            part = response.read1(left)
            if not part:
                break
            parts.append(part)
            left -= len(part)
            if self._monotonic() > deadline:
                raise TimeoutError
        return b"".join(parts)


def parse_json_object(payload: bytes) -> dict[str, Any]:
    try:
        value = json.loads(payload)
    except (ValueError, RecursionError):
        raise AdapterError("bad_response") from None
    if not isinstance(value, dict):
        raise AdapterError("bad_response")
    return value

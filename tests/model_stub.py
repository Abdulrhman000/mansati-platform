"""خادم نموذج محلي وهمي على منفذ حقيقي (T-214؛ A7، A8): يتكلم بروتوكول OpenAI Chat Completions
الذي يتكلمه محول ``local``، فيمر الطلب بـ ``HttpTransport`` الحقيقي وبمقبس حقيقي.

لا نموذج هنا: الرد قاعدة ثابتة تقرأ السياق المرسل. ما يثبته هو العزل ومسار العمل وسلوك العطل،
**لا** جودة العربية ولا قدرة أي نموذج (ذلك لـ G2).
"""

from __future__ import annotations

import json
import os
import socket
import struct
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from tests.drafting_helpers import output

Reply = Callable[[dict[str, Any]], Any]


def completion(content: Any) -> bytes:
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    usage = {"prompt_tokens": 7, "completion_tokens": 3}
    return json.dumps({"choices": [{"message": {"content": text}}], "usage": usage}).encode()


FAULTS = ("slow", "drip", "drip_head", "refuse_reply", "reset", "cut", "cut_chunk", "not_http",
          "html", "half_json", "deep", "empty", "http_500", "wrong_shape")  # fmt: skip
"""أعطال الخدمة وهي قائمة: بطء، وتقطير، وإغلاق بلا رد، وقطع، ورد ناقص أو مشوه."""


class ModelStub:
    """``mode`` هو ``ok`` أو عطل من ``FAULTS``. ``stop`` يغلق المنفذ فعلاً و ``start`` يعيده نفسه."""

    def __init__(self, reply: Reply = output, critic: Reply | None = None) -> None:
        self.reply, self.critic = reply, critic or (lambda context: {"notes": []})
        self.mode, self.port = "ok", 0
        self.requests: list[dict[str, Any]] = []
        self.drip_seconds, self.hold = 0.1, threading.Event()
        self._server: ThreadingHTTPServer | None = None

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self) -> ModelStub:
        assert self._server is None, "الخادم يعمل"  # Windows يقبل منفذاً مرتين، و Linux يرفضه
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers["Content-Length"])
                stub._answer(self, json.loads(self.rfile.read(size)))

            def log_message(self, *args: Any) -> None:
                return None

        class Server(ThreadingHTTPServer):
            daemon_threads, allow_reuse_address = True, True

            def handle_error(self, *args: Any) -> None:
                return None  # العميل يغلق عند المهلة، وهذا ما نختبره

        self.hold.clear()
        self._server = Server(("127.0.0.1", self.port), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def stop(self) -> None:
        self.hold.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def __enter__(self) -> ModelStub:
        return self if self._server is not None else self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def content(self, body: dict[str, Any]) -> Any:
        user = body["messages"][-1]["content"]
        context = json.loads(user.split("\n", 1)[1].rsplit("\n", 1)[0])
        return (self.critic if user.startswith("<critique_text>") else self.reply)(context)

    def _answer(self, http: BaseHTTPRequestHandler, body: dict[str, Any]) -> None:
        self.requests.append(body)
        mode = self.mode
        if mode == "ok":
            return self._send(http, completion(self.content(body)))
        good = completion("نص")
        if mode == "slow":
            self.hold.wait(30)
        elif mode == "drip":  # كل بايت قبل مهلة المقبس، والمجموع بعدها بكثير
            self._head(http, len(good) + 10_000)
            for _ in range(600):
                if self.hold.is_set():
                    return None
                http.wfile.write(b" ")
                http.wfile.flush()
                time.sleep(self.drip_seconds)
        elif mode == "drip_head":  # ترويسات بلا نهاية، كل سطر قبل مهلة المقبس
            http.wfile.write(b"HTTP/1.1 200 OK\r\n")
            for n in range(90):
                if self.hold.is_set():
                    return None
                http.wfile.write(f"X-{n}: 1\r\n".encode())
                http.wfile.flush()
                time.sleep(self.drip_seconds)
        elif mode == "reset":
            linger = struct.pack("hh" if _WINDOWS else "ii", 1, 0)
            http.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
        elif mode == "cut":
            self._head(http, len(good) + 50)
            http.wfile.write(good[: len(good) // 2])
        elif mode == "cut_chunk":
            http.wfile.write(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nff\r\n{"cho')
        elif mode == "not_http":
            http.wfile.write(b"\x00\x01 this is not http\r\n\r\n")
        elif mode == "html":
            self._send(http, b"<html><body>502 Bad Gateway</body></html>")
        elif mode == "half_json":
            self._send(http, good[: len(good) // 2])
        elif mode == "deep":
            self._send(http, b"[" * 100_000)
        elif mode == "empty":
            self._send(http, b"")
        elif mode == "http_500":
            self._send(http, b'{"error": "out of memory"}', 500)
        elif mode == "wrong_shape":
            self._send(http, b'{"choices": [{"message": {"content": ["x"]}}]}')
        http.close_connection = True
        return None

    @staticmethod
    def _head(http: BaseHTTPRequestHandler, size: int, status: int = 200) -> None:
        http.send_response(status)
        http.send_header("Content-Type", "application/json")
        http.send_header("Content-Length", str(size))
        http.end_headers()

    def _send(self, http: BaseHTTPRequestHandler, data: bytes, status: int = 200) -> None:
        self._head(http, len(data), status)
        http.wfile.write(data)


_WINDOWS = os.name == "nt"

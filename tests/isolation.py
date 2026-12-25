"""حارس الاتصال الخارجي (T-214؛ A7): يمنع فعلاً كل اتصال من Python إلا إلى عناوين مسماة، ويسجل كل
محاولة باسم وجهتها وموضعها من ``app/``.

- **كيف يمنع:** خطاف ``sys.addaudithook`` لا يُزال، يراه المفسر قبل ``connect`` و ``getaddrinfo``
  وإرسال UDP، أياً كانت المكتبة فوقها؛ والمنع قبل خروج أي حزمة. تشغيل عملية أخرى يُمنع أيضاً،
  لأنها تخرج من تحت الحارس. واتصال PostgreSQL (libpq بلغة C، لا يراه الخطاف) يُفحص عند psycopg.
- **المحاولة تُسقط الاختبار ولو ابتلعها الكود:** ``verify`` يقرأ السجل لا الاستثناء.
- **ما لا يراه:** مكتبة C تفتح مقبساً بنفسها غير libpq. العزل على مستوى النظام هو شبكة ``backend``
  الداخلية في ``compose.yaml`` (``test_backend_network_has_no_egress``)، ولا يثبته هذا الحارس.
"""

from __future__ import annotations

import sys
import traceback
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[1]
Address = tuple[str, int]
_TO_ADDRESS = {"socket.connect", "socket.sendto", "socket.sendmsg"}
_LOOKUP = {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"}
_PROCESS = {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.startfile"}


class OutsideConnection(ConnectionRefusedError):
    """اتصال إلى عنوان خارج القائمة. خطأ اتصال عادي، فيراه الكود كما يراه في شبكة معزولة."""


class EgressGuard:
    def __init__(self, allowed: Iterable[Address], log: Path | None = None) -> None:
        self.allowed = frozenset(allowed)
        self.hosts = {host for host, _ in self.allowed}
        self.attempts: list[str] = []
        self._log = log

    def refuse(self, target: str) -> None:
        line = f"اتصال خارجي ممنوع: {target} من {_caller()}"
        self.attempts.append(line)
        if self._log is not None:
            with self._log.open("a", encoding="utf-8") as out:
                out.write(line + "\n")
        raise OutsideConnection(line)

    def see(self, event: str, args: tuple[Any, ...]) -> None:
        if event in _TO_ADDRESS:
            address = args[1]
            if isinstance(address, str | bytes):  # مقبس Unix: داخل الجهاز
                return
            if address is None or tuple(address[:2]) in self.allowed or _is_socketpair():
                return
            self.refuse(f"{address[0]}:{address[1]}")
        elif event in _LOOKUP:
            host = args[0].decode() if isinstance(args[0], bytes) else args[0]
            if host and host not in self.hosts:
                self.refuse(f"استعلام اسم {host}")
        elif event in _PROCESS:
            self.refuse(f"تشغيل عملية {str(args[0])[:80]}")

    def database(self, conninfo: str) -> None:
        info = conninfo_to_dict(conninfo)
        address = (str(info.get("host")), int(info.get("port") or 5432))
        if address not in self.allowed:
            self.refuse(f"قاعدة {address[0]}:{address[1]}")

    def verify(self) -> None:
        assert self.attempts == [], "\n".join(self.attempts)


_active: EgressGuard | None = None
_installed = False


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if _active is not None and event.startswith(("socket.", "subprocess.", "os.")):
        _active.see(event, args)


def install(guard: EgressGuard | None) -> None:
    """يفعّل ``guard`` لهذه العملية كلها (كل خيوطها)، أو يوقفه بـ ``None``."""
    global _active, _installed
    if not _installed:
        sys.addaudithook(_hook)
        inner: Callable[..., Any] = psycopg.Connection._connect_gen.__func__  # type: ignore[attr-defined]

        def connect_gen(cls: Any, conninfo: str = "", **kwargs: Any) -> Any:
            if _active is not None:
                _active.database(conninfo)
            return inner(cls, conninfo, **kwargs)

        psycopg.Connection._connect_gen = classmethod(connect_gen)  # type: ignore[assignment]
        _installed = True
    _active = guard


@contextmanager
def isolated(*allowed: Address) -> Iterator[EgressGuard]:
    guard = EgressGuard(allowed)
    install(guard)
    try:
        yield guard
    finally:
        install(None)
    guard.verify()


def _is_socketpair() -> bool:
    """``socket.socketpair`` على Windows مقبسان محليان يتصلان ببعضهما (حلقة asyncio)."""
    frame = sys._getframe(1)
    while frame is not None:
        code = frame.f_code
        if code.co_name in ("socketpair", "_fallback_socketpair"):
            return Path(code.co_filename).name == "socket.py"
        frame = frame.f_back  # type: ignore[assignment]
    return False


def _caller() -> str:
    app = ROOT / "app"
    for frame in reversed(traceback.extract_stack()):
        path = Path(frame.filename)
        if path.is_relative_to(app):
            return f"{path.relative_to(ROOT).as_posix()}:{frame.lineno}"
    return "خارج app/"

"""الواجهة العامة لسياق identity لغيره من السياقات: تبعيات HTTP للفاعل والاتصال (T-007)."""

from app.identity.web import ConnDep, SubjectDep, client_ip, now

__all__ = ["ConnDep", "SubjectDep", "client_ip", "now"]

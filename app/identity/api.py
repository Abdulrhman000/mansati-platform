"""الواجهة العامة لسياق identity لغيره من السياقات: تبعيات HTTP للفاعل والاتصال (T-007)، واعتماد
المحولات السيادية لكل مستأجر للبوابة (Q-83، T-014-cont)."""

from app.identity.tenant_settings import SovereignApprovals
from app.identity.web import ConnDep, SubjectDep, client_ip, now

__all__ = ["ConnDep", "SovereignApprovals", "SubjectDep", "client_ip", "now"]

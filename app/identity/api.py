"""الواجهة العامة لسياق identity لغيره من السياقات: تبعيات HTTP للفاعل والاتصال (T-007)، واعتماد
المحولات السيادية لكل مستأجر للبوابة (Q-83، T-014-cont)، وسوق المستأجر لبوابة النص
(Q-242، T-109-cont2)، وخطاف تغييره (T-111)."""

from app.identity.tenant_settings import SovereignApprovals, TenantMarkets, on_market_change
from app.identity.web import ConnDep, SubjectDep, client_ip, now

__all__ = [
    "ConnDep",
    "SovereignApprovals",
    "SubjectDep",
    "TenantMarkets",
    "client_ip",
    "now",
    "on_market_change",
]

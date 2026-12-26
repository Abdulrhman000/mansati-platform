"""الواجهة العامة لسياق identity لغيره من السياقات: تبعيات HTTP للفاعل والاتصال (T-007)، واعتماد
المحولات السيادية لكل مستأجر للبوابة (Q-83، T-014-cont)، وسوق المستأجر لبوابة النص
(Q-242، T-109-cont2)، وخطاف تغييره (T-111)، واختصاص الجهة للإطار والفجوات (Q-310، T-119-cont)،
واسمه وصورة أرقامه للتصدير (T-113)،
وأسماء عرض مستخدمين لسياق صرّح لقارئه (T-117)، ومن يملك إجراءً منهم باسمه وحده (T-211-studio)،
وحالة حساب لربطه بوظيفته (T-202-cont)، ومنح مستخدم الآن لعمل يجري باسمه في
العامل (T-421)، ويوم اللحظة بمنطقة المستأجر (T-202-order)."""

from app.identity.tenant_settings import (
    SovereignApprovals,
    TenantMarkets,
    TenantProfile,
    entity_jurisdiction,
    local_day,
    on_market_change,
    profile,
)
from app.identity.users import display_names, load_grants, permitted_names, user_status
from app.identity.web import ConnDep, SubjectDep, client_ip, now

__all__ = [
    "ConnDep",
    "SovereignApprovals",
    "SubjectDep",
    "TenantMarkets",
    "TenantProfile",
    "client_ip",
    "display_names",
    "entity_jurisdiction",
    "load_grants",
    "local_day",
    "now",
    "on_market_change",
    "permitted_names",
    "profile",
    "user_status",
]

"""الواجهة العامة لسياق commercial: خدمة الرخصة وأنواعها (C11، T-007).

يستوردها ``capability`` (T-014) و ``authorize`` (C21) ووسيط الإنفاذ: ``LicenseService.check`` أو
``require`` بفئة العملية ومستأجرها، و ``status().claims.entitlement`` للاستحقاقات (S1).
"""

from app.commercial.licensing.claims import LicenseClaims
from app.commercial.licensing.service import LicenseDecision, LicenseDenied, LicenseService
from app.commercial.licensing.signing import LicenseConfigError, LicenseInvalid
from app.commercial.licensing.state import ENFORCEMENT, LicenseState, LicenseStatus, Operation

__all__ = [
    "ENFORCEMENT",
    "LicenseClaims",
    "LicenseConfigError",
    "LicenseDecision",
    "LicenseDenied",
    "LicenseInvalid",
    "LicenseService",
    "LicenseState",
    "LicenseStatus",
    "Operation",
]

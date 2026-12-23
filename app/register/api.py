"""الواجهة العامة لسياق السجل (C26، T-110 و T-206): يستدعيها خط الصياغة (C6، T-111) قبل التوليد،
بالمصفوفة السارية للجهة (``tenant_matrix``).

الناتج توجيه للصياغة فقط: النص المولَّد يمر ببوابة النص (C7) أياً كان سجله.
"""

from app.register.choice import RegisterChoice, RegisterUnresolved, audience_of, choose
from app.register.matrix import MatrixError, RegisterMatrix, load_matrix, parse_matrix
from app.register.tenant import MatrixConflict, MatrixService, tenant_matrix

__all__ = [
    "MatrixConflict",
    "MatrixError",
    "MatrixService",
    "RegisterChoice",
    "RegisterMatrix",
    "RegisterUnresolved",
    "audience_of",
    "choose",
    "load_matrix",
    "parse_matrix",
    "tenant_matrix",
]

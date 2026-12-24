"""الواجهة العامة لسياق السجل (C26، T-110 و T-206): يستدعيها خط الصياغة (C6، T-111) قبل التوليد،
بالمصفوفة السارية للجهة (``tenant_matrix``).

الناتج توجيه للصياغة فقط: النص المولَّد يمر ببوابة النص (C7) أياً كان سجله.
"""

from app.register.choice import (
    BUILT_FROM_RECORDS,
    PROPOSAL,
    STEP,
    RegisterChoice,
    RegisterUnresolved,
    audience_of,
    choose,
)
from app.register.matrix import MatrixError, RegisterMatrix, load_matrix, parse_matrix
from app.register.tenant import MatrixConflict, MatrixService, choose_for_reader, tenant_matrix
from app.register.texts import path_labels

__all__ = [
    "BUILT_FROM_RECORDS",
    "MatrixConflict",
    "MatrixError",
    "MatrixService",
    "PROPOSAL",
    "RegisterChoice",
    "RegisterMatrix",
    "RegisterUnresolved",
    "STEP",
    "audience_of",
    "choose",
    "choose_for_reader",
    "load_matrix",
    "parse_matrix",
    "path_labels",
    "tenant_matrix",
]

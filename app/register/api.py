"""الواجهة العامة لسياق السجل (C26، T-110): يستدعيها خط الصياغة (C6، T-111) قبل التوليد.

الناتج توجيه للصياغة فقط: النص المولَّد يمر ببوابة النص (C7) أياً كان سجله.
"""

from app.register.choice import RegisterChoice, RegisterUnresolved, audience_of, choose
from app.register.matrix import MatrixError, RegisterMatrix, load_matrix, parse_matrix

__all__ = [
    "MatrixError",
    "RegisterChoice",
    "RegisterMatrix",
    "RegisterUnresolved",
    "audience_of",
    "choose",
    "load_matrix",
    "parse_matrix",
]

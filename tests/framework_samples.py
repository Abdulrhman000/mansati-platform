"""ملفات أطر مولّدة لاختبارات T-104.

**إطار اصطناعي بشكل منظومة أبوظبي 2026** (g1-decisions §2، zeroing-references-brief §A6): ركيزة
المحركات بمجالين (5 + 6 معايير)، وركيزة المسرّع بمسرّع واحد، وركيزة النتائج بنتيجة واحدة، ومعياران
فرعيان لكل معيار؛ وبطاقة بتسع خصائص A..I بنطاقات تغطية خمسة وسقفين (A تحدّ B و C، و D تحدّ E..I).
**ليس محتوى الحزمة** (T-105): العناوين والأوزان اصطناعية، والمطلوب أن يُمثَّل الشكل بيانات فقط.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.commercial.api import LicenseState
from app.policy.api import Grant, Role, Subject
from tests import file_samples as s


def publisher(org: Any) -> Subject:
    """مدير ثانٍ في المستأجر نفسه ينشر ما حرّره غيره (فصل الأيدي، Q-260)."""
    return Subject(uuid.uuid5(org.id, "publisher"), org.id, frozenset({Grant(Role.SYSTEM_ADMIN)}),
                   LicenseState.ACTIVE)  # fmt: skip


FRAMEWORK_HEADER = ["الرمز", "الاسم", "الاسم بالإنجليزية", "النوع"]
NODES_HEADER = ["الرمز", "العنوان", "العنوان بالإنجليزية", "النوع", "رمز الأصل", "الوزن",
                "الترتيب", "رقم البند", "فترات النتائج"]  # fmt: skip
EVIDENCE_HEADER = ["رمز البند", "الوصف", "الوزن", "النوع", "خط أساس"]
ATTRIBUTES_HEADER = ["رمز البند", "الرمز", "الوصف"]
BANDS_HEADER = ["رمز البند", "الرمز", "الوصف", "من", "إلى"]
CAPS_HEADER = ["رمز البند", "الخاصية", "تحدّ"]
STARS_HEADER = ["رمز البند", "النجوم", "أدنى درجة", "الوصف"]
LEVELS_HEADER = ["رمز البند", "الرمز", "الوصف", "الدرجة", "الشرح"]

DRIVER_WEIGHTS_A = ["20", "20", "20", "20", "20"]
DRIVER_WEIGHTS_B = ["15", "15", "15", "15", "20", "20"]


def abu_dhabi_rows(code: str = "ADGPEM-SYN", name: str = "منظومة اصطناعية للأداء والتميز"
                   ) -> dict[str, list[list[str]]]:  # fmt: skip
    nodes = [NODES_HEADER,
             ["1", "المحركات", "Drivers", "محور", "", "70", "", "", ""],
             ["1V", "المجال الأول", "", "محور", "1", "50", "", "", ""],
             ["1O", "المجال الثاني", "", "محور", "1", "50", "", "", ""]]  # fmt: skip
    evidence = [EVIDENCE_HEADER]
    for i in range(1, 12):
        area, weights, offset = (
            ("1V", DRIVER_WEIGHTS_A, 1) if i <= 5 else ("1O", DRIVER_WEIGHTS_B, 6)
        )
        code_i = f"1.{i}"
        nodes.append([code_i, f"المحرك {i}", f"Driver {i}", "معيار", area, weights[i - offset],
                      str(i), "", ""])  # fmt: skip
        for j in (1, 2):
            nodes.append([f"{code_i}.{j}", f"المعيار الفرعي {i}-{j}", "", "معيار فرعي", code_i,
                          "50", "", "", "2024,2025" if j == 2 else ""])  # fmt: skip
        evidence.append([f"{code_i}.1", f"وثيقة منهجية المحرك {i}", "100", "وثيقة", "لا"])
    nodes += [["2", "المسرّعات", "", "محور", "", "10", "", "", ""],
              ["2.1", "مسرّع التكيف والابتكار (اصطناعي)", "", "مسرّع", "2", "100", "", "", ""],
              ["3", "النتائج", "", "محور", "", "20", "", "", ""],
              ["3.1", "نتيجة استدامة الأداء (اصطناعية)", "", "نتيجة", "3", "100", "", "",
               "2023,2024,2025"]]  # fmt: skip
    evidence.append(["3.1", "سلسلة مؤشر الأداء الرئيسي", "100", "مؤشر", "نعم"])
    attributes = [ATTRIBUTES_HEADER] + [["", c, f"الخاصية {c}"] for c in "ABCDEFGHI"]
    bands = [BANDS_HEADER, ["", "none", "لا شيء", "0", "0"], ["", "some", "بعض", "1", "24"],
             ["", "many", "كثير", "25", "49"], ["", "most", "معظم", "50", "84"],
             ["", "all", "الكل", "85", "100"]]  # fmt: skip
    caps = [CAPS_HEADER, ["", "A", "B"], ["", "A", "C"]] + [["", "D", c] for c in "EFGHI"]
    return {
        "الإطار": [FRAMEWORK_HEADER, [code, name, "Synthetic model", "جائزة"]],
        "البنود": nodes, "متطلبات الأدلة": evidence, "الخصائص": attributes,
        "نطاقات التغطية": bands, "السقوف": caps, "تعليمات": [["اقرأ"]],
    }  # fmt: skip


def xlsx(sheets: dict[str, list[list[str]]] | None = None) -> bytes:
    return s.xlsx(sheets or abu_dhabi_rows(), shared=False)


def minimal_rows(code: str, framework_type: str = "منهجية") -> dict[str, list[list[str]]]:
    """إطار صغير: محور بمعيارين."""
    return {"الإطار": [FRAMEWORK_HEADER, [code, f"إطار {code}", "", framework_type]],
            "البنود": [NODES_HEADER, ["1", "المحور", "", "محور", "", "100", "", "", ""],
                       ["1.1", "المعيار أ", "", "معيار", "1", "60", "", "", ""],
                       ["1.2", "المعيار ب", "", "معيار", "1", "40", "", "", ""]]}  # fmt: skip


STAR_ROWS = [STARS_HEADER, ["", "1", "20", "نجمة"], ["", "3", "50", ""], ["", "5", "85", "خمس"]]

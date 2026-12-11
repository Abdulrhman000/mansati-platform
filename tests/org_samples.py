"""ملفات هيكل مولّدة لاختبارات T-101: 500 وحدة (5 قطاعات × 9 إدارات × 10 أقسام)، ووظيفة رئيس لكل
وحدة ترفع إلى رئيس وحدتها الأم، وشخص لكل وظيفة، وعلاقات اعتماد بين الإدارات."""

from __future__ import annotations

from tests import file_samples as s

UNITS_HEADER = ["الرمز", "الاسم", "الاسم بالإنجليزية", "المستوى", "رمز الوحدة الأم"]
POSITIONS_HEADER = ["الرمز", "المسمى", "رمز الوحدة", "يرفع إلى"]
PEOPLE_HEADER = ["الرقم الوظيفي", "الاسم", "رمز الوظيفة", "المستوى القيادي"]
LINKS_HEADER = ["من", "العلاقة", "إلى"]


def org_rows(
    sectors: int = 5, departments: int = 9, sections: int = 10
) -> dict[str, list[list[str]]]:
    units = [UNITS_HEADER]
    positions = [POSITIONS_HEADER]
    people = [PEOPLE_HEADER]
    links = [LINKS_HEADER]

    def add(code: str, name: str, level: str, parent: str, leader: str) -> None:
        units.append([code, name, f"Unit {code}", level, parent])
        positions.append([f"P-{code}", f"رئيس {name}", code, f"P-{parent}" if parent else ""])
        people.append([f"E-{code}", f"موظف {code}", f"P-{code}", leader])

    for a in range(1, sectors + 1):
        sector = f"S{a}"
        add(sector, f"القطاع {a}", "قطاع", "", "قيادة عليا")
        for b in range(1, departments + 1):
            department = f"{sector}.D{b}"
            add(department, f"الإدارة {a}-{b}", "إدارة", sector, "مدير إدارة")
            if b > 1:
                links.append([department, "يعتمد على", f"{sector}.D{b - 1}"])
            for c in range(1, sections + 1):
                add(f"{department}.C{c}", f"القسم {a}-{b}-{c}", "قسم", department, "موظف تنفيذي")
    return {"الوحدات": units, "الوظائف": positions, "الأشخاص": people, "العلاقات": links}


def org_xlsx(sheets: dict[str, list[list[str]]] | None = None) -> bytes:
    return s.xlsx(sheets or org_rows(), shared=False)


def units_csv(rows: list[list[str]]) -> bytes:
    return s.csv_file([UNITS_HEADER, *rows])

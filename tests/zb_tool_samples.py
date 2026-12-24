"""ملف أداة التصفير للاختبار: يُقرأ من ``docs/inputs`` ولا يُكتب. والنسخ المعدّلة في الذاكرة وحدها."""

from __future__ import annotations

import io
import zipfile
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "inputs" / "g1" / "zeroing-tool" / "05-Platform-KSA.xlsx"
NAME = SOURCE.name
M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PATTERNS, SETTINGS = "48_Pattern_Library", "01B_Settings_Engine"


@lru_cache(maxsize=1)
def source() -> bytes:
    return SOURCE.read_bytes()


@lru_cache(maxsize=1)
def paths() -> dict[str, str]:
    """الورقة ومسارها داخل الملف، بقراءة مستقلة عن كود المنصة."""
    with zipfile.ZipFile(io.BytesIO(source())) as file:
        book = ET.fromstring(file.read("xl/workbook.xml"))  # noqa: S314 - ملف المستودع
        links = ET.fromstring(file.read("xl/_rels/workbook.xml.rels"))  # noqa: S314 - ملف المستودع
    target = {r.get("Id"): str(r.get("Target")) for r in links}
    return {
        str(s.get("name")): "xl/" + target[s.get(f"{R}id")].removeprefix("/xl/")
        for s in book.iter(f"{M}sheet")
    }


@lru_cache(maxsize=80)
def cells(sheet: str) -> dict[str, tuple[str, bool]]:
    """كل خلية فيها نص أو معادلة: النص، وهل هي معادلة."""
    with zipfile.ZipFile(io.BytesIO(source())) as file:
        root = ET.fromstring(file.read(paths()[sheet]))  # noqa: S314 - ملف المستودع
    found = {}
    for cell in root.iter(f"{M}c"):
        text = "".join(t.text or "" for t in (*cell.iter(f"{M}v"), *cell.iter(f"{M}t"))).strip()
        formula = cell.find(f"{M}f") is not None
        if text or formula:
            found[str(cell.get("r"))] = (text, formula)
    return found


def edited(*changes: tuple[str, str, str | None], rename: dict[str, str] | None = None) -> bytes:
    """نسخة من الملف بتغيير خلايا: ``(الورقة، الخلية، القيمة)``. قيمة تبدأ بـ ``=`` معادلة،
    و ``None`` تفرغ الخلية. و ``rename`` يغير نصاً في تعريف المصنف."""
    parts: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(source())) as file:
        for info in file.infolist():
            parts[info.filename] = file.read(info)
    for sheet, ref, value in changes:
        path = paths()[sheet]
        root = ET.fromstring(parts[path])  # noqa: S314 - ملف المستودع
        cell = _cell(root, ref)
        for child in list(cell):
            cell.remove(child)
        cell.attrib.pop("t", None)
        if value is not None and value.startswith("="):
            ET.SubElement(cell, f"{M}f").text = value[1:]
        elif value is not None:
            cell.set("t", "inlineStr")
            ET.SubElement(ET.SubElement(cell, f"{M}is"), f"{M}t").text = value
        parts[path] = ET.tostring(root)
    for old, new in (rename or {}).items():
        book = parts["xl/workbook.xml"]
        assert old.encode() in book
        parts["xl/workbook.xml"] = book.replace(old.encode(), new.encode())
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as file:
        for name, data in parts.items():
            file.writestr(name, data)
    return out.getvalue()


def _cell(root: ET.Element, ref: str) -> ET.Element:
    found = next((c for c in root.iter(f"{M}c") if c.get("r") == ref), None)
    if found is not None:
        return found
    number = ref.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    row = next((r for r in root.iter(f"{M}row") if r.get("r") == number), None)
    if row is None:
        data = root.find(f"{M}sheetData")
        assert data is not None
        row = ET.SubElement(data, f"{M}row", {"r": number})
    return ET.SubElement(row, f"{M}c", {"r": ref})

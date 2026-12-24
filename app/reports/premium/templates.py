"""قوالب التقارير بيانات بإصدار وبصمة (C27 ``report_template``، T-207؛ DS-05.R008).

**السلامة:** بنمط Q-261 القائم: بصمة SHA-256 لمحتوى كل قالب في ``manifest.json``، وتُكتب البصمة في
حدث التدقيق مع كل تقرير. قالب تغيّر بلا تحديث بيانه لا يُقرأ. توقيع Ed25519 ينتظر قرار O-13.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.engines.api import canonical_json

REPORTS_DIR = Path(__file__).resolve().parents[3] / "config" / "reports"
FORMAT_VERSION = 1
SECTIONS = ("context", "gap", "evidence", "recommendation", "effect")
"""تسلسل الحجة في C27، بترتيبه."""
REGISTERS = ("top_leadership", "department_head", "executive_staff")
_FIELDS = {"format_version", "id", "version", "title_ar", "document_type", "source", "notes_ar",
           "summary", "sections", "recommendations", "no_recommendation_ar"}  # fmt: skip


class TemplateError(ValueError):
    """قالب مفقود أو تغيّر محتواه أو لا يطابق الصيغة."""


@dataclass(frozen=True)
class Template:
    id: str
    version: int
    sha256: str
    title_ar: str
    document_type: str
    notes_ar: tuple[str, ...]
    summary: Mapping[str, Mapping[str, Any]]
    """السجل ← نص الملخص التنفيذي، ومفاتيح أرقامه بترتيبها. نوع ثبّتت المصفوفة جمهوره له سجل واحد."""
    sections: tuple[Mapping[str, str], ...]
    recommendations: Mapping[str, str]
    """رمز النقص ← ما يلزم له."""
    no_recommendation_ar: str

    def listed(self) -> dict[str, Any]:
        return {"id": self.id, "version": self.version, "title_ar": self.title_ar,
                "document_type": self.document_type, "sha256": self.sha256}  # fmt: skip


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TemplateError(f"{path.name}: ملف قالب لا يُقرأ") from exc


def parse(raw: Any, sha256: str) -> Template:
    if not isinstance(raw, dict) or set(raw) != _FIELDS or raw["format_version"] != FORMAT_VERSION:
        raise TemplateError("حقول القالب ناقصة أو زائدة، أو صيغته غير مدعومة")
    registers = set(raw["summary"])
    if tuple(s["id"] for s in raw["sections"]) != SECTIONS or not (
        set() < registers <= set(REGISTERS)
    ):
        raise TemplateError(f"{raw['id']}: تسلسل الحجة أو سجلات الملخص ليست كما في C27")
    return Template(
        raw["id"], raw["version"], sha256, raw["title_ar"], raw["document_type"],
        tuple(raw["notes_ar"]), raw["summary"], tuple(raw["sections"]), raw["recommendations"],
        raw["no_recommendation_ar"],
    )  # fmt: skip


def load(folder: Path = REPORTS_DIR) -> dict[str, Template]:
    manifest = _json(folder / "manifest.json")
    if manifest.get("format_version") != FORMAT_VERSION:
        raise TemplateError("صيغة بيان القوالب غير مدعومة")
    out: dict[str, Template] = {}
    for entry in manifest["templates"]:
        raw = _json(folder / "templates" / f"{entry['id']}.json")
        sha256 = hashlib.sha256(canonical_json(raw)).hexdigest()
        if sha256 != entry["sha256"]:
            raise TemplateError(f"{entry['id']}: محتوى القالب لا يطابق بصمته في البيان")
        found = parse(raw, sha256)
        if (found.id, found.version) != (entry["id"], entry["version"]) or found.id in out:
            raise TemplateError(f"{entry['id']}: معرّف القالب أو إصداره لا يطابق البيان")
        out[found.id] = found
    return out


@lru_cache(maxsize=1)
def templates() -> Mapping[str, Template]:
    return load()

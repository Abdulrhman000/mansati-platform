"""حزمة سياسات OPA (C21، S10؛ T-018a؛ DS-11.R010): بناء حتمي وتحقق من السلامة والإصدار.

الحزمة مجلد ``app/policy/rego/`` بصيغة حزم OPA:
- ``mansati/*.rego``: المنطق (RBAC، والنطاق، والرخصة، والقرار المركّب؛ والقدرات والحصص وترقية
  الباقة منذ T-018e، والكتالوج الموقع يصلها في المدخل؛ ومنع ازدواج الوفر منذ T-205، ومجموع
  حصصه منذ T-205-cont؛ وشروط ترقية الوكيل منذ T-208).
- ``mansati/tables/data.json``: الجداول، **مولّدة** من ``app/policy/authorize.py`` وأنماط التفعيل من
  ``app/policy/capability/entitlement.py`` (مصدرها الوحيد)
  بترتيب ثابت، فلا تنحرف السياسة عن الجداول المختبرة.
- ``.manifest``: الإصدار (``revision``)، والجذر، وبصمة SHA-256 لكل الملفات عدا الـ manifest.

البصمة على المسارات مرتبة ومحتوى بنهايات أسطر LF، فهي واحدة على كل نظام تشغيل. الحزمة تُشحن داخل
صورة ``api`` الموقعة (T-003)، والتحميل يرفض بصمة مختلفة (``bundle_tampered``) أو إصداراً غير
``BUNDLE_REVISION`` (``bundle_version_mismatch``).

``python -m app.policy.bundle`` يعيد التوليد، و ``--check`` يفشل إن اختلف المحفوظ عن المولّد.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BUNDLE_DIR = Path(__file__).with_name("rego")
BUNDLE_REVISION = "1.46.0"
"""إصدار الحزمة الذي يقبله هذا الكود. يُرفع مع كل تغيير في المنطق أو الجداول."""
ROOT = "mansati"
DATA_PATH = "mansati/tables/data.json"
MANIFEST = ".manifest"
LOAD_ORDER = (
    "mansati/scope.rego",
    "mansati/licence.rego",
    "mansati/rbac.rego",
    "mansati/authz.rego",
    "mansati/tiers.rego",
    "mansati/capability.rego",
    "mansati/quota.rego",
    "mansati/attribution.rego",
    "mansati/promotion.rego",
)
"""ترتيب الرفع إلى OPA: الوحدة بعد ما تستدعي دواله (OPA يترجم كل وحدة عند رفعها)."""


class BundleInvalid(Exception):
    """حزمة لا تُحمَّل. ``code``: ``bundle_tampered`` أو ``bundle_version_mismatch`` أو
    ``bundle_malformed``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Bundle:
    revision: str
    digest: str
    modules: Mapping[str, str]
    """مسار الوحدة النسبي ← نص Rego، بترتيب الرفع ``LOAD_ORDER``."""
    data: Mapping[str, Any]
    """محتوى ``data.mansati.tables``."""


def tables() -> dict[str, Any]:
    """الجداول من ``authorize.py`` بترتيب ثابت (القوائم مرتبة)."""
    from app.commercial.api import ENFORCEMENT
    from app.policy import authorize as az
    from app.policy.capability.entitlement import CONNECTOR_PREFIX, TRIGGERS

    return {
        "any_scope_actions": sorted(az.ANY_SCOPE_ACTIONS),
        "connector_prefix": CONNECTOR_PREFIX,
        "department_actions": sorted(az.DEPARTMENT_ACTIONS),
        "enforcement": {s.value: sorted(o.value for o in ops) for s, ops in ENFORCEMENT.items()},
        "licence_exempt": sorted(az.LICENCE_EXEMPT),
        "operations": {a: op.value for a, op in az.ACTION_OPERATIONS.items()},
        "permissions": {r.value: sorted(acts) for r, acts in az.PERMISSIONS.items()},
        "project_roles": {a: sorted(roles) for a, roles in az.PROJECT_ROLES.items()},
        "revision": BUNDLE_REVISION,
        "separation_of_duties": sorted(az.SEPARATION_OF_DUTIES),
        "system_actions": sorted(az.SYSTEM_ACTIONS),
        "system_safety_actions": sorted(az.SYSTEM_SAFETY_ACTIONS),
        "triggers": {mode: sorted(t) for mode, t in TRIGGERS.items()},
    }


def _json(document: Mapping[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _read(root: Path) -> dict[str, bytes]:
    files = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        if rel != MANIFEST:
            files[rel] = path.read_bytes().replace(b"\r\n", b"\n")
    return files


def digest(files: Mapping[str, bytes]) -> str:
    """SHA-256 على (المسار، الطول، المحتوى) لكل ملف بترتيب المسارات."""
    h = hashlib.sha256()
    for rel in sorted(files):
        name = rel.encode("utf-8")
        content = files[rel]
        h.update(len(name).to_bytes(4, "big") + name + len(content).to_bytes(8, "big") + content)
    return h.hexdigest()


def manifest(files: Mapping[str, bytes]) -> str:
    return _json({"metadata": {"sha256": digest(files)}, "revision": BUNDLE_REVISION,
                  "roots": [ROOT]})  # fmt: skip


def load_bundle(root: Path = BUNDLE_DIR, expected_revision: str = BUNDLE_REVISION) -> Bundle:
    """يقرأ الحزمة ويتحقق منها؛ يرفع ``BundleInvalid`` عند أي خلل (فشل مغلق)."""
    try:
        meta = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
        files = _read(root)
        data = json.loads(files[DATA_PATH].decode("utf-8"))
        recorded, revision = meta["metadata"]["sha256"], meta["revision"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BundleInvalid("bundle_malformed") from exc
    if revision != expected_revision or data.get("revision") != expected_revision:
        raise BundleInvalid("bundle_version_mismatch")
    actual = digest(files)
    if recorded != actual:
        raise BundleInvalid("bundle_tampered")
    if set(files) != {*LOAD_ORDER, DATA_PATH}:
        raise BundleInvalid("bundle_malformed")
    modules = {rel: files[rel].decode("utf-8") for rel in LOAD_ORDER}
    return Bundle(revision, actual, modules, data)


def build(root: Path = BUNDLE_DIR) -> dict[str, str]:
    """المحتوى المولّد: ``data.json`` ثم الـ manifest على الملفات بعده."""
    data = _json(tables())
    files = _read(root)
    files[DATA_PATH] = data.encode("utf-8")
    return {DATA_PATH: data, MANIFEST: manifest(files)}


def main(argv: Sequence[str] | None = None, root: Path = BUNDLE_DIR) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    check = args == ["--check"]
    if args and not check:
        print("الاستعمال: python -m app.policy.bundle [--check]", file=sys.stderr)
        return 2
    stale = []
    for rel, text in build(root).items():
        path = root / rel
        current = path.read_bytes().replace(b"\r\n", b"\n") if path.exists() else b""
        if current != text.encode("utf-8"):
            stale.append(rel)
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(text.encode("utf-8"))
    if check and stale:
        print(f"حزمة السياسات غير محدّثة: {', '.join(stale)}؛ شغّل python -m app.policy.bundle",
              file=sys.stderr)  # fmt: skip
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

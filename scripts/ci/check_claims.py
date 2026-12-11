"""فحص الادعاءات المطلقة (CLAUDE.md §3.2، T-003).

يمنع في الكود والواجهة والإعدادات والقوالب العبارات المطلقة المعرّفة في ``PATTERNS`` أدناه
(نسب الكمال، ونفي الهلوسة، ودعاوى التوافق والضمان). الوثائق المعمارية خارج النطاق لأنها
تنقل النص الخام حرفياً (deep-specs README، القاعدة 5). سطر يحتاج العبارة عمداً (قائمة الفحص
نفسها واختباراتها) يُعلَّم بـ ``claims-check: allow``.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PATTERNS = [  # claims-check: allow
    re.compile(r"100\s*%"),  # claims-check: allow
    re.compile(r"صفر\s+هلوس"),  # claims-check: allow
    re.compile(r"متوافق"),  # claims-check: allow
    re.compile(r"مضمون"),  # claims-check: allow
    re.compile(r"\bguarantee(d|s)?\b", re.IGNORECASE),  # claims-check: allow
    re.compile(r"\bzero[\s-]+hallucination", re.IGNORECASE),  # claims-check: allow
    re.compile(r"\bfully\s+compliant\b", re.IGNORECASE),  # claims-check: allow
]
ALLOW = "claims-check: allow"
EXCLUDED_PREFIXES = ("docs/", "consultant-workspace/", ".github/", ".pr/", ".claude/")
EXCLUDED_FILES = {
    "CLAUDE.md",
    "README.md",
    # قواعد حزمة الأسلوب المولّدة من docs/inputs/g1/style/ (T-109): بيانات الحزمة تنقل العبارات
    # المرصودة نفسها وأسباب حظرها، ومصدرها تحت docs/ مستثنى أصلاً. ملف واحد بعينه، لا بادئة.
    "config/text_gate/style-pack-v3.json",
}
LOCK_SUFFIX = ".lock"


def scan_text(text: str) -> list[tuple[int, str]]:
    findings: list[tuple[int, str]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if ALLOW in line:
            continue
        for pattern in PATTERNS:
            match = pattern.search(line)
            if match:
                findings.append((number, match.group(0)))
    return findings


def in_scope(path: str) -> bool:
    return (
        not path.startswith(EXCLUDED_PREFIXES)
        and path not in EXCLUDED_FILES
        and not path.endswith(LOCK_SUFFIX)
    )


def scan_files(root: Path, paths: Iterable[str]) -> list[str]:
    report: list[str] = []
    for path in sorted(p for p in paths if in_scope(p)):
        try:
            text = (root / path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue  # ملفات ثنائية أو محذوفة
        for number, term in scan_text(text):
            report.append(f"{path}:{number}: ادعاء مطلق: {term!r}")
    return report


def tracked_files(root: Path) -> list[str]:
    result = subprocess.run(  # noqa: S603 - أمر ثابت
        ["git", "ls-files", "-z"],  # noqa: S607 - git من PATH في CI
        cwd=root,
        check=True,
        capture_output=True,
    )
    # -z: المسار خام بلا اقتباس، فالأسماء العربية لا تصير "\330\252..." فتفلت من الاستثناءات
    return [p for p in result.stdout.decode("utf-8").split("\0") if p]


def main() -> int:
    report = scan_files(ROOT, tracked_files(ROOT))
    for line in report:
        print(line)
    return 1 if report else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # طرفية Windows
    sys.exit(main())

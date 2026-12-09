"""قفل التبعيات بالبصمات (T-003، شرط Q-04).

ملفا القفل:
- ``requirements.lock``: تبعيات التشغيل وحدها (تثبّتها صورة api و worker).
- ``requirements-dev.lock``: التشغيل + أدوات التطوير والـ CI.

الأوامر:
- ``compile``: يولّد الملفين من ``pyproject.toml`` بـ uv (حل شامل لكل المنصات، Python 3.12).
- ``verify``: فحص دون اتصال: كل تثبيت مباشر في pyproject موجود في القفل بالإصدار نفسه،
  وكل حزمة في القفل مثبتة بـ ``==`` ومعها بصمة واحدة على الأقل.
- ``drift``: يعيد التوليد في مجلد مؤقت ويقارن؛ يفشل إن خرج القفل عن pyproject.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = ROOT / "pyproject.toml"
PYTHON_VERSION = "3.12"
# لا إصدار أحدث من هذا التاريخ في القفل: عمر أسبوعين على الأقل عند التوليد،
# وحل قابل لإعادة الإنتاج.
# يُرفع عمداً في PR يحدّث القفل، لا آلياً.
EXCLUDE_NEWER = "2026-11-25T00:00:00Z"
LOCKS: dict[str, tuple[str, ...]] = {
    "requirements.lock": (),
    "requirements-dev.lock": ("--extra", "dev"),
}
COMPILE_COMMAND = "python scripts/ci/lockfile.py compile"

_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;\\]+)")
_HASH = re.compile(r"--hash=sha256:[0-9a-f]{64}")


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass
class LockEntry:
    name: str
    version: str
    hashes: list[str] = field(default_factory=list)


def parse_lock(text: str) -> dict[str, LockEntry]:
    """يحلل ملف قفل بصيغة pip (سطر الحزمة ثم أسطر ``--hash`` المتصلة)."""
    entries: dict[str, LockEntry] = {}
    current: LockEntry | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _PIN.match(line)
        if match:
            current = LockEntry(normalize(match.group(1)), match.group(2))
            entries[current.name] = current
        elif current is None:
            raise ValueError(f"سطر غير متوقع في القفل: {line!r}")
        current.hashes.extend(_HASH.findall(line))
    return entries


def direct_pins(pyproject: dict[str, object], extras: tuple[str, ...]) -> dict[str, str]:
    """التثبيتات المباشرة ``name==version`` من pyproject (التشغيل + الإضافات المطلوبة)."""
    project = pyproject["project"]
    if not isinstance(project, dict):
        raise ValueError("القسم [project] مفقود في pyproject")
    specs = list(project.get("dependencies", []))
    optional = project.get("optional-dependencies", {})
    for extra in extras:
        specs.extend(optional.get(extra, []))
    pins: dict[str, str] = {}
    for spec in specs:
        match = _PIN.match(spec)
        if not match:
            raise ValueError(f"تبعية غير مثبتة بـ == في pyproject: {spec!r}")
        pins[normalize(match.group(1))] = match.group(2)
    return pins


def verify(pyproject: dict[str, object], lock_text: str, extras: tuple[str, ...]) -> list[str]:
    """يعيد قائمة المخالفات (فارغة = سليم)."""
    errors: list[str] = []
    entries = parse_lock(lock_text)
    if not entries:
        errors.append("القفل فارغ")
    for name, entry in entries.items():
        if not entry.hashes:
            errors.append(f"{name}=={entry.version} بلا بصمة")
    for name, version in direct_pins(pyproject, extras).items():
        locked = entries.get(name)
        if locked is None:
            errors.append(f"{name} في pyproject وليس في القفل")
        elif locked.version != version:
            errors.append(f"{name}: pyproject={version} والقفل={locked.version}")
    return errors


def _extras(args: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(a for a in args if not a.startswith("--"))


def compile_locks(out_dir: Path) -> None:
    for lock, extra_args in LOCKS.items():
        cmd = [
            "uv",
            "pip",
            "compile",
            str(PYPROJECT),
            *extra_args,
            "--universal",
            "--python-version",
            PYTHON_VERSION,
            "--generate-hashes",
            "--exclude-newer",
            EXCLUDE_NEWER,
            "--custom-compile-command",
            COMPILE_COMMAND,
            "--quiet",
            "-o",
            str(out_dir / lock),
        ]
        subprocess.run(cmd, check=True, cwd=ROOT)  # noqa: S603 - أمر ثابت


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["compile", "verify", "drift"])
    args = parser.parse_args(argv)
    if args.command == "compile":
        compile_locks(ROOT)
        return 0
    pyproject = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    if args.command == "verify":
        failed = False
        for lock, extra_args in LOCKS.items():
            errors = verify(
                pyproject, (ROOT / lock).read_text(encoding="utf-8"), _extras(extra_args)
            )
            for error in errors:
                print(f"{lock}: {error}")
            failed = failed or bool(errors)
        return 1 if failed else 0
    with tempfile.TemporaryDirectory() as tmp:
        for lock in LOCKS:
            shutil.copy(ROOT / lock, Path(tmp) / lock)  # تفضيلات الإصدارات الحالية
        compile_locks(Path(tmp))
        drifted = [
            lock
            for lock in LOCKS
            if (Path(tmp) / lock).read_text(encoding="utf-8")
            != (ROOT / lock).read_text(encoding="utf-8")
        ]
    for lock in drifted:
        print(f"{lock}: خرج عن pyproject.toml. شغّل: {COMPILE_COMMAND}")
    return 1 if drifted else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # طرفية Windows
    sys.exit(main(sys.argv[1:]))

"""قفل التبعيات بالبصمات (T-003، شرط Q-04).

ملفا القفل:
- ``requirements.lock``: تبعيات التشغيل وحدها (تثبّتها صورة api و worker).
- ``requirements-dev.lock``: التشغيل + أدوات التطوير والـ CI.

الأوامر:
- ``compile``: يولّد الملفين من ``pyproject.toml`` بـ uv (حل شامل لكل المنصات، Python 3.12).
- ``verify``: فحص دون اتصال: كل تثبيت مباشر في pyproject موجود في القفل بالإصدار نفسه،
  وكل حزمة في القفل مثبتة بـ ``==`` ومعها بصمة واحدة على الأقل.
- ``drift``: يعيد التوليد في مجلد مؤقت ويقارن؛ يفشل إن خرج القفل عن pyproject.
- ``wheels``: ينزّل قفل التشغيل لـ CPython 3.12 على musllinux x86_64 بعجلات فقط (صورة Alpine)؛
  يفشل ويسمّي كل حزمة بلا عجلة musl أو عجلة نقية. كان سيكشف duckdb قبل بناء الصورة (Q-281).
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
EXCLUDE_NEWER = "2026-11-27T00:00:00Z"
LOCKS: dict[str, tuple[str, ...]] = {
    "requirements.lock": (),
    "requirements-dev.lock": ("--extra", "dev"),
}
COMPILE_COMMAND = "python scripts/ci/lockfile.py compile"
# الصورة مبنية على python:3.12-alpine (musl)، فلا تُقبل حزمة تحتاج بناءً من المصدر (Q-281).
WHEELS_LOCK = "requirements.lock"
MUSL_PLATFORMS = ("musllinux_1_2_x86_64", "musllinux_1_1_x86_64")
# ما يكتبه pip حين لا توزيعة تطابق القيود (لا عجلة للمنصة)، تمييزاً له عن أعطال الشبكة.
_NO_DIST = "No matching distribution found"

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


def lock_blocks(text: str) -> dict[str, str]:
    """كتلة كل حزمة في القفل كما هي (سطر التثبيت بعلامته وأسطر البصمات)، لتنزيلها منفردة."""
    blocks: dict[str, list[str]] = {}
    current: list[str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _PIN.match(line)
        if match:
            current = blocks.setdefault(normalize(match.group(1)), [])
        elif current is None:
            raise ValueError(f"سطر غير متوقع في القفل: {line!r}")
        current.append(raw)
    return {name: "\n".join(lines) + "\n" for name, lines in blocks.items()}


def wheels_command(requirements: Path, dest: Path) -> list[str]:
    platforms = [arg for platform in MUSL_PLATFORMS for arg in ("--platform", platform)]
    return [
        sys.executable,
        "-m",
        "pip",
        "download",
        "--only-binary=:all:",
        *platforms,
        "--python-version",
        PYTHON_VERSION,
        "--implementation",
        "cp",
        "--abi",
        "cp" + PYTHON_VERSION.replace(".", ""),
        "--no-deps",
        "--require-hashes",
        "-r",
        str(requirements),
        "-d",
        str(dest),
    ]


def _download(requirements: Path, dest: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - أمر ثابت
        wheels_command(requirements, dest), capture_output=True, text=True, cwd=ROOT
    )


def missing_wheels(lock_text: str, work: Path) -> tuple[list[str], str]:
    """الحزم التي لا عجلة musl ولا عجلة نقية لها، ومخرجات pip إن فشل لسبب آخر.

    تنزيل واحد للقفل كله؛ وإن فشل (pip يقف عند أول حزمة) يُعاد لكل حزمة منفردة لتسمية الجميع.
    """
    lock = work / "lock.txt"
    lock.write_text(lock_text, encoding="utf-8")
    first = _download(lock, work / "wheels")
    if first.returncode == 0:
        return [], ""
    missing: list[str] = []
    other: list[str] = []
    for name, block in lock_blocks(lock_text).items():
        single = work / f"{name}.txt"
        single.write_text(block, encoding="utf-8")
        result = _download(single, work / "wheels")
        output = (result.stdout + result.stderr).strip()
        if result.returncode == 0:
            continue
        if _NO_DIST in output:
            missing.append(name)
        else:
            other.append(output)
    if not missing and not other:
        other.append((first.stdout + first.stderr).strip())
    return missing, "\n".join(other)


def wheels(lock_path: Path) -> int:
    entries = parse_lock(lock_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        missing, failure = missing_wheels(lock_path.read_text(encoding="utf-8"), Path(tmp))
    for name in missing:
        entry = entries[name]
        print(
            f"{lock_path.name}: {entry.name}=={entry.version} بلا عجلة musl ولا عجلة نقية "
            f"({', '.join(MUSL_PLATFORMS)}، cp{PYTHON_VERSION.replace('.', '')}). "
            "بناء صورة Alpine سيحاول البناء من المصدر"
        )
    if failure:
        print(f"{lock_path.name}: فشل pip download لسبب غير حزمة بعينها:\n{failure}")
    return 1 if missing or failure else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["compile", "verify", "drift", "wheels"])
    args = parser.parse_args(argv)
    if args.command == "compile":
        compile_locks(ROOT)
        return 0
    if args.command == "wheels":
        return wheels(ROOT / WHEELS_LOCK)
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

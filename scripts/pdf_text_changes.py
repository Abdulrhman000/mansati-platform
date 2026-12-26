"""كم صفحة يتغير نصها بين قارئ PDF في التزام سابق والقارئ الحالي (T-407). قراءة فقط: لا يكتب ملفاً
ولا يتصل بقاعدة ولا شبكة، ولا يطبع نصاً ولا اسم ملف. الناتج أعداد وأرقام ملفات وصفحات.

من جذر المستودع::

    python -m scripts.pdf_text_changes --pack <مجلد الحزمة> --key-file <ملف المفتاح>
    python -m scripts.pdf_text_changes --folder <مجلد فيه ملفات PDF>

``--old`` التزام القارئ السابق. الحزمة تُقرأ كما يقرؤها ``install``: صفحة نصها معتمد لا تُستخرج فلا
تُعد. الأعمدة: الصفحات، والمتغيرة، ومنها ما تغيّر فيه تسلسل الأرقام كما تُقرأ (الترتيب أو الالتصاق أو
الإشارة)، والباقي مسافات أو كلمات. وتُذكر أرقام صفحات النوع الأول ليراجعها إنسان على الأصل. ويُذكر
عدد الصفحات التي يتغير حكم فحص التلف فيها، لأنه قد يغيّر قبول الملف في الفهرس.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

from app.framework.library import text
from app.framework.library.pack import PackInvalid, PackLimits, PackReader, ranges, read_key
from app.integration import pdf
from app.integration.api import FileRejected, ImportLimits, pdf_page_texts

ROOT = Path(__file__).resolve().parents[1]
BEFORE_T407 = "ce65198"
_NUMBER = re.compile(r"[-+−–±<>≤≥]?\d+(?:[.,/:٫٬-]\d+)*%?")


def old_reader(ref: str) -> Any:
    """``page_text`` من ``pdf_lines.py`` في الالتزام ``ref``؛ كان ملفاً مستقلاً قبل T-407."""
    source = subprocess.run(  # noqa: S603
        ["git", "show", f"{ref}:app/integration/pdf_lines.py"],  # noqa: S607
        cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode()  # fmt: skip
    module = ModuleType("old_pdf_lines")
    sys.modules[module.__name__] = module
    exec(compile(source, module.__name__, "exec"), module.__dict__)  # noqa: S102 - كود المستودع
    return module.page_text


def sources(args: argparse.Namespace) -> Iterator[tuple[int, bytes, set[int] | None]]:
    """(رقم الملف، محتواه، صفحات نصها معتمد)؛ ``None``: الملف كله من نص معتمد."""
    if args.folder is not None:
        for number, path in enumerate(sorted(args.folder.rglob("*.pdf")), start=1):
            yield number, path.read_bytes(), set()
        return
    reader = PackReader(args.pack, read_key(args.key_file), PackLimits.from_defaults())
    for number, entry in enumerate(reader.manifest.files, start=1):
        approved: set[int] | None = set()
        if entry.text_object is not None:
            pages = reader.text_pages(number)
            approved = None if pages.covers == "all" else {p.page for p in pages.pages}
        yield number, reader.content(number), approved


def main() -> int:
    parser = argparse.ArgumentParser(prog="scripts.pdf_text_changes")
    given = parser.add_mutually_exclusive_group(required=True)
    given.add_argument("--pack", type=Path)
    given.add_argument("--folder", type=Path)
    parser.add_argument("--key-file", type=Path)
    parser.add_argument("--old", default=BEFORE_T407)
    args = parser.parse_args()
    if args.pack is not None and args.key_file is None:
        parser.error("--pack يحتاج --key-file")
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    old, limits = old_reader(args.old), ImportLimits.from_defaults()
    checks = PackLimits.from_defaults()
    total = changed = numeric = 0
    try:
        for number, data, approved in sources(args):
            if approved is None:
                print(f"الملف {number}: نصه كله معتمد، فلا يتأثر")
                continue
            try:
                now = pdf_page_texts(data, limits)
                with mock.patch.object(pdf, "page_text", old):
                    before = pdf_page_texts(data, limits)
            except FileRejected as exc:
                print(f"الملف {number}: لا يُستخرج نصه ({exc.code})")
                continue
            pairs = [(n, a, b) for n, (a, b) in enumerate(zip(before, now, strict=True), start=1)
                     if n not in approved]  # fmt: skip
            other = [n for n, a, b in pairs if a != b]
            digits = [n for n, a, b in pairs if _NUMBER.findall(a) != _NUMBER.findall(b)]
            verdicts = sum(
                len({text.damaged(t, checks.max_single_letter_share, checks.min_arabic_words)
                     for t in (a, b)}) == 2 for _, a, b in pairs)  # fmt: skip
            total, changed, numeric = (
                total + len(pairs), changed + len(other), numeric + len(digits))  # fmt: skip
            print(f"الملف {number}: صفحات {len(pairs)}، متغيرة {len(other)}، منها أرقامها "
                  f"{len(digits)}" + (f" ({ranges(digits)})" if digits else "")
                  + (f"، وتغيّر حكم التلف في {verdicts}" if verdicts else ""))  # fmt: skip
    except PackInvalid as exc:
        print(f"رُفض: {exc}", file=sys.stderr)
        return 1
    print(f"المجموع: صفحات {total}، متغيرة {changed}، منها أرقامها {numeric}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

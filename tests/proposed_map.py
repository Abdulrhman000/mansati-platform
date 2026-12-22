"""خريطة المراجع بمقترح T-120 (``.pr/phase-a-library-search-map.md``): الأصل محمي، ويضمه المعماري.
بلا أثر على خريطة ضُم إليها المقترح."""

from __future__ import annotations

import re
from pathlib import Path

PROPOSAL = Path(__file__).resolve().parents[1] / ".pr" / "phase-a-library-search-map.md"
REMOVED = ("ae-services-design", "ae-digital-policies-2021", "ae-data-policies-2026")
_ROW = re.compile(r"^\| `([a-z0-9.-]+)` \|")


def proposed(text: str) -> str:
    blocks = re.findall(r"```map \w+ after=(\S+)\n(.*?)\n```", PROPOSAL.read_text(encoding="utf-8"),
                        re.DOTALL)  # fmt: skip
    after = {anchor: rows.split("\n") for anchor, rows in blocks}
    mine = {m[1] for rows in after.values() for r in rows if (m := _ROW.match(r))} | set(REMOVED)
    out = []
    for line in text.split("\n"):
        found = _ROW.match(line)
        if found and found[1] in mine:
            continue
        out.append(line)
        if found:
            out += after.pop(found[1], [])  # أول ظهور: جدول المراجع لا جدول المساطر
    assert not after
    return "\n".join(out)

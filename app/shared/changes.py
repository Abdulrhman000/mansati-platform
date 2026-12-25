"""ما يعتمده إنسان في مسودة إعداد (صندوق الاعتماد، T-211-cont): قيمها التي تختلف عما يسري الآن."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import datetime
from typing import Any

_SAID = {None: "بلا قيمة", True: "نعم", False: "لا"}


def _leaves(value: Any, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, Mapping):
        for key in value:
            yield from _leaves(value[key], f"{path}.{key}" if path else str(key))
    elif isinstance(value, (list, tuple)) and any(isinstance(v, Mapping) for v in value):
        for at, item in enumerate(value, 1):
            yield from _leaves(item, f"{path}.{at}")
    elif isinstance(value, (list, tuple)):
        yield path, "، ".join(map(str, value)) or "قائمة فارغة"
    else:
        yield path, _SAID[value] if value is None or isinstance(value, bool) else str(value)


def changes(before: Mapping[str, Any] | None, after: Mapping[str, Any]) -> list[dict[str, Any]]:
    """كل قيمة اختلفت بموضعها ونصيها؛ ``None``: لا قيمة في تلك الجهة. وما لم يتغير لا يُذكر."""
    old, new = dict(_leaves(before or {}, "")), dict(_leaves(after, ""))
    keys = dict.fromkeys((*new, *old))
    return [{"path": k, "before": old.get(k), "after": new.get(k)}
            for k in keys if old.get(k) != new.get(k)]  # fmt: skip


def draft_waiting(
    title: str, version: int, sha256: str, since: datetime, before: Mapping[str, Any] | None,
    after: Mapping[str, Any], against_ar: str,
) -> dict[str, Any]:  # fmt: skip
    """عنصر مسودة تنتظر معتمدها: رقمها وبصمتها لمسار الاعتماد، وفرقها عن ``against_ar``."""
    return {"id": str(version), "title_ar": f"{title}، النسخة {version}",
            "since": since.isoformat(),
            "draft": {"version": version, "content_sha256": sha256, "against_ar": against_ar,
                      "changes": changes(before, after)}}  # fmt: skip

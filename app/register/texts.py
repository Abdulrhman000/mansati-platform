"""نصوص التبرير والمسارات: ``config/register/justifications.json`` (T-206)، للبطاقة وللتقارير."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

TEXTS_PATH = Path(__file__).resolve().parents[2] / "config" / "register" / "justifications.json"


@lru_cache(maxsize=1)
def load_texts(path: Path = TEXTS_PATH) -> dict[str, Any]:
    texts: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return texts


def path_labels() -> dict[str, str]:
    """اسم كل مسار من مسارات التصفير الثمانية (C25)."""
    return {code: path["label_ar"] for code, path in load_texts()["paths"].items()}

"""طلب لكل مسار في الواجهة من مخططها نفسه (T-214)، وكل نص حر فيه مدخل عدائي غير ضار.

لا يدّعي بلوغ منطق كل مسار: المعرّفات عشوائية، فكثير منها يُرفض بـ 403 أو 404 أو 422. ما يُختبر أن
المدخل لا يصير خطأ داخلياً ولا أمراً، أياً كان موضع رفضه."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator, Mapping
from typing import Any
from urllib.parse import quote, urlencode

from app.main import create_app

NUL = "x\x00y"
SQL = "x'); DROP TABLE audit.events;--\r\nCRITICAL forged"
SURROGATE = "\ud800x"
_FORMATS = {"date": "2026-01-01", "date-time": "2026-01-01T00:00:00Z"}
_SCALARS = {"integer": 1, "number": 1, "boolean": False}


def _sample(schema: Mapping[str, Any], defs: Mapping[str, Any], text: str, depth: int = 0) -> Any:
    if "$ref" in schema:
        schema = defs[schema["$ref"].rsplit("/", 1)[-1]]
    options = [o for key in ("anyOf", "oneOf", "allOf") for o in schema.get(key, ())
               if o.get("type") != "null"]  # fmt: skip
    if options and depth < 8:
        return _sample(options[0], defs, text, depth + 1)
    if "enum" in schema:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    kind = schema.get("type")
    if depth < 8 and (kind == "object" or "properties" in schema):
        fields = schema.get("properties", {})
        return {k: _sample(v, defs, text, depth + 1) for k, v in fields.items()}
    if kind == "array":
        return [_sample(schema.get("items", {}), defs, text, depth + 1)]
    if kind in _SCALARS:
        return schema.get("minimum", _SCALARS[kind])
    if schema.get("format") == "uuid":
        return str(uuid.uuid4())
    return _FORMATS.get(schema.get("format", ""), text)


def requests(text: str) -> Iterator[tuple[str, str, bytes | None]]:
    """(الطريقة، المسار، جسم JSON) لكل عملية عدا الخروج. الجسم الثنائي يُرسل فارغاً."""
    spec = create_app().openapi()
    defs = spec["components"]["schemas"]
    for path, operations in spec["paths"].items():
        if "logout" in path:
            continue
        for method, operation in operations.items():
            target, query = path, {}
            for p in operation.get("parameters", []):
                raw = str(_sample(p["schema"], defs, text)).encode("utf-8", "surrogatepass")
                if p["in"] == "path":
                    target = target.replace(f"{{{p['name']}}}", quote(raw, safe=""))
                elif p["in"] == "query":
                    query[p["name"]] = raw
            content = operation.get("requestBody", {}).get("content", {})
            body = None
            if "application/json" in content:
                value = _sample(content["application/json"]["schema"], defs, text)
                body = json.dumps(value).encode()
            yield method.upper(), target + (f"?{urlencode(query)}" if query else ""), body

"""التحقق من عقود البيانات (JSON Schema 2020-12، T-004).

العقود في ``docs/architecture/03-data-contracts/<name>.schema.json`` هي المرجع الحاكم.
- التحميل من ملفات المستودع فقط، والمخطط يُخزَّن بعد أول تحميل.
- ``$ref`` يُحل من سجل محلي يضم كل العقود؛ أي مرجع آخر يُرفض، ولا جلب عبر الشبكة.
- ``format`` (uuid و date-time و date) يُتحقق منه فعلاً بمدقق الصيغ، لا كتعليق.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource

CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "architecture" / "03-data-contracts"
SCHEMA_SUFFIX = ".schema.json"
REQUIRED_FORMATS = frozenset({"uuid", "date-time", "date"})

_NAME = re.compile(r"^[a-z][a-z0-9-]*$")
_FORMAT_CHECKER = Draft202012Validator.FORMAT_CHECKER

_missing_formats = REQUIRED_FORMATS - set(_FORMAT_CHECKER.checkers)
if _missing_formats:  # pragma: no cover - يحدث فقط إن نقصت تبعية مقفلة
    raise RuntimeError(
        "مدقق الصيغ لا يدعم: " + "، ".join(sorted(_missing_formats)) + ". ثبّت القفل كاملاً."
    )


class UnknownContractError(LookupError):
    """اسم عقد غير موجود أو غير صالح."""


@dataclass(frozen=True)
class ContractViolation:
    path: str
    keyword: str
    message: str


class ContractError(ValueError):
    """الكيان لا يطابق عقده."""

    def __init__(self, contract: str, violations: list[ContractViolation]) -> None:
        self.contract = contract
        self.violations = violations
        lines = [f"الكيان لا يطابق العقد {contract} ({len(violations)} مخالفة):"]
        lines += [f"- الحقل {v.path}: [{v.keyword}] {v.message}" for v in violations]
        super().__init__("\n".join(lines))


def list_contracts() -> list[str]:
    return sorted(
        p.name.removesuffix(SCHEMA_SUFFIX) for p in CONTRACTS_DIR.glob("*" + SCHEMA_SUFFIX)
    )


@cache
def load_schema(name: str) -> dict[str, Any]:
    """يحمّل مخطط العقد بالاسم (مثل ``agent-definition``) ويخزّنه."""
    if not _NAME.match(name):
        raise UnknownContractError(f"اسم عقد غير صالح: {name!r}")
    path = CONTRACTS_DIR / f"{name}{SCHEMA_SUFFIX}"
    if not path.is_file():
        raise UnknownContractError(f"لا يوجد عقد باسم {name!r} في {CONTRACTS_DIR.name}")
    schema: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return schema


def _no_remote(uri: str) -> Resource[Any]:
    """يرفض أي ``$ref`` خارج العقود المحلية بدل جلبه عبر الشبكة."""
    raise NoSuchResource(uri)


@cache
def _registry() -> Registry[Any]:
    resources = [
        (schema["$id"], Resource.from_contents(schema))
        for schema in (load_schema(name) for name in list_contracts())
    ]
    return Registry(retrieve=_no_remote).with_resources(resources)  # type: ignore[call-arg]


@cache
def _validator(name: str) -> Draft202012Validator:
    schema = load_schema(name)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, registry=_registry(), format_checker=_FORMAT_CHECKER)


def _path(error: ValidationError) -> str:
    return "/" + "/".join(str(part) for part in error.absolute_path) if error.absolute_path else "/"


def validate(contract_name: str, instance: Any) -> None:
    """يتحقق من ``instance`` مقابل العقد، ويرفع ``ContractError`` بكل المخالفات."""
    errors = sorted(
        _validator(contract_name).iter_errors(instance),
        key=lambda e: (list(map(str, e.absolute_path)), str(e.validator)),
    )
    if errors:
        raise ContractError(
            contract_name,
            [ContractViolation(_path(e), str(e.validator), e.message) for e in errors],
        )

"""``attribution_check``: قاعدة OPA التي تمنع احتساب الوفر مرتين (C21 ← C31، T-205؛ DS-07.R008).

المستدعي يصف ما يطالب به القيد من عمليات بفتراتها، وما هو محتسب من العمليات
نفسها، وكيف وُزّع وفره على مساهميه: مجموع الحصص هو الوفر نفسه بأصغر وحدة، لا أقل ولا أكثر.
القرار في ``app/policy/rego/mansati/attribution.rego`` ويُسجَّل، وتعذّره رفض برمزه (فشل مغلق).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.policy.authorize import Record, Subject, decide
from app.policy.opa import PolicyFailure

REASONS = frozenset({"double_count", "attribution_malformed", "shares_exceed_saving",
                     "shares_incomplete"})  # fmt: skip


@dataclass(frozen=True)
class Operation:
    key: str
    first: date
    last: date

    def document(self) -> dict[str, str]:
        return {"key": self.key, "from": self.first.isoformat(), "to": self.last.isoformat()}


@dataclass(frozen=True)
class Split:
    """توزيع وفر واحد على مساهميه، بوحدات صحيحة (سنتات، أو أجزاء من عشرة آلاف من الساعة)."""

    saving: int
    shares: tuple[int, ...]


@dataclass(frozen=True)
class Attribution:
    allowed: bool
    reason: str
    operations: tuple[str, ...] = ()
    """العمليات المحتسبة من قبل، حين يكون السبب ``double_count``."""


def attribution_input(
    operations: Iterable[Operation], counted: Iterable[Operation], splits: Iterable[Split] = ()
) -> dict[str, Any]:
    return {
        "claim": {
            "operations": [o.document() for o in operations],
            "splits": [{"saving": s.saving, "shares": list(s.shares)} for s in splits],
        },
        "counted": [o.document() for o in counted],
    }


def attribution_check(
    subject: Subject, entry_id: str, operations: Iterable[Operation],
    counted: Iterable[Operation], splits: Iterable[Split] = (),
) -> Attribution:  # fmt: skip
    record = Record(
        subject.tenant_id, ("system" if subject.system else "user", str(subject.user_id)),
        "roi.attribution", ("roi_entry", entry_id),
    )  # fmt: skip
    return decide("attribution", attribution_input(operations, counted, splits), record, _result,
                  lambda code: Attribution(False, code))  # fmt: skip


def _result(result: Mapping[str, Any]) -> tuple[Attribution, bool, str]:
    allowed, reason, keys = result.get("allowed"), result.get("reason"), result.get("operations")
    if not isinstance(keys, list):
        raise PolicyFailure("policy_error")
    if allowed is True and reason == "allowed":
        return Attribution(True, reason), True, reason
    if allowed is False and reason in REASONS:
        return Attribution(False, reason, tuple(map(str, keys))), False, reason
    raise PolicyFailure("policy_error")

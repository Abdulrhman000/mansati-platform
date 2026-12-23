"""``promotion_check``: شروط ترقية الوكيل مجتمعة في OPA (C24، C21؛ T-208؛ DS-09.R013، A15).

المستدعي يجمع الحقائق، والقرار في ``app/policy/rego/mansati/promotion.rego`` ويُسجَّل. تعذّره رفض."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.policy.authorize import Record, Subject, decide
from app.policy.opa import PolicyFailure

REASONS = frozenset({
    "promotion_malformed", "not_one_step", "score_not_measured", "score_not_current",
    "score_below_threshold", "dry_run_missing", "notice_open", "delegation_missing",
    "approval_missing", "approvers_not_separate",
})  # fmt: skip


def promotion_check(subject: Subject, agent_id: str, facts: Mapping[str, Any]) -> str | None:
    """``None`` للقبول، وإلا رمز السبب."""
    record = Record(
        subject.tenant_id, ("system" if subject.system else "user", str(subject.user_id)),
        "agent.promotion", ("agent", agent_id),
    )  # fmt: skip
    return decide("promotion", dict(facts), record, _result, lambda code: code)


def _result(result: Mapping[str, Any]) -> tuple[str | None, bool, str]:
    allowed, reason = result.get("allowed"), result.get("reason")
    if allowed is True and reason == "allowed":
        return None, True, "allowed"
    if allowed is False and reason in REASONS:
        return str(reason), False, str(reason)
    raise PolicyFailure("policy_error")

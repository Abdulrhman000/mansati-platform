"""أسباب التغطية ونتيجة المستخرج بلا قاعدة (T-411)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import get_args

import pytest

from app.integration.port import MESSAGES
from app.integration.sources import processing, reasons, scan, service
from app.integration.sources.routes import State

ATTEMPT = processing.Attempt(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4())


def test_every_reason_has_words_and_a_next_step():
    """كل رمز يكتبه الجرد أو المستخرج أو القاعدة له نص وخطوة."""
    from_scan = set(service.REASONS) - {scan.STORED}  # «حُفظ» ليس سبب تغطية: يصير «ينتظر»
    from_reading = reasons.FAILURES | {
        reasons.WHOLE, reasons.SOME_PAGES, reasons.NO_TEXT, reasons.NOT_YET, reasons.DIED,
        reasons.NEWER, reasons.EXHAUSTED}  # fmt: skip
    from_database = {"same_content", "excluded_by_person", "missing_from_source"}
    assert set(MESSAGES) <= from_scan
    assert set(reasons.REASONS) == from_scan | from_reading | from_database
    for text, action in reasons.REASONS.values():
        assert text.strip() and action.strip() and len(text) < 90


def test_there_are_six_states_and_the_route_knows_them():
    assert len(reasons.STATES) == 6 and set(reasons.LABELS) == set(reasons.STATES)
    assert get_args(State) == reasons.STATES


@pytest.mark.parametrize("pages", [
    [], [processing.Page(-1)], [processing.Page(5), processing.Page(3, blank=True)],
])  # fmt: skip
def test_a_result_that_says_nothing_or_contradicts_itself_is_refused(pages):
    with pytest.raises(ValueError, match="صفحة"):
        processing.report(None, ATTEMPT, pages, datetime.now(UTC))


def test_an_extractor_cannot_invent_a_reason():
    for reason in ("too_hard", reasons.WHOLE, reasons.NO_TEXT):
        with pytest.raises(ValueError, match="غير معرّف"):
            processing.fail(None, ATTEMPT, reason, datetime.now(UTC))


def test_the_limits_are_settings():
    limits = processing.AttemptLimits.from_defaults()
    assert limits.max_attempts >= 1 and limits.attempt_seconds >= 1

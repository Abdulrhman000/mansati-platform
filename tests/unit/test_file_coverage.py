"""أسباب التغطية ونتيجة المستخرج بلا قاعدة (T-411)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import get_args

import pytest

from app.integration.sources import processing, reasons
from app.integration.sources.routes import State

ATTEMPT = processing.Attempt(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4())


def test_every_reason_is_short():
    """والجدول كامل: ``test_archives.test_the_table_of_reasons_is_total``."""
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

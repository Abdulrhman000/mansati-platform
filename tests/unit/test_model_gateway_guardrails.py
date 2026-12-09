"""T-025b: حواجز المدخلات والمخرجات الحتمية (C9؛ DS-11.R002، DS-11.R003)."""

from __future__ import annotations

import pytest

from app.model_gateway.guardrails import (
    GuardrailRefused,
    GuardrailSettings,
    check_input,
    output_violation,
)
from app.model_gateway.interface import GatewayError
from app.shared.config import load_defaults

SETTINGS = GuardrailSettings(max_input_chars=20, max_messages=2, max_output_chars=30)


def test_settings_come_from_documented_defaults():
    defaults = load_defaults()
    settings = GuardrailSettings.from_defaults(defaults)
    assert settings.max_input_chars == defaults["model_gateway.guardrails.max_input_chars"].value
    assert settings.max_output_chars < defaults["model_gateway.http.max_response_bytes"].value
    assert GuardrailSettings.from_defaults() == settings


@pytest.mark.parametrize("field", ["max_input_chars", "max_messages", "max_output_chars"])
def test_settings_must_be_positive(field):
    values = {"max_input_chars": 1, "max_messages": 1, "max_output_chars": 1, field: 0}
    with pytest.raises(ValueError, match="موجبة"):
        GuardrailSettings(**values)


def test_input_within_limits_passes():
    check_input(
        [{"role": "user", "content": "x" * 10}, {"role": "user", "content": "y" * 10}], SETTINGS
    )


@pytest.mark.parametrize(
    ("messages", "code"),
    [
        ([{"role": "user", "content": "x" * 21}], "input_too_large"),
        ([{"role": "user", "content": "x" * 11}, {"role": "user", "content": "y" * 10}],
         "input_too_large"),
        ([{"role": "user", "content": ""}] * 3, "too_many_messages"),
    ],
)  # fmt: skip
def test_input_over_limits_is_a_policy_refusal(messages, code):
    with pytest.raises(GuardrailRefused) as err:
        check_input(messages, SETTINGS)
    assert err.value.code == code
    assert isinstance(err.value, GatewayError)


def test_output_length_applies_to_every_adapter_class():
    assert output_violation("ا" * 30, SETTINGS, hosted=False) is None
    assert output_violation("ا" * 31, SETTINGS, hosted=False) == "output_too_large"
    assert output_violation("ا" * 31, SETTINGS, hosted=True) == "output_too_large"


@pytest.mark.parametrize("leak", ["1087654321", "١٠٨٧٦٥٤٣٢١", "a@x.com", "0501234567"])
def test_unmasked_pii_from_a_hosted_adapter_is_a_leak(leak):
    assert output_violation(f"النص {leak}", SETTINGS, hosted=True) == "output_pii_leak"
    assert output_violation(f"النص {leak}", SETTINGS, hosted=False) is None


def test_placeholders_are_not_leaks():
    assert output_violation("العميل [ID_1] وحسابه [IBAN_1]", SETTINGS, hosted=True) is None

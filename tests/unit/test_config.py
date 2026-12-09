"""T-001: كل رقم في config/ إعداد بقيمة افتراضية ومصدر (P-01)."""

import pytest

from app.shared.config import ConfigError, load_defaults, parse_settings


def _leaf(**overrides):
    leaf = {"value": 1, "unit": "days", "status": "تقدير", "source": "02 §NFR"}
    leaf.update(overrides)
    return leaf


def test_defaults_file_loads_and_every_setting_is_documented():
    settings = load_defaults()
    assert settings
    for setting in settings.values():
        assert setting.source.strip()
        assert setting.unit.strip()


def test_known_defaults_match_their_source_documents():
    settings = load_defaults()
    assert settings["nfr.api_latency_p95_ms"].value == 500
    assert settings["backup.rpo"].value == 24
    assert settings["backup.rto"].value == 8
    assert settings["identity.mfa_reset.ttl"].value == 24  # Q-35
    assert settings["identity.mfa_reset.ttl"].value < settings["identity.invitation.ttl"].value


def test_nested_keys_are_dotted():
    settings = parse_settings({"a": {"b": {"c": _leaf(value=3)}}})
    assert settings["a.b.c"].value == 3


@pytest.mark.parametrize(
    "document",
    [
        {"limit": 5},
        {"x": {"value": 1}},
        {"x": _leaf(source="")},
        {"x": _leaf(unit="  ")},
        {"x": _leaf(status="مؤكد")},
        {"x": _leaf(value="10")},
        {"x": _leaf(value=True)},
        {"x": _leaf(extra=1)},
    ],
)
def test_undocumented_or_malformed_settings_are_rejected(document):
    with pytest.raises(ConfigError):
        parse_settings(document)

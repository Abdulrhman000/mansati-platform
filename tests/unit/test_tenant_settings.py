"""T-026a، Q-143: رفض الحقول غير القابلة للتعديل في ``tenant_settings._normalize`` (السطر 72)."""

import pytest

from app.identity.tenant_settings import SettingsInvalid, _normalize


def test_unknown_fields_are_refused_by_name_in_sorted_order():
    with pytest.raises(SettingsInvalid) as info:
        _normalize({"zeta": 1, "timezone": "Asia/Riyadh", "alpha": True})
    assert str(info.value) == "إعدادات غير قابلة للتعديل: alpha, zeta"


def test_known_fields_pass_through_normalized():
    values = _normalize({"timezone": "Asia/Riyadh", "sovereign_adapters": ["b", "a", "a"]})
    assert values == {"timezone": "Asia/Riyadh", "sovereign_adapters": ("a", "b")}

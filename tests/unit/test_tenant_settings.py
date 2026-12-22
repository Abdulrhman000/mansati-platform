"""T-026a، Q-143: رفض الحقول غير القابلة للتعديل في ``tenant_settings._normalize`` (السطر 72)؛
و T-109-cont2 (Q-242): السوق ``ae`` أو ``sa`` وحدهما، عند التأهيل وفي التعديل."""

import pytest

from app.identity.tenant_settings import SettingsInvalid, _normalize
from app.identity.users import create_tenant


def test_unknown_fields_are_refused_by_name_in_sorted_order():
    with pytest.raises(SettingsInvalid) as info:
        _normalize({"zeta": 1, "timezone": "Asia/Riyadh", "alpha": True})
    assert str(info.value) == "إعدادات غير قابلة للتعديل: alpha, zeta"


def test_known_fields_pass_through_normalized():
    values = _normalize({"timezone": "Asia/Riyadh", "sovereign_adapters": ["b", "a", "a"]})
    assert values == {"timezone": "Asia/Riyadh", "sovereign_adapters": ("a", "b")}


@pytest.mark.parametrize("entity", ["uae_federal", "abu_dhabi", "dubai", None])
def test_entity_jurisdiction_passes_through_and_may_be_undetermined(entity):
    assert _normalize({"entity_jurisdiction": entity}) == {"entity_jurisdiction": entity}


@pytest.mark.parametrize("entity", ["", "global", "tenant", "Dubai", 1])
def test_an_unknown_entity_jurisdiction_is_refused(entity):
    with pytest.raises(SettingsInvalid, match="اختصاص الجهة"):
        _normalize({"entity_jurisdiction": entity})


@pytest.mark.parametrize("market", ["ae", "sa"])
def test_market_passes_through(market):
    assert _normalize({"market": market}) == {"market": market}


@pytest.mark.parametrize("market", [None, "", "AE", "eg", "all", 1])
def test_unknown_or_empty_market_is_refused(market):
    with pytest.raises(SettingsInvalid, match="السوق يكون ae"):
        _normalize({"market": market})


@pytest.mark.parametrize("market", [None, "", "eg", "all"])
def test_onboarding_refuses_a_missing_or_unknown_market_before_touching_the_database(market):
    """Q-242: لا قيمة افتراضية، والرفض قبل أي كتابة (الاتصال لا يُمَس)."""
    with pytest.raises(SettingsInvalid):
        create_tenant(None, slug="s", name="ن", admin_email="a@b.test", admin_name="م",  # type: ignore[arg-type]
                      market=market)  # fmt: skip

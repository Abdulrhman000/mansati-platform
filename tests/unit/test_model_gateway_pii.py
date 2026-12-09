"""T-025a: كواشف البيانات الشخصية وإخفاؤها، بخانات تحقق صحيحة وخاطئة وبأنظمة الأرقام الثلاثة
(C9؛ DS-11.R003، DS-11.R002)."""

from __future__ import annotations

import pytest

from app.model_gateway.pii import (
    PiiVault,
    egyptian_id_valid,
    find_pii,
    iban_valid,
    luhn_valid,
    mask_messages,
    mask_text,
    normalize_digits,
)

SA_ID = "1087654321"
IQAMA = "2345678904"
UAE_ID = "784-1990-1234567-6"
EG_ID = "29001011234567"
SA_IBAN = "SA0380000000608010167519"
AE_IBAN = "AE070331234567890123456"
EG_IBAN = "EG380019000500000000263180002"
DE_IBAN = "DE89370400440532013000"

ARABIC_INDIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
EASTERN = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
SYSTEMS = [
    pytest.param(lambda s: s, id="ascii"),
    pytest.param(lambda s: s.translate(ARABIC_INDIC), id="arabic-indic"),
    pytest.param(lambda s: s.translate(EASTERN), id="eastern-arabic"),
]


def kinds(text: str) -> list[str]:
    return [m.kind for m in find_pii(text)]


def test_digit_normalisation_is_char_for_char():
    text = "رقم ١٢٣ و ۴۵۶ و 789"
    assert normalize_digits(text) == "رقم 123 و 456 و 789"
    assert len(normalize_digits(text)) == len(text)


@pytest.mark.parametrize("digits", SYSTEMS)
@pytest.mark.parametrize(
    ("value", "kind"),
    [
        (SA_ID, "ID"),
        (IQAMA, "ID"),
        (UAE_ID, "ID"),
        ("784199012345676", "ID"),
        (EG_ID, "ID"),
        (SA_IBAN, "IBAN"),
        ("SA03 8000 0000 6080 1016 7519", "IBAN"),
        (AE_IBAN, "IBAN"),
        (EG_IBAN, "IBAN"),
        (DE_IBAN, "IBAN"),
        ("+966 50 123 4567", "PHONE"),
        ("00966501234567", "PHONE"),
        ("0501234567", "PHONE"),
        ("+971-55-123-4567", "PHONE"),
        ("+20 100 123 4567", "PHONE"),
        ("01012345678", "PHONE"),
    ],
)
def test_valid_values_are_detected_in_every_digit_system(digits, value, kind):
    text = f"البيان: {digits(value)} انتهى"
    matches = find_pii(text)
    assert [m.kind for m in matches] == [kind]
    assert text[matches[0].start : matches[0].end] == digits(value)


@pytest.mark.parametrize("digits", SYSTEMS)
@pytest.mark.parametrize(
    "value",
    [
        "1087654322",  # Luhn خاطئ
        "2345678900",
        "784-1990-1234567-1",
        "784199012345671",
        "29013011234567",  # شهر 13
        "29001019934567",  # محافظة 99
        "49001011234567",  # قرن غير معروف
        "SA0480000000608010167519",  # mod-97 خاطئ
        "SA038000000060801016751",  # طول السعودية خاطئ
        "3087654321",  # لا يبدأ بـ 1 أو 2
        "12345678901",  # 11 رقماً
        "0601234567",
        "+966 40 123 4567",
        "+20 130 123 4567",
    ],
)
def test_invalid_checksums_and_shapes_are_not_masked(digits, value):
    assert find_pii(f"القيمة {digits(value)} فقط") == []


def test_ordinary_numbers_and_amounts_stay_visible():
    text = "بلغت النسبة 87.5 والمبلغ 1500000 ريال في 2026، والمعيار 3.2.1"
    assert find_pii(text) == []
    assert mask_text(text, PiiVault()) == text


def test_emails_are_detected():
    assert kinds("راسل Ali.Hassan+hr@gov.example.sa اليوم") == ["EMAIL"]
    assert kinds("ليس بريداً: a@b و @handle") == []


def test_checksum_helpers():
    assert luhn_valid(SA_ID) and not luhn_valid("1087654320")
    assert iban_valid(DE_IBAN) and not iban_valid("DE00370400440532013000")
    assert not iban_valid("SA03") and not iban_valid("1234567890123456")
    assert egyptian_id_valid(EG_ID) and not egyptian_id_valid("29002301234567")


def test_iban_followed_by_a_capital_word_keeps_the_word():
    text = "SA03 8000 0000 6080 1016 7519 IBAN"
    (match,) = find_pii(text)
    assert text[match.end :] == " IBAN"
    assert mask_text(text, PiiVault()) == "[IBAN_1] IBAN"


def test_lowercase_iban_is_detected():
    assert kinds("iban " + SA_IBAN.lower()) == ["IBAN"]


def test_overlaps_choose_the_earliest_longest_match():
    assert kinds(f"{SA_ID}@example.com") == ["EMAIL"]
    assert kinds(f"{SA_ID} و {SA_ID}") == ["ID", "ID"]


def test_masking_uses_stable_placeholders_per_call():
    vault = PiiVault()
    text = f"{SA_ID} ثم {IQAMA} ثم {SA_ID.translate(ARABIC_INDIC)} و A@x.com و a@X.com 0501234567"
    masked = mask_text(text, vault)
    assert masked == "[ID_1] ثم [ID_2] ثم [ID_1] و [EMAIL_1] و [EMAIL_1] [PHONE_1]"
    assert vault.counts == {"ID": 2, "EMAIL": 1, "PHONE": 1}


def test_mask_messages_shares_one_vault_and_keeps_the_original():
    original = [
        {"role": "system", "content": f"العميل {SA_ID}"},
        {"role": "user", "content": f"حوّل إلى {SA_IBAN} من {SA_ID}"},
    ]
    snapshot = [dict(m) for m in original]
    masked, vault = mask_messages(original)
    assert masked == [
        {"role": "system", "content": "العميل [ID_1]"},
        {"role": "user", "content": "حوّل إلى [IBAN_1] من [ID_1]"},
    ]
    assert original == snapshot
    assert vault.counts == {"ID": 1, "IBAN": 1}


def test_vault_and_matches_never_show_values():
    vault = PiiVault()
    mask_text(f"{SA_ID} {SA_IBAN} a@x.com", vault)
    shown = repr(vault) + str(vault) + repr(find_pii(SA_ID))
    for secret in (SA_ID, SA_IBAN, "a@x.com"):
        assert secret not in shown
    assert not hasattr(vault, "__dict__")

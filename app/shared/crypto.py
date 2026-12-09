"""مزودو المفتاح الرئيسي و AEAD (T-021، DS-11.R010، DS-11.R011).

التشفير بالمغلف: كل حقل يُشفَّر بـ AES-256-GCM بمفتاح بيانات، ومفتاح البيانات لا يُخزن إلا مغلفاً
بالمفتاح الرئيسي الذي يملكه ``KeyProvider`` (app/shared/keyring.py يدير مفاتيح البيانات).

المزودون:
- ``local_file``: للتطوير والاختبار فقط؛ يرفض الإقلاع في ``production``. الملف أسطر
  ``<النسخة> <المفتاح base64>``، وأعلى نسخة هي الحالية، والنسخ الأقدم تبقى لفك ما لم يُدوَّر بعد.
- ``kms`` و ``vault`` و ``hsm``: واجهات فقط. لا SDK سحابي ولا اتصال صادر في هذه المهمة.

المزود من ``config/key_provider.toml``، والبيئة من ``MANSATI_ENVIRONMENT``، ومسار الملف المحلي من
``MANSATI_LOCAL_MASTER_FILE``. لا قيم افتراضية مخفية: الناقص خطأ صريح (فشل مغلق).

أداة التطوير: ``python -m app.shared.crypto new-local-key <المسار>`` تضيف نسخة مفتاح جديدة.
"""

from __future__ import annotations

import base64
import binascii
import os
import secrets
import sys
import tomllib
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import NoReturn

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# ثوابت الخوارزمية لا إعدادات: AES-256 بمفتاح 32 بايت، و GCM بـ nonce 96 بت (NIST SP 800-38D).
KEY_BYTES = 32
NONCE_BYTES = 12
ENVIRONMENTS = frozenset({"development", "test", "production"})
PROVIDER_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "key_provider.toml"
LOCAL_KEY_PREFIX = "local-file:v"


class CryptoError(Exception):
    """فك تشفير فاشل: وسم لا يطابق (عبث أو بيانات مرتبطة مختلفة)، أو نسخة مفتاح غير متاحة."""


class KeyConfigError(ValueError):
    """إعداد مزود المفاتيح ناقص أو غير صالح، أو مزود محلي في الإنتاج."""


def seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    """AES-256-GCM: ``nonce || ciphertext || tag``. ``aad`` يربط النص المشفر بسياقه."""
    nonce = secrets.token_bytes(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def unseal(key: bytes, blob: bytes, aad: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], aad)
    except (InvalidTag, ValueError) as exc:
        raise CryptoError("تعذر فك التشفير: نص معدَّل أو سياق مختلف") from exc


@dataclass(frozen=True)
class WrappedKey:
    master_key_id: str
    ciphertext: bytes


class KeyProvider(ABC):
    """يغلف مفتاح البيانات ويفك تغليفه بالمفتاح الرئيسي. ``context`` بيانات مرتبطة إلزامية."""

    @abstractmethod
    def current_key_id(self) -> str:
        """معرّف نسخة المفتاح الرئيسي الحالية (التغليف الجديد والتدوير يستخدمانها)."""

    @abstractmethod
    def wrap(self, data_key: bytes, context: bytes) -> WrappedKey: ...

    @abstractmethod
    def unwrap(self, wrapped: WrappedKey, context: bytes) -> bytes: ...


def read_local_keys(path: Path) -> dict[int, bytes]:
    keys: dict[int, bytes] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            version_text, encoded = line.split()
            version, key = int(version_text), base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise KeyConfigError(f"سطر غير صالح في ملف المفاتيح المحلي {path}") from exc
        if len(key) != KEY_BYTES or version < 1 or version in keys:
            raise KeyConfigError(f"مفتاح غير صالح أو نسخة مكررة في {path}: {version}")
        keys[version] = key
    return keys


def add_local_key(path: Path) -> int:
    """يضيف نسخة مفتاح رئيسي جديدة (تصبح الحالية) ويعيد رقمها. للتطوير فقط."""
    keys = read_local_keys(path) if path.exists() else {}
    version = max(keys, default=0) + 1
    encoded = base64.b64encode(secrets.token_bytes(KEY_BYTES)).decode("ascii")
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
    with os.fdopen(os.open(path, flags, 0o600), "a", encoding="utf-8") as handle:
        handle.write(f"{version} {encoded}\n")
    return version


class LocalFileProvider(KeyProvider):
    def __init__(self, path: Path, environment: str) -> None:
        if environment == "production":
            raise KeyConfigError("مزود الملف المحلي للتطوير فقط ومرفوض في الإنتاج")
        self._keys = read_local_keys(path)
        if not self._keys:
            raise KeyConfigError(f"ملف المفاتيح المحلي فارغ: {path}")

    def current_key_id(self) -> str:
        return f"{LOCAL_KEY_PREFIX}{max(self._keys)}"

    def _key(self, key_id: str) -> bytes:
        version = key_id.removeprefix(LOCAL_KEY_PREFIX)
        key = self._keys.get(int(version)) if version.isdigit() else None
        if key is None:
            raise CryptoError(f"نسخة المفتاح الرئيسي غير متاحة: {key_id}")
        return key

    def wrap(self, data_key: bytes, context: bytes) -> WrappedKey:
        key_id = self.current_key_id()
        aad = context + b"|" + key_id.encode()
        return WrappedKey(key_id, seal(self._key(key_id), data_key, aad))

    def unwrap(self, wrapped: WrappedKey, context: bytes) -> bytes:
        aad = context + b"|" + wrapped.master_key_id.encode()
        return unseal(self._key(wrapped.master_key_id), wrapped.ciphertext, aad)


class _ExternalProvider(KeyProvider):
    """واجهة مزود خارجي بلا تنفيذ: لا SDK ولا اتصال صادر في T-021."""

    label = ""

    def __init__(self, environment: str) -> None:
        self.environment = environment

    def _unavailable(self) -> NoReturn:
        raise NotImplementedError(
            f"مزود {self.label} واجهة فقط في هذا الإصدار: لا SDK سحابي ولا اتصال صادر. "
            "تنفيذه مهمة لاحقة؛ استخدم local_file في التطوير."
        )

    def current_key_id(self) -> str:
        self._unavailable()

    def wrap(self, data_key: bytes, context: bytes) -> WrappedKey:
        self._unavailable()

    def unwrap(self, wrapped: WrappedKey, context: bytes) -> bytes:
        self._unavailable()


class KmsProvider(_ExternalProvider):
    label = "KMS"


class VaultProvider(_ExternalProvider):
    label = "Vault Transit"


class HsmProvider(_ExternalProvider):
    label = "HSM (PKCS#11)"


EXTERNAL_PROVIDERS: dict[str, type[_ExternalProvider]] = {
    "kms": KmsProvider,
    "vault": VaultProvider,
    "hsm": HsmProvider,
}


def configured_provider(path: Path = PROVIDER_CONFIG_PATH) -> str:
    with path.open("rb") as handle:
        name = tomllib.load(handle)["value"]
    if name != "local_file" and name not in EXTERNAL_PROVIDERS:
        raise KeyConfigError(f"مزود مفاتيح غير معروف في {path.name}: {name!r}")
    return str(name)


def provider_from_env(
    env: Mapping[str, str] | None = None, config_path: Path = PROVIDER_CONFIG_PATH
) -> KeyProvider:
    env = os.environ if env is None else env
    environment = env.get("MANSATI_ENVIRONMENT", "")
    if environment not in ENVIRONMENTS:
        raise KeyConfigError(f"MANSATI_ENVIRONMENT مطلوب، وقيمه: {', '.join(sorted(ENVIRONMENTS))}")
    name = configured_provider(config_path)
    if name in EXTERNAL_PROVIDERS:
        return EXTERNAL_PROVIDERS[name](environment)
    path = env.get("MANSATI_LOCAL_MASTER_FILE", "")
    if not path:
        raise KeyConfigError("MANSATI_LOCAL_MASTER_FILE مطلوب لمزود الملف المحلي")
    return LocalFileProvider(Path(path), environment)


@cache
def key_provider() -> KeyProvider:
    """المزود المهيأ للعملية (يُبنى عند أول حاجة إليه)."""
    return provider_from_env()


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "new-local-key":
        print("الاستخدام: python -m app.shared.crypto new-local-key <المسار>")
        return 2
    print(f"نسخة المفتاح المحلي الجديدة: {add_local_key(Path(argv[1]))}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))

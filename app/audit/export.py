"""تصدير سجل التدقيق موقّعاً والتحقق منه دون اتصال (C10، T-020؛ DS-11.R013، Q-07).

**الملف (JSON Lines، 02 C10):** سطر لكل حدث بترتيب ``seq``، نصه ``canonical_json`` للحدث كاملاً بـ
``hash`` (حتمي: النطاق نفسه يعطي الأسطر نفسها بايتاً ببايت)، ثم سطر أخير ``{"manifest": "<JWS>"}``.
الحقول غير محجوبة: السلسلة لا يُعاد حسابها إلا من الحدث كاملاً، فالتصدير يتطلب ``audit.export``.

**البيان (manifest):** JWS مضغوط بـ Ed25519 بالصيغة نفسها لتوقيع الرخصة (``app.commercial.api``)
لكن بنوع وثيقة مستقل ``EXPORT_TYPE``، فلا يُقبل بيان مكان رخصة أو كتالوج ولا العكس. يحمل: المستأجر،
والنطاق، والعدد، و ``prev_hash`` قبل أول حدث (مرساة الربط بالجزء السابق)، وأول ``hash`` وآخره، ونقطة
رأس السلسلة وقت التصدير ``head`` (Q-07: حذف الذيل بعد التصدير يُكشف بمقارنتها)، وبصمة SHA-256 لأسطر
الأحداث، ووقت التصدير.

**المفتاح:** مفتاح تثبيت خاص بالتصدير (لا مفتاح الرخص: خاصّه لا يغادر المالك، ADR-001 §5)، ملف PEM
لمفتاح Ed25519 خاص في ``MANSATI_AUDIT_EXPORT_KEY_FILE`` (سر Docker). غيابه ← لا تصدير (503)، لا
توقيع بمفتاح آخر. توليده وتوزيع مفتاحه العام بند للمالك.

**التحقق دون اتصال:** ``verify_export`` (أو ``python -m app.audit.export <ملف> <مفتاح.pem>``)
يثبت التوقيع والنوع، ثم يعيد حساب تجزئة كل حدث وروابطه، ويطابق العدد والحدود والبصمة مع البيان.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from app.audit.chain import GENESIS_HASH, canonical_json, event_hash, format_timestamp
from app.commercial.api import LicenseInvalid, TrustedKeys, sign, verify

EXPORT_TYPE = "mansati-audit-export+jwt"
FORMAT = "mansati-audit-export"
FORMAT_VERSION = 1
KEY_FILE_ENV = "MANSATI_AUDIT_EXPORT_KEY_FILE"


def key_id(public_key: Ed25519PublicKey) -> str:
    """``kid`` بتعريف الرخصة نفسه (أول 16 خانة hex من sha256 للمفتاح العام الخام)، فيطابق
    ما يتحقق به ``verify``؛ مكرر هنا لأن ``app.commercial.api`` لا يصدّره."""
    raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()[:16]


class ExportKeyMissing(Exception):  # noqa: N818 - حالة إعداد
    """لا مفتاح توقيع للتصدير في هذا التثبيت (أو الملف غير صالح)."""


class ExportInvalid(Exception):  # noqa: N818 - نتيجة تحقق
    """ملف تصدير لا يثبت. ``code`` رمز ثابت، والرسالة عربية."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ExportSigner:
    private_key: Ed25519PrivateKey

    @property
    def kid(self) -> str:
        return key_id(self.private_key.public_key())

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> ExportSigner:
        env = os.environ if env is None else env
        path = env.get(KEY_FILE_ENV, "").strip()
        if not path:
            raise ExportKeyMissing(f"{KEY_FILE_ENV} غير مضبوط")
        try:
            loaded = serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
        except (OSError, ValueError, TypeError) as exc:
            raise ExportKeyMissing(f"تعذّر تحميل مفتاح التصدير من {KEY_FILE_ENV}") from exc
        if not isinstance(loaded, Ed25519PrivateKey):
            raise ExportKeyMissing("مفتاح التصدير ليس Ed25519")
        return cls(loaded)

    def sign(self, manifest: Mapping[str, Any]) -> str:
        return sign(self.private_key, manifest, EXPORT_TYPE)


def event_line(event: Mapping[str, Any]) -> bytes:
    return canonical_json(dict(event)) + b"\n"


def stream(
    events: Iterable[Mapping[str, Any]],
    *,
    signer: ExportSigner,
    tenant_id: UUID,
    from_seq: int,
    to_seq: int,
    prev_hash: str,
    head: tuple[int, str] | None,
    exported_at: datetime,
    on_complete: Any = None,
) -> Iterator[bytes]:
    """أسطر الملف: الأحداث ثم البيان الموقع. ``on_complete(manifest)`` يُستدعى بعد آخر حدث وقبل
    البيان (تدقيق التصدير)؛ إن فشل لا يُكتب البيان، فالملف غير قابل للتحقق."""
    digest, count, first, last = hashlib.sha256(), 0, None, None
    for event in events:
        line = event_line(event)
        digest.update(line)
        count += 1
        first = first or str(event["hash"])
        last = str(event["hash"])
        yield line
    manifest: dict[str, Any] = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "tenant_id": str(tenant_id),
        "from_seq": from_seq,
        "to_seq": to_seq,
        "count": count,
        "prev_hash": prev_hash,
        "first_hash": first,
        "last_hash": last,
        "head": None if head is None else {"seq": head[0], "hash": head[1]},
        "events_sha256": digest.hexdigest(),
        "exported_at": format_timestamp(exported_at),
    }
    if on_complete is not None:
        on_complete(manifest)
    yield canonical_json({"manifest": signer.sign(manifest)}) + b"\n"


@dataclass(frozen=True)
class ExportReport:
    kid: str
    manifest: dict[str, Any]
    count: int


def _fail(code: str, message: str) -> ExportInvalid:
    return ExportInvalid(code, message)


def verify_export(data: bytes, public_keys: Iterable[Ed25519PublicKey]) -> ExportReport:
    """يثبت ملف تصدير كاملاً دون قاعدة ولا اتصال. أي خلل ← ``ExportInvalid`` برمز ثابت."""
    keys = {key_id(k): k for k in public_keys}
    lines = data.split(b"\n")
    if not lines or lines[-1] != b"" or len(lines) < 2:  # noqa: PLR2004 - بيان + سطر فارغ أخير
        raise _fail("malformed", "الملف لا ينتهي بسطر البيان")
    body, trailer = lines[:-2], lines[-2]
    try:
        wrapper = json.loads(trailer)
        token = wrapper["manifest"]
        if set(wrapper) != {"manifest"} or not isinstance(token, str):
            raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise _fail("malformed", "سطر البيان غير صالح") from exc
    try:
        kid, manifest = verify(token, TrustedKeys("offline", keys, None), EXPORT_TYPE)
    except LicenseInvalid as exc:
        raise _fail(f"signature_{exc.code}", "توقيع البيان غير صالح أو نوعه غير مقبول") from exc
    if manifest.get("format") != FORMAT or manifest.get("format_version") != FORMAT_VERSION:
        raise _fail("format", "صيغة التصدير غير معروفة")
    digest = hashlib.sha256()
    prev, seq, first, last = manifest["prev_hash"], int(manifest["from_seq"]), None, None
    for line in body:
        digest.update(line + b"\n")
        try:
            event = json.loads(line)
        except ValueError as exc:
            raise _fail("malformed", f"سطر حدث غير صالح عند {seq}") from exc
        if canonical_json(event) != line:
            raise _fail("not_canonical", f"الحدث {seq} ليس بصيغته الحتمية")
        if event.get("seq") != seq or event.get("tenant_id") != manifest["tenant_id"]:
            raise _fail("gap", f"تسلسل مكسور عند {seq}")
        if event.get("prev_hash") != prev:
            raise _fail("prev_hash", f"رابط مكسور عند {seq}")
        if event_hash(event) != event.get("hash"):
            raise _fail("hash", f"تجزئة لا تطابق المحتوى عند {seq}")
        first, last, prev, seq = first or event["hash"], event["hash"], event["hash"], seq + 1
    count = len(body)
    expected = (manifest["count"], manifest["first_hash"], manifest["last_hash"])
    if (count, first, last) != expected or digest.hexdigest() != manifest["events_sha256"]:
        raise _fail("manifest_mismatch", "محتوى الملف لا يطابق البيان")
    if count and seq - 1 != manifest["to_seq"]:
        raise _fail("manifest_mismatch", "النطاق لا يطابق البيان")
    if manifest["from_seq"] == 1 and manifest["prev_hash"] != GENESIS_HASH:
        raise _fail("prev_hash", "أول السلسلة بلا مرساة البداية")
    head = manifest["head"]
    if count and (head is None or head["seq"] < seq - 1 or
                  (head["seq"] == seq - 1 and head["hash"] != last)):  # fmt: skip
        raise _fail("head", "نقطة رأس السلسلة لا تطابق آخر حدث")
    return ExportReport(kid, manifest, count)


def load_public_key(path: Path) -> Ed25519PublicKey:
    loaded = serialization.load_pem_public_key(path.read_bytes())
    if not isinstance(loaded, Ed25519PublicKey):
        raise ValueError("المفتاح العام ليس Ed25519")
    return loaded


def main(argv: list[str]) -> int:
    """``python -m app.audit.export <ملف.jsonl> <مفتاح-عام.pem>...``: 0 إن ثبت، و 1 إن لم يثبت."""
    if len(argv) < 2:  # noqa: PLR2004
        print(
            "الاستخدام: python -m app.audit.export <ملف.jsonl> <مفتاح-عام.pem>...", file=sys.stderr
        )
        return 2
    try:
        report = verify_export(
            Path(argv[0]).read_bytes(), [load_public_key(Path(p)) for p in argv[1:]]
        )
    except ExportInvalid as exc:
        print(f"لم يثبت التصدير ({exc.code}): {exc}", file=sys.stderr)
        return 1
    m = report.manifest
    print(
        f"ثبت التصدير: {report.count} حدثاً من {m['from_seq']} إلى {m['to_seq']}،"
        f" المفتاح {report.kid}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))

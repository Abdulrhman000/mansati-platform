"""فحص تصدير جهة أو شهادة حذفها دون المنصة (C12، T-213-cont؛ ADR-005).

    python verify_export.py <مجلد التصدير> --key <المفتاح العام.pem>
    python verify_export.py --certificate <الشهادة> --key <المفتاح العام.pem>

يحتاج Python 3.10 أو أحدث وحده: لا قاعدة ولا شبكة ولا مكتبة. خذه وخذ المفتاح العام من جهة تثق بها،
لا من مجلد التصدير نفسه: من يغير المجلد يستطيع أن يغيرهما معه.

يثبت أن التوقيع بالمفتاح المعطى، وأن كل ملف في البيان كما كُتب ولا ملف زائد، وأن عدد الصفوف
كما في البيان، وأن بصمة كل دليل هي اسمه، وأن سلسلة التدقيق متصلة. ولا يثبت أن ما في المنصة لم يتغير
بعد وقت التصدير. رمز الخروج: 0 سليم، و 1 لم يثبت، و 3 سليم ومعه ملاحظات.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

EXPORT_TYPE = "mansati-tenant-export+jwt"
CERTIFICATE_TYPE = "mansati-deletion-certificate+jwt"
AUDIT_TYPE = "mansati-audit-export+jwt"
MANIFEST, SIGNATURE, AUDIT = "manifest.json", "manifest.jws", "audit/events.jsonl"
EVIDENCE = "evidence/"
SPKI = bytes.fromhex("302a300506032b6570032100")  # ترويسة مفتاح Ed25519 العام في PEM
CHUNK = 1 << 20


class Broken(Exception):  # noqa: N818 - نتيجة فحص
    """ما لم يثبت، بنص يقرؤه المستلم."""


# --- Ed25519 (RFC 8032): تحقق فقط، بلا سر، فلا يلزمه زمن ثابت ---

_P = 2**255 - 19
_Q = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, -1, _P) % _P
_ROOT = pow(2, (_P - 1) // 4, _P)
_Point = tuple[int, int, int, int]


def _add(a: _Point, b: _Point) -> _Point:
    x, y = (a[1] - a[0]) * (b[1] - b[0]) % _P, (a[1] + a[0]) * (b[1] + b[0]) % _P
    t, z = 2 * a[3] * b[3] * _D % _P, 2 * a[2] * b[2] % _P
    e, f, g, h = y - x, z - t, z + t, y + x
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _times(n: int, point: _Point) -> _Point:
    total: _Point = (0, 1, 1, 0)
    while n:
        if n & 1:
            total = _add(total, point)
        point, n = _add(point, point), n >> 1
    return total


def _point(data: bytes) -> _Point:
    y = int.from_bytes(data, "little")
    sign, y = y >> 255, y & ((1 << 255) - 1)
    square = (y * y - 1) * pow(_D * y * y + 1, -1, _P) % _P
    x = pow(square, (_P + 3) // 8, _P)
    if (x * x - square) % _P:
        x = x * _ROOT % _P
    if y >= _P or (x * x - square) % _P or (x == 0 and sign):
        raise Broken("التوقيع أو المفتاح ليس نقطة صالحة")
    x = _P - x if x & 1 != sign else x
    return x, y, 1, x * y % _P


_BASE = _point((4 * pow(5, -1, _P) % _P).to_bytes(32, "little"))


def signed_by(key: bytes, message: bytes, signature: bytes) -> bool:
    if len(signature) != 64 or len(key) != 32:  # noqa: PLR2004 - طولا RFC 8032
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _Q:
        return False
    h = int.from_bytes(hashlib.sha512(signature[:32] + key + message).digest(), "little") % _Q
    left, right = _times(s, _BASE), _add(_point(signature[:32]), _times(h, _point(key)))
    return ((left[0] * right[2] - right[0] * left[2]) % _P == 0
            and (left[1] * right[2] - right[1] * left[2]) % _P == 0)  # fmt: skip


def public_key(path: Path) -> bytes:
    body = "".join(x for x in path.read_text("ascii").splitlines() if not x.startswith("-----"))
    try:
        raw = base64.b64decode(body, validate=True)
    except ValueError as exc:
        raise Broken("ملف المفتاح العام غير صالح") from exc
    if not raw.startswith(SPKI) or len(raw) != len(SPKI) + 32:
        raise Broken("المفتاح ليس مفتاح Ed25519 عاماً")
    return raw[len(SPKI) :]


def payload(token: str, kind: str, key: bytes | None) -> dict[str, Any]:
    """حمولة وثيقة موقعة، بعد ثبوت نوعها وتوقيعها إن أُعطي المفتاح."""
    try:
        parts = token.strip().split(".")
        header, body, signature = (
            base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)) for p in parts)  # fmt: skip
        shown, found = json.loads(header), json.loads(body)
        kind_ok = shown["typ"] == kind and shown["alg"] == "EdDSA"
    except (ValueError, KeyError, TypeError) as exc:
        raise Broken("الوثيقة الموقعة غير مقروءة") from exc
    if not kind_ok or not isinstance(found, dict):
        raise Broken("الوثيقة الموقعة من نوع آخر")
    if key is not None and not signed_by(key, ".".join(parts[:2]).encode(), signature):
        raise Broken("التوقيع ليس بهذا المفتاح، أو تغير ما وُقع")
    return found


# --- المجلد ---


def _measure(path: Path) -> tuple[str, int, int]:
    digest, size, lines = hashlib.sha256(), 0, 0
    with path.open("rb") as handle:
        while data := handle.read(CHUNK):
            digest.update(data)
            size += len(data)
            lines += data.count(b"\n")
    return digest.hexdigest(), size, lines


def _files(folder: Path, manifest: dict[str, Any]) -> None:
    """كل ملف مذكور كما كُتب، ولا ملف غير مذكور ولا رابط."""
    listed = {entry["path"]: entry for entry in manifest["files"]}
    if len(listed) != len(manifest["files"]):
        raise Broken("ملف مذكور مرتين في البيان")
    found = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise Broken(f"رابط بدل ملف: {path.relative_to(folder).as_posix()}")
        if not path.is_dir():
            found[path.relative_to(folder).as_posix()] = path
    extra = sorted(set(found) - set(listed) - {MANIFEST, SIGNATURE})
    missing = sorted(set(listed) - set(found))
    if extra or missing:
        raise Broken(f"ملفات ناقصة: {missing[:5]}، وملفات زائدة: {extra[:5]}")
    for name, entry in listed.items():
        digest, size, lines = _measure(found[name])
        if (digest, size) != (entry["sha256"], entry["bytes"]):
            raise Broken(f"تغير محتوى الملف: {name}")
        if "lines" in entry and lines != entry["lines"]:
            raise Broken(f"عدد السطور يخالف البيان: {name}")
        if name.startswith(EVIDENCE) and digest != name.removeprefix(EVIDENCE):
            raise Broken(f"بصمة الدليل ليست اسمه: {name}")


def _rows(path: Path) -> Iterator[dict[str, Any]]:
    with path.open("rb") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise Broken(f"سطر غير صالح في {path.name}") from exc
            if not isinstance(row, dict):
                raise Broken(f"سطر ليس صفاً في {path.name}")
            yield row


def _tables(folder: Path, manifest: dict[str, Any]) -> int:
    total, lines = 0, {e["path"]: e.get("lines") for e in manifest["files"]}
    for table in manifest["tables"]:
        count = sum(1 for _ in _rows(folder / table["path"]))
        if (table["path"] not in lines) or not count == table["rows"] == lines[table["path"]]:
            raise Broken(f"عدد الصفوف يخالف البيان: {table['table']}")
        total += count
    return total


def _evidence(folder: Path, manifest: dict[str, Any]) -> int:
    """فهرس الأدلة يطابق ملفاتها، وعددها كما في البيان."""
    indexed = {row["sha256"] for row in _rows(folder / "evidence.jsonl")}
    stored = {e["path"].removeprefix(EVIDENCE) for e in manifest["files"]
              if e["path"].startswith(EVIDENCE)}  # fmt: skip
    if indexed != stored or len(stored) != manifest["evidence"]["count"]:
        raise Broken("فهرس الأدلة لا يطابق ملفاتها")
    return len(stored)


def _chain(path: Path, tenant: str, key: bytes | None) -> int:
    """سلسلة التدقيق من أولها: كل تجزئة تُعاد حسابها، ثم يُطابق بيانها الموقع."""
    previous, seq, digest = "0" * 64, 0, hashlib.sha256()
    trailer: dict[str, Any] | None = None
    for row in _rows(path):
        if trailer is not None:
            raise Broken("سطر بعد بيان سجل التدقيق")
        if set(row) == {"manifest"}:
            trailer = payload(row["manifest"], AUDIT_TYPE, key)
            continue
        seq += 1
        body = {k: v for k, v in row.items() if k != "hash"}
        text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        expected = hashlib.sha256(previous.encode() + text.encode()).hexdigest()
        if (row["seq"], row["tenant_id"], row["prev_hash"], row["hash"]) != (
                seq, tenant, previous, expected):  # fmt: skip
            raise Broken(f"سلسلة التدقيق مكسورة عند الحدث {seq}")
        previous = expected
        whole = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        digest.update(whole.encode() + b"\n")
    if trailer is None or (trailer["count"], trailer["events_sha256"], trailer["tenant_id"]) != (
            seq, digest.hexdigest(), tenant):  # fmt: skip
        raise Broken("سجل التدقيق لا يطابق بيانه")
    return seq


def check(folder: Path, key: bytes | None) -> dict[str, Any]:
    """يفحص المجلد كله، ويعيد أعداده وبيانه وملاحظاته، أو يرفع ``Broken``."""
    try:
        raw = (folder / MANIFEST).read_bytes()
        signed = payload((folder / SIGNATURE).read_text("ascii"), EXPORT_TYPE, key)
        if signed["manifest_sha256"] != hashlib.sha256(raw).hexdigest():
            raise Broken("البيان ليس الذي وُقع")
        manifest = json.loads(raw)
        tenant = manifest["tenant"]["id"]
        if signed["tenant_id"] != tenant:
            raise Broken("التوقيع لجهة أخرى")
        _files(folder, manifest)
        found = {
            "rows": _tables(folder, manifest), "evidence": _evidence(folder, manifest),
            "events": _chain(folder / AUDIT, tenant, key), "manifest": manifest,
        }  # fmt: skip
        notes = [] if key is not None else ["لم يُعط المفتاح العام، فلم يُفحص التوقيع"]
        for name, text in (("missing", "أدلة لم توجد في المخزن وقت التصدير"),
                           ("damaged", "أدلة لم تُفتح وقت التصدير")):  # fmt: skip
            if manifest["evidence"][name]:
                notes.append(f"{text}: {len(manifest['evidence'][name])}")
        if manifest["unreadable_fields"]:
            notes.append(f"حقول لم تُفتح: {sum(manifest['unreadable_fields'].values())}")
    except OSError as exc:
        raise Broken(f"ملف لا يُقرأ: {type(exc).__name__}") from exc
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Broken("بنية التصدير غير صالحة") from exc
    return {**found, "notes": notes}


def _certificate(path: Path, key: bytes | None) -> int:
    found = payload(path.read_text("ascii"), CERTIFICATE_TYPE, key)
    print(json.dumps(found, ensure_ascii=False, indent=2))
    if key is None:
        print("ملاحظة: لم يُعط المفتاح العام، فلم يُفحص التوقيع")
        return 3
    print("التوقيع سليم")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="verify_export", description="فحص تصدير جهة أو شهادة حذف")
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--certificate", type=Path)
    parser.add_argument("--key", type=Path)
    options = parser.parse_args(argv)
    if (options.folder is None) == (options.certificate is None):
        parser.error("مجلد تصدير أو شهادة، واحد منهما")
    try:
        key = None if options.key is None else public_key(options.key)
        if options.certificate is not None:
            return _certificate(options.certificate, key)
        found = check(options.folder, key)
    except (Broken, OSError, UnicodeDecodeError) as exc:
        print(f"لم يثبت: {exc if isinstance(exc, Broken) else type(exc).__name__}")
        return 1
    print(f"تصدير سليم: {len(found['manifest']['tables'])} جدولاً، و {found['rows']} صفاً،"
          f" و {found['evidence']} دليلاً، و {found['events']} حدث تدقيق")  # fmt: skip
    for note in found["notes"]:
        print(f"ملاحظة: {note}")
    return 3 if found["notes"] else 0


if __name__ == "__main__":  # pragma: no cover
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))

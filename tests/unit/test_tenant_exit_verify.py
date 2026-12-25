"""أداة فحص التصدير المستقلة (T-213-cont): توقيع Ed25519 بلا مكتبة، وقراءة المفتاح، والمخرجات."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.audit.tenant_exit import catalogue, rules
from app.audit.tenant_exit import verify_export as v
from app.commercial.api import sign
from app.shared.config import DEFAULTS_PATH, load_defaults

PEM = (ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo)


def _raw(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)


def test_the_tool_imports_nothing_outside_python_itself():
    tree = ast.parse(Path(v.__file__).read_text("utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {
        n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}  # fmt: skip
    assert {n.split(".")[0] for n in names} <= set(sys.stdlib_module_names)


def test_the_rfc_8032_vector():
    key = bytes.fromhex("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
    signature = bytes.fromhex(
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
        "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"
    )
    assert v.signed_by(key, b"\x72", signature)
    assert not v.signed_by(key, b"\x73", signature)


def test_it_agrees_with_the_library_and_refuses_every_flipped_part():
    for n in range(12):
        key, message = Ed25519PrivateKey.generate(), bytes([n]) * n
        signature, public = key.sign(message), _raw(key)
        assert v.signed_by(public, message, signature)
        for bad in (signature[:31] + bytes([signature[31] ^ 1]) + signature[32:],
                    signature[:32] + bytes([signature[32] ^ 1]) + signature[33:]):  # fmt: skip
            try:
                assert not v.signed_by(public, message, bad)
            except v.Broken:  # النقطة نفسها غير صالحة
                pass
        larger = (int.from_bytes(signature[32:], "little") + v._Q).to_bytes(32, "little")
        assert not v.signed_by(public, message, signature[:32] + larger)  # توقيع ثان للنص نفسه
        assert not v.signed_by(_raw(Ed25519PrivateKey.generate()), message, signature)
    assert not v.signed_by(public, message, signature[:-1])


def test_only_an_ed25519_public_key_is_read(tmp_path):
    key, path = Ed25519PrivateKey.generate(), tmp_path / "k.pem"
    path.write_bytes(key.public_key().public_bytes(*PEM))
    assert v.public_key(path) == _raw(key)
    path.write_bytes(generate_private_key(SECP256R1()).public_key().public_bytes(*PEM))
    with pytest.raises(v.Broken):
        v.public_key(path)
    path.write_text("-----BEGIN PUBLIC KEY-----\n***\n")
    with pytest.raises(v.Broken):
        v.public_key(path)


def test_a_document_of_another_type_is_refused():
    key = Ed25519PrivateKey.generate()
    token = sign(key, {"a": 1}, v.EXPORT_TYPE)
    assert v.payload(token, v.EXPORT_TYPE, _raw(key)) == {"a": 1}
    for text, kind in ((token, v.CERTIFICATE_TYPE), ("a.b", v.EXPORT_TYPE), ("", v.EXPORT_TYPE)):
        with pytest.raises(v.Broken):
            v.payload(text, kind, None)


def test_the_command_prints_a_certificate_and_says_when_it_was_not_checked(tmp_path, capsys):
    key, paper, pem = Ed25519PrivateKey.generate(), tmp_path / "c", tmp_path / "k.pem"
    paper.write_text(sign(key, {"x": "ص"}, v.CERTIFICATE_TYPE) + "\n")
    pem.write_bytes(key.public_key().public_bytes(*PEM))
    assert v.main(["--certificate", str(paper), "--key", str(pem)]) == 0
    assert v.main(["--certificate", str(paper)]) == 3
    assert "لم يُفحص التوقيع" in capsys.readouterr().out
    assert v.main(["--certificate", str(tmp_path / "none")]) == 1
    assert v.main([str(tmp_path)]) == 1  # مجلد بلا بيان
    with pytest.raises(SystemExit):
        v.main([])


def test_the_shipped_settings_hold_no_decision():
    known = load_defaults(DEFAULTS_PATH)
    assert {known[f"tenant_exit.{n}"].status for n in ("export_protection", "export_window_days")
            } == {"تقدير"}  # fmt: skip
    found = rules.current()
    assert found.export_blocked and found.deletion_blocked


def test_a_column_that_looks_like_a_secret_stops_the_export():
    for column, kind in (("api_token", "text"), ("client_secret", "text"), ("blob", "bytea"),
                         ("token_hash", "text")):  # fmt: skip
        table = catalogue.Table("a", "b", True, ("id", column), ("id uuid", f"{column} {kind}"))
        with pytest.raises(catalogue.Unclassified):
            catalogue.shown(table)
    table = catalogue.Table("a", "b", True, ("id", "note_enc", "input_tokens"),
                            ("id uuid", "note_enc bytea", "input_tokens integer"))  # fmt: skip
    assert catalogue.shown(table) == ["id", "note_enc", "input_tokens"]

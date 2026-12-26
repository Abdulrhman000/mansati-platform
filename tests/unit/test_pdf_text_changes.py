"""T-407: عدّ الصفحات التي يتغير نصها بين قارئين. الحزمة والنصوص مخترعة."""

from __future__ import annotations

import sys

import pytest

from scripts import pdf_text_changes
from tests.library_samples import KEY, entry, ident, pdf, text_json, write_pack


@pytest.fixture
def run(monkeypatch, capsys):
    def old(page) -> str:
        return page.extract_text().replace("20 10", "2010")

    monkeypatch.setattr(pdf_text_changes, "old_reader", lambda _: old)

    def call(*args) -> tuple[int, str]:
        monkeypatch.setattr(sys, "argv", ["x", *map(str, args)])
        monkeypatch.setattr(sys.stdout, "reconfigure", lambda **_: None, raising=False)
        return pdf_text_changes.main(), capsys.readouterr().out

    return call


def test_counts_without_any_text(tmp_path, run):
    (tmp_path / "سري.pdf").write_bytes(pdf(["Kites 20 10", "Red kites"]))
    (tmp_path / "تالف.pdf").write_bytes(b"x")
    code, out = run("--folder", tmp_path)
    assert code == 0
    assert "صفحات 2، متغيرة 1، منها أرقامها 1 (1)" in out and "unsupported_type" in out
    assert "المجموع: صفحات 2، متغيرة 1، منها أرقامها 1" in out
    assert "ites" not in out and "سري" not in out


def test_approved_pages_of_a_pack_are_not_counted(tmp_path, run):
    whole, part = pdf(["Kites 20 10"]), pdf(["Kites 20 10", "More 20 10"])
    all_text, listed = text_json(["نص"], whole), text_json(["نص"], part, covers="listed")
    pack = write_pack(tmp_path / "pack", [(whole, entry(whole, text_object=ident(all_text))),
                                          (part, entry(part, text_object=ident(listed)))],
                      (all_text, listed))  # fmt: skip
    key = tmp_path / "key"
    key.write_text(KEY.hex())
    code, out = run("--pack", pack, "--key-file", key)
    assert code == 0 and "الملف 1: نصه كله معتمد" in out
    assert "الملف 2: صفحات 1، متغيرة 1، منها أرقامها 1 (2)" in out
    key.write_text("0" * 64)
    assert run("--pack", pack, "--key-file", key)[0] == 1
    with pytest.raises(SystemExit):
        run("--pack", pack)

"""T-120: حزمة المكتبة المشفرة وأمرا المشغّل بلا قاعدة (CR-005؛ DS-11.R011): قراءة ما كتبه غير هذا
الكود، وكشف العبث، والفشل المغلق، ورفض غير المسموح للعملاء في الإنتاج، ولا اسم ملف ولا نص ولا مفتاح
في مخرج."""

from __future__ import annotations

import hashlib
import json
from datetime import date

import psycopg
import pytest

from app.framework.library import __main__ as cli
from app.framework.library import index, pack
from app.framework.library.pack import PackInvalid, PackLimits, PackReader
from app.integration.api import FileRejected, ImportLimits, pdf_page_texts
from tests.library_samples import (
    ARABIC,
    DESIGN_EDITION,
    KEY,
    LAB,
    REVIEWS,
    UNREADABLE,
    entry,
    ident,
    pdf,
    sealed,
    standard_pack,
    text_json,
    write_pack,
)

LIMITS = PackLimits.from_defaults()
SECRET = "ملف-سري-الاسم"  # noqa: S105 - اسم ملف
caps = lambda *a: PackLimits(*a, 20, 0.5, 0.12, 30)  # noqa: E731
GOVERNED = {"reference_id": "ae-services-design", "edition": DESIGN_EDITION}


def one(root, data=None, extra=(), **fields):
    data = pdf(ARABIC[:2]) if data is None else data
    return write_pack(root, [(data, entry(data, **fields))], extra)


def refused(call, *args, **kw) -> str:
    with pytest.raises(PackInvalid) as caught:
        call(*args, **kw)
    message = str(caught.value)
    assert SECRET not in message and "المنارات" not in message
    assert caught.value.__cause__ is None  # السبب قد يحمل المدخل
    return message


def test_the_first_pack_shape_is_still_read(tmp_path):
    """بيان بلا الحقول الجديدة، كما في أول حزمة: يُقرأ ويُتحقق منه، ولا يُفهرس بلا مرجع."""
    data = pdf(ARABIC[:2])
    root = one(tmp_path / "p", data, release="unreviewed")
    reader = PackReader(root, KEY, LIMITS)
    [file] = reader.manifest.files
    assert (file.release, file.reference_id, file.text_object) == ("unreviewed", None, None)
    assert reader.content(1) == data
    assert "بلا معرّف مرجع (1)" in refused(index.read, root, KEY, "test")
    refused(reader.text_pages, 1)


def test_without_the_key_or_with_a_changed_byte_nothing_opens(tmp_path):
    root = one(tmp_path / "p", **GOVERNED)
    refused(PackReader, root, bytes(32), LIMITS)
    [path] = (root / "objects").iterdir()
    good = path.read_bytes()
    for blob in (good[:-1] + bytes([good[-1] ^ 1]), good[:20], b""):
        path.write_bytes(blob)
        refused(index.read, root, KEY, "test")
    path.unlink()
    assert "غير موجود" in refused(index.read, root, KEY, "test")
    manifest = root / "manifest.bin"
    manifest.write_bytes(bytes([manifest.read_bytes()[0] ^ 1]) + manifest.read_bytes()[1:])
    refused(PackReader, root, KEY, LIMITS)


def test_an_object_swapped_for_another_valid_one_is_detected(tmp_path):
    a, b = pdf(ARABIC[:1]), pdf(ARABIC[1:2])
    root = write_pack(tmp_path / "p", [(a, entry(a, **GOVERNED)), (b, entry(b))])
    objects = root / "objects"
    (objects / f"{ident(a)}.bin").write_bytes((objects / f"{ident(b)}.bin").read_bytes())
    refused(index.read, root, KEY, "test")
    (objects / f"{ident(a)}.bin").write_bytes(sealed(b, ident(a)))  # صاحب المفتاح نفسه
    assert "معرّفه" in refused(index.read, root, KEY, "test")


@pytest.mark.parametrize("change", [
    {"release": "public"}, {"release": None}, {"object": "../../etc/passwd"},
    {"object": "A" * 32}, {"object": "a" * 32 + "\n"}, {"sha256": "0" * 64}, {"bytes": 5},
    {"bytes": "5"}, {"bytes": True}, {"names": []}, {"names": [SECRET, 7]}, {"extra": 1},
    {"text_object": "../x"}, {"language": "fr"}, {"reference_id": "../x"}, {"edition": ""},
    {"text_object": "b" * 32},
])  # fmt: skip
def test_any_bad_field_refuses_the_whole_pack(tmp_path, change):
    data = pdf(ARABIC[:2])
    root = write_pack(tmp_path / "p", [(data, {**entry(data, **GOVERNED), **change})])
    refused(index.read, root, KEY, "test")


@pytest.mark.parametrize("change", [
    {"format": "mansati-library/2"}, {"packed_on": "2026-13-40"}, {"packed_on": "اليوم"},
    {"files": []}, {"files": "x"}, {"note": SECRET},
])  # fmt: skip
def test_a_bad_manifest_is_refused(tmp_path, change):
    data = pdf(ARABIC[:1])
    root = write_pack(tmp_path / "p", [(data, entry(data))], **change)
    refused(PackReader, root, KEY, LIMITS)


def test_duplicates_counts_and_sizes_are_bounded(tmp_path):
    data = pdf(ARABIC[:1])
    twice = write_pack(tmp_path / "a", [(data, entry(data)), (data, entry(data))])
    refused(PackReader, twice, KEY, LIMITS)
    other = pdf(ARABIC[1:2])
    two = write_pack(tmp_path / "b", [(data, entry(data)), (other, entry(other))])
    refused(PackReader, two, KEY, caps(1, 10**6, 100))
    assert "خارج الحدود" in refused(PackReader, two, KEY, caps(5, 50, 100))
    raw = tmp_path / "c"
    raw.mkdir()
    (raw / "manifest.bin").write_bytes(sealed(b"[" * 200_000, "manifest"))
    refused(PackReader, raw, KEY, LIMITS)


@pytest.mark.parametrize("text", ["", "zz" * 32, "ab" * 31, "ab" * 33, "é" * 64])
def test_a_malformed_key_file_is_refused_without_showing_it(tmp_path, text):
    path = tmp_path / "key"
    path.write_text(text, encoding="utf-8")
    message = refused(pack.read_key, path)
    assert (not text or text not in message) and "key" not in message
    path.write_text("AB" * 32 + "\n", encoding="utf-8")
    assert pack.read_key(path) == b"\xab" * 32


# --- الفهرسة من الحزمة ---


def test_pages_are_read_with_their_numbers_and_the_empty_ones_are_counted(tmp_path):
    documents, report = index.read(standard_pack(tmp_path / "p"), KEY, "production")
    by = {(d.reference_id, d.edition): d for d in documents}
    assert len(by) == 5 and report.skipped == ()
    assert [p[0] for p in by["ae-services-design", DESIGN_EDITION].pages] == list(range(1, 11))
    assert by["iso-9001-2026", "ISO 9001:2026"].language == "en"
    lab = by["ae-ai-services", "2023"]  # ملف مصوّر بنص مجهّز: لا يُستخرج من PDF
    assert lab.language == "ar" and lab.pages[0][1] == index.text.clean(LAB)
    assert {p[2] for p in lab.pages} == {"ocr"} and lab.reviews == REVIEWS
    racer = by["kpi-racer", "2025"]
    assert {p[2] for p in racer.pages} == {"extracted"} and racer.reviews == []
    assert "القارب" not in repr(lab)  # لا نص في تمثيل يصل إلى سجل
    data = pdf([ARABIC[0], "", ARABIC[1]])
    [document], partial = index.read(one(tmp_path / "q", data, **GOVERNED), KEY, "test")
    assert [p[0] for p in document.pages] == [1, 3] and partial.documents[0].left_out == (2,)


@pytest.mark.parametrize("fields,code", [
    ({}, "reference_missing"), ({"reference_id": "ghost"}, "reference_unknown"),
    ({"reference_id": "internal-award", "edition": "1"}, "reference_internal"),
    ({"reference_id": "kpi-racer"}, "edition_missing"),
    ({"reference_id": "kpi-racer", "edition": "1999"}, "edition_unknown"),
    ({"reference_id": "ae-services-code", "edition": "2026"}, "edition_unknown"),
])  # fmt: skip
def test_what_the_registry_does_not_govern_is_reported_and_not_indexed(tmp_path, fields, code):
    good, bad = pdf(ARABIC[:1]), pdf(ARABIC[1:2])
    root = write_pack(
        tmp_path / "p", [(good, entry(good, **GOVERNED)), (bad, entry(bad, **fields))]
    )
    documents, report = index.read(root, KEY, "test")
    assert [d.reference_id for d in documents] == ["ae-services-design"]
    assert report.skipped == ((2, code),) and code in index.SKIPPED_AR


@pytest.mark.parametrize("data,code", [
    (b"PK\x03\x04 not a pdf", "unsupported_type"), (b"%PDF-1.7 broken", "malformed"),
    (pdf(["", ""]), "needs_reviewed_text"),
    (pdf([ARABIC[0], "7", "8"]), "needs_reviewed_text"),
    (pdf(ARABIC, order=lambda line: line), "text_reversed"),
])  # fmt: skip
def test_a_file_without_usable_text_is_reported(tmp_path, data, code):
    good = pdf(ARABIC[:1])
    racer = {"reference_id": "kpi-racer", "edition": "2025"}
    root = write_pack(
        tmp_path / "p", [(good, entry(good, **GOVERNED)), (data, entry(data, **racer))]
    )
    assert index.read(root, KEY, "test")[1].skipped == ((2, code),)


def test_page_and_file_limits_come_from_settings(tmp_path):
    good, long = pdf(ARABIC[:1]), text_json(["كلمة " * 100], pdf([""]))
    racer = {"reference_id": "kpi-racer", "edition": "2025", "text_object": ident(long)}
    scan = pdf([""])
    root = write_pack(
        tmp_path / "p", [(good, entry(good, **GOVERNED)), (scan, entry(scan, **racer))], (long,)
    )
    _, report = index.read(root, KEY, "test", limits=caps(5, 10**6, 150))
    assert report.skipped == ((2, "page_too_long"),)
    limits = ImportLimits.from_defaults()
    small = {**limits.__dict__, "max_pdf_pages": 1}
    for changed, code in ((small, "page_limits"), ({**small, "max_file_bytes": 10}, "too_large")):
        with pytest.raises(FileRejected) as caught:
            pdf_page_texts(pdf(ARABIC[:2]), ImportLimits(**changed))
        assert caught.value.code == code


@pytest.mark.parametrize("pages", [
    [], [{"page": 0, "text": "x"}], [{"page": 2, "text": "a"}, {"page": 1, "text": "b"}],
    [{"page": 1, "text": "a"}, {"page": 1, "text": "b"}], [{"page": 1}], [{"page": 1, "text": 3}],
])  # fmt: skip
def test_a_bad_prepared_text_refuses_the_pack(tmp_path, pages):
    raw = text_json([], pages=pages)
    root = one(tmp_path / "p", extra=(raw,), text_object=ident(raw), **GOVERNED)
    refused(index.read, root, KEY, "test")


def test_production_refuses_a_pack_with_anything_not_allowed_for_clients(tmp_path):
    a, b = pdf(ARABIC[:1]), pdf(ARABIC[1:2])
    for n, release in enumerate(("owner_test_only", "unreviewed")):
        root = write_pack(
            tmp_path / str(n), [(a, entry(a, **GOVERNED)), (b, entry(b, release=release))]
        )
        assert "غير مسموحة للعملاء (1)" in refused(index.read, root, KEY, "production")
        for environment in ("development", "test"):
            assert index.read(root, KEY, environment)[0]
        for unknown in ("", "Production", "staging"):
            refused(index.read, root, KEY, unknown)


def test_one_reference_edition_and_language_in_two_files_is_refused(tmp_path):
    a, b = pdf(ARABIC[:1]), pdf(ARABIC[1:2])
    root = write_pack(tmp_path / "p", [(a, entry(a, **GOVERNED)), (b, entry(b, **GOVERNED))])
    assert "أكثر من ملف" in refused(index.read, root, KEY, "test")


# --- نص الملف المصوّر: مراجعان مختلفان على النص نفسه ---

A, B = REVIEWS
SCAN = pdf([""])
UNREVIEWED = [
    {"source": None}, {"prepared_by": None}, {"reviews": None}, {"reviews": []}, {"reviews": [A]},
    {"reviews": [A, A]},
    {"reviews": [A, {**A, "date": "2026-12-22"}]},
]  # fmt: skip


@pytest.mark.parametrize("change,code", [
    *((c, "text_unreviewed") for c in UNREVIEWED),
    ({"prepared_by": "rev-a"}, "text_self_reviewed"),
    ({"prepared_by": "rev-c", "reviews": [A, B, {**A, "reviewer": "rev-c"}]},
     "text_self_reviewed"), ({"text_sha256": None}, "text_changed"),
    ({"text_sha256": "0" * 64}, "text_changed"),
    ({"pages": [{"page": 1, "text": LAB.replace("بحبلين", "بحبل")}]}, "text_changed"),
    ({"pages": [{"page": 2, "text": LAB}]}, "text_changed"),
    ({"file_sha256": None}, "file_changed"), ({"file_sha256": "0" * 64}, "file_changed"),
])  # fmt: skip
def test_text_without_two_reviews_of_exactly_this_text_is_not_indexed(
    tmp_path, source, change, code
):
    good, scan, raw = pdf(ARABIC[:1]), SCAN, text_json([LAB], SCAN, **change)
    lab = {"reference_id": "ae-ai-services", "edition": "2023", "text_object": ident(raw)}
    root = write_pack(
        tmp_path / "p", [(good, entry(good, **GOVERNED)), (scan, entry(scan, **lab))], (raw,)
    )
    documents, report = index.read(root, KEY, "test")
    assert report.skipped == ((2, code),)
    assert [d.reference_id for d in documents] == ["ae-services-design"]
    alone = one(tmp_path / "q", scan, extra=(raw,), **lab)
    message = refused(index.read, alone, KEY, "test")
    assert index.SKIPPED_AR[code] in message and "القارب" not in message
    folder, rows = source  # وأمر البناء يرفضه أيضاً
    (folder / "scan.json").write_bytes(raw)
    refused(pack.build, folder, mapping(rows), tmp_path / "o", KEY, LIMITS, date.today())


@pytest.mark.parametrize("change", [
    {"source": "guess"}, {"prepared_by": "Typist"}, {"covers": "some"},
    {"reviews": [A, {**B, "date": "2026-02-30"}]},
    {"reviews": [A, {**A, "reviewer": "REV-A"}]}, {"reviews": [A, {**A, "reviewer": "rev-a "}]},
    {"reviews": [A, {"reviewer": "rev-b"}]}, {"reviews": [A, {**B, "note": SECRET}]},
    {"text_sha256": "x"},
])  # fmt: skip
def test_a_malformed_review_refuses_the_pack(tmp_path, change):
    raw = text_json([LAB], **change)
    refused(index.read, one(tmp_path / "p", extra=(raw,), text_object=ident(raw), **GOVERNED),
            KEY, "test")  # fmt: skip


def test_the_approved_text_is_the_reference_and_the_original_is_not_read_again(
    tmp_path, monkeypatch
):
    raw = text_json([LAB, " ", LAB], SCAN)
    root = one(tmp_path / "p", SCAN, (raw,), text_object=ident(raw), **GOVERNED)

    def extracted(*_):
        raise AssertionError("استخراج ثانٍ")

    monkeypatch.setattr(index, "pdf_page_texts", extracted)
    first, second = index.read(root, KEY, "test"), index.read(root, KEY, "test")
    assert first == second and [p[0] for p in first[0][0].pages] == [1, 3]
    assert first[1].documents[0].left_out == (2,)
    assert PackReader(root, KEY, LIMITS).content(1) == SCAN  # الأصل باق في الحزمة


def test_unfinished_text_is_refused_with_its_page_numbers_only(tmp_path, source):
    folder, rows = source
    raw = text_json([LAB, f"{LAB} {UNREADABLE}", LAB, UNREADABLE, "x [ غير  مقروءة ]"], SCAN)
    root = one(tmp_path / "p", SCAN, (raw,), text_object=ident(raw), **GOVERNED)
    (folder / "scan.json").write_bytes(raw)
    for message in (refused(index.read, root, KEY, "test"),
                    refused(pack.build, folder, mapping(rows), tmp_path / "o", KEY, LIMITS,
                            date.today())):  # fmt: skip
        assert "في الصفحات: 2، 4-5" in message and "القارب" not in message


def test_pack_compares_text_pages_with_the_original(tmp_path, source):
    folder, rows = source
    (folder / "scan.json").write_bytes(text_json([LAB, LAB, LAB], SCAN))
    message = refused(pack.build, folder, mapping(rows), tmp_path / "o", KEY, LIMITS, date.today())
    assert "ليست في الملف الأصلي: 2-3" in message
    image = b"\x89PNG synthetic"  # لا صفحات تُعد: يُذكر ولا يُسكت عنه
    (folder / "scan.pdf").write_bytes(image)
    (folder / "scan.json").write_bytes(text_json([LAB], image))
    made = pack.build(folder, mapping(rows), tmp_path / "o", KEY, LIMITS, date.today())
    assert made.unchecked == (3,)
    blank = text_json([" "], SCAN)
    root = one(tmp_path / "p", SCAN, (blank,), text_object=ident(blank), **GOVERNED)
    assert "بلا صفحة مقروءة" in refused(index.read, root, KEY, "test")


# --- طبقة نص تالفة، ونص معتمد لبعض الصفحات ---

GLYPHS, BROKEN = (
    "اعتماد /gid00029/gid00031 المنارة وحدائقها",
    "عدسة المنارة \ufffd تنظف كل صباح جاف",
)


def partial(tmp_path, name, original, pages, **over):
    rows = [{"page": n, "text": t} for n, t in pages.items()]
    canonical = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    raw = text_json([], original, pages=rows, covers="listed",
                    text_sha256=hashlib.sha256(canonical).hexdigest(), **over)  # fmt: skip
    root = one(tmp_path / name, original, (raw,), text_object=ident(raw), **GOVERNED)
    return root, raw


def test_a_file_with_a_damaged_page_needs_reviewed_text_for_that_page(tmp_path):
    original = pdf([ARABIC[0], GLYPHS, ARABIC[1], BROKEN, ARABIC[2]])
    message = refused(index.read, one(tmp_path / "p", original, **GOVERNED), KEY, "test")
    assert "يحتاج نصاً مراجَعاً" in message and "في الصفحات: 2، 4" in message
    root, _ = partial(tmp_path, "one", original, {2: LAB})  # غطى واحدة وبقيت أخرى
    assert "في الصفحات: 4 " in refused(index.read, root, KEY, "test") + " "
    root, _ = partial(tmp_path, "both", original, {2: LAB, 4: LAB})
    [document], report = index.read(root, KEY, "test")
    assert [(p[0], p[2]) for p in document.pages] == [
        (1, "extracted"), (2, "ocr"), (3, "extracted"), (4, "ocr"), (5, "extracted")]  # fmt: skip
    assert document.pages[1][1] == index.text.clean(LAB) and document.reviews == REVIEWS
    assert report.documents[0].approved == 2


def test_partial_text_keeps_every_other_rule(tmp_path, source):
    original = pdf([ARABIC[0], "", ARABIC[1]])
    for name, change, words in (
        ("a", {"reviews": [REVIEWS[0]]}, "مراجعَين"), ("b", {"prepared_by": "rev-b"}, "مُعِدّ"),
        ("c", {"file_sha256": "0" * 64}, "الملف الأصلي"),
    ):  # fmt: skip
        root, _ = partial(tmp_path, name, original, {2: LAB}, **change)
        assert words in refused(index.read, root, KEY, "test")
    root, _ = partial(tmp_path, "d", original, {9: LAB})
    assert "ليست في الملف الأصلي" in refused(index.read, root, KEY, "test")
    mostly = pdf([ARABIC[0], "", "", "", ""])  # صفحة معتمدة لا تكفي ملفاً مصوّراً
    root, _ = partial(tmp_path, "e", mostly, {2: LAB})
    assert "في الصفحات: 3-5" in refused(index.read, root, KEY, "test")
    image = b"\x89PNG synthetic"
    root, raw = partial(tmp_path, "f", image, {1: LAB})
    assert "ليس PDF" in refused(index.read, root, KEY, "test")
    folder, rows = source
    (folder / "scan.pdf").write_bytes(image)
    (folder / "scan.json").write_bytes(raw)
    assert "نص جزئي" in refused(pack.build, folder, mapping(rows), tmp_path / "o", KEY, LIMITS,
                                date.today())  # fmt: skip


def test_a_stray_line_before_the_header_is_read_and_the_hash_is_of_the_file_as_is(tmp_path):
    data = b"\n" + pdf(ARABIC[:2])
    root = one(tmp_path / "p", data, **GOVERNED)
    [document], _ = index.read(root, KEY, "test")
    assert [p[0] for p in document.pages] == [1, 2] and PackReader(root, KEY, LIMITS).content(
        1
    ) == data


# --- البناء والأوامر ---


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "src"
    (folder / "sub").mkdir(parents=True)
    (folder / f"{SECRET}.pdf").write_bytes(pdf(ARABIC[:3]))
    (folder / "sub" / "copy.pdf").write_bytes(pdf(ARABIC[:3]))
    (folder / "scan.pdf").write_bytes(pdf([""]))
    (folder / "scan.json").write_bytes(text_json([LAB], pdf([""])))
    (folder / "forgotten.pdf").write_bytes(b"x")
    design = {"release": "client_allowed", "language": "ar", **GOVERNED}
    rows = [
        {"path": f"{SECRET}.pdf", **design}, {"path": "sub/copy.pdf", **design},
        {"path": "scan.pdf", "release": "owner_test_only", "reference_id": "ae-ai-services",
         "edition": "2023", "text": "scan.json"},
    ]  # fmt: skip
    return folder, rows


def mapping(rows) -> bytes:
    return json.dumps({"files": rows}).encode()


def test_build_and_read_back(tmp_path, source):
    folder, rows = source
    out = tmp_path / "out"
    made = pack.build(folder, mapping(rows), out, KEY, LIMITS, date(2026, 12, 22))
    assert len(made.manifest.files) == 2 and made.manifest.files[0].names == [
        f"{SECRET}.pdf",
        "copy.pdf",
    ]
    documents, report = index.read(out, KEY, "test")
    assert {d.reference_id for d in documents} == {"ae-services-design", "ae-ai-services"}
    assert report.skipped == () and pack.unlisted(folder, mapping(rows)) == 1
    blob = b"".join(p.read_bytes() for p in out.rglob("*.bin"))
    for secret in (SECRET.encode(), b"%PDF", b"ae-services-design", KEY):
        assert secret not in blob
    assert "غير فارغ" in refused(pack.build, folder, mapping(rows), out, KEY, LIMITS, date.today())


@pytest.mark.parametrize("change", [
    {"path": "../x.pdf"}, {"path": "/etc/passwd"}, {"path": "C:/x.pdf"}, {"path": "a\\b.pdf"},
    {"path": "missing.pdf"}, {"path": "sub"}, {"release": "x"}, {"reference_id": "BAD ID"},
    {"text": "forgotten.pdf"}, {"unknown": 1}, {"release": "unreviewed"},
])  # fmt: skip
def test_a_bad_mapping_writes_nothing(tmp_path, source, change):
    folder, rows = source
    out = tmp_path / "out"
    refused(pack.build, folder, mapping([rows[0], {**rows[1], **change}]), out, KEY, LIMITS,
            date.today())  # fmt: skip
    assert not out.exists()


def test_build_respects_the_limits(tmp_path, source):
    folder, rows = source
    for limits in (caps(1, 10**6, 100), caps(9, 10, 100)):
        refused(pack.build, folder, mapping(rows), tmp_path / "o", KEY, limits, date.today())
    refused(pack.build, folder, b"{", tmp_path / "o", KEY, LIMITS, date.today())


def test_the_commands_print_ids_and_counts_only(tmp_path, source, capsys):
    folder, rows = source
    key, plan, out = tmp_path / "k", tmp_path / "map.json", tmp_path / "out"
    key.write_text(KEY.hex(), encoding="ascii")
    plan.write_bytes(mapping(rows))
    make = ["pack", "--folder", str(folder), "--mapping", str(plan), "--out", str(out)]
    assert cli.main(make, {}) == 1  # بلا مفتاح
    assert cli.main([*make, "--key-file", str(key)], {}) == 0
    assert cli.main(["fingerprint", "--text", str(folder / "scan.json"),
                     "--file", str(folder / "scan.pdf")], {}) == 0  # fmt: skip
    marks = capsys.readouterr().out
    approved = json.loads((folder / "scan.json").read_bytes())
    assert approved["text_sha256"] in marks and approved["file_sha256"] in marks
    assert cli.main(["fingerprint", "--text", str(tmp_path / "no"),
                     "--file", str(plan)], {}) == 1  # fmt: skip
    install = ["install", "--pack", str(out)]
    env = {cli.KEY_ENV: str(key), "MANSATI_ENVIRONMENT": "production"}
    assert cli.main(install, env) == 1  # فيها ملف لفحص المالك
    env["MANSATI_ENVIRONMENT"] = "test"
    assert cli.main(install, env) == 1  # بلا إعداد قاعدة

    def broken():
        raise psycopg.OperationalError(f"row {SECRET}")

    def unreadable():
        raise PermissionError(SECRET)

    assert cli.main(install, env, broken) == cli.main(install, env, unreadable) == 1
    assert cli.main(["pack", "--folder", str(folder), "--mapping", str(tmp_path / "no"),
                     "--out", str(out)], env) == 1  # fmt: skip
    shown = marks + "".join(capsys.readouterr())
    assert "حُزم 2 ملفاً" in shown and "1 ملفاً لا تذكره الخريطة" in shown
    for secret in (SECRET, KEY.hex(), "forgotten", "المنارات", "القارب"):
        assert secret not in shown

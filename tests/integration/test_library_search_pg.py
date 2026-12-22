# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-120 على PostgreSQL حقيقي: الفهرس وبحثه وصلاحيته (C3؛ CR-005، DS-10.R015 بالكلمات، DS-11.R011،
DS-06.R004). النصوص مخترعة كلها (``tests/library_samples.py``)."""

from __future__ import annotations

import dataclasses
import json
import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.framework.api import Grant, LibraryQuery, LibraryRejected, LibraryService, LibrarySettings
from app.framework.library import __main__ as cli
from app.framework.library import index
from app.policy.api import PermissionDenied, Role, Subject
from tests.evidence_helpers import ACTIVE, person
from tests.framework_samples import publisher
from tests.integration.test_auth_pg import _org
from tests.integration.test_framework_api_pg import _as, http  # noqa: F401
from tests.integration.test_framework_pg import audits, run, service
from tests.library_samples import (
    ARABIC,
    DESIGN_EDITION,
    ENGLISH,
    KEY,
    REVIEWS,
    entry,
    pdf,
    standard_pack,
    write_pack,
)
from tests.proposed_contracts import library_contracts, without_library_contracts  # noqa: F401

SETTINGS = LibrarySettings.from_defaults()
UNDATED = "غير مؤرخة، نسخة 2026-12"
T0 = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
SERVICE, QUALITY, KPI = "service_improvement", "quality_management", "kpi_quality"
OPEN = LibraryService(SETTINGS, "test", clock=lambda: T0)


def install(database, root, environment="test"):
    documents, report = index.read(root, KEY, environment)
    with database.owner_conn() as conn:
        index.replace(conn, documents)
    return report


@pytest.fixture(scope="module")
def pack(tmp_path_factory):
    return standard_pack(tmp_path_factory.mktemp("library") / "pack")


@pytest.fixture
def installed(database, pack):
    yield install(database, pack)
    with database.owner_conn() as conn:
        index.replace(conn, [])


@pytest.fixture
def org(database):
    return _org(database, "library-a")


@pytest.fixture
def iso(database, org, tmp_path):
    made = run(database, service(tmp_path).instantiate_pack, org.admin(), "iso-9001-2026")
    return uuid.UUID(made["frameworks"][0]["framework_id"])


def find(database, org, text, purpose=SERVICE, framework_id=None, library=OPEN, **kw):
    return run(database, library.search, org.admin(), LibraryQuery(text, purpose, **kw),
               framework_id=framework_id)  # fmt: skip


def pages(answer):
    return [(r["reference_id"], r["page"]) for r in answer["results"]]


# --- جودة البحث على نصوص اصطناعية ---

AR, EN = "ae-services-design", "iso-9001-2026"
QUESTIONS = [
    ("كيف تُنظف عدسة المنارة؟", AR, 3), ("تنظيف العدسه", AR, 3), ("أين يُحفظ وقود المصباح؟", AR, 4),
    ("مناوبة الحراس في البرج", AR, 5), ("تدريب الحارس الجديد", AR, 6), ("إنذار الضباب", AR, 7),
    ("متى يُطلق البوق؟", AR, 7), ("فحص السلم الحلزوني", AR, 8), ("نباتات تتحمل الملوحة", AR, 9),
    ("بالزوار والمرافق", AR, 10), ("البند ٥.١", AR, 9), ("تعريف العدسة", AR, 2),
    ("moving beehives", EN, 7), ("8.5.6", EN, 7), ("clause 8.5.6 beehives", EN, 7),
    ("٨٫٥٫٦", EN, 7), ("honey records", EN, 8), ("frost protection for blossoms", EN, 5),
    ("When are young trees watered?", EN, 4), ("inspecting the ladder", EN, 3),
    ("stone wall mortar", EN, 9), ("harvesting pears in baskets", EN, 6),
]  # fmt: skip
# حدّ معروف لا يُخفى: كلمة لا ترد في الصفحة بلفظها تنزل بالسؤال القصير تحت حصة الكلمات المطلوبة
KNOWN_MISSES = {"تعريف العدسة"}
UNANSWERED = [
    "كم راتب قائد الطائرة؟",
    "submarine engine torque",
    "البند 9.9.9",
    "حديقة الديناصورات",
]


def test_known_questions_reach_their_page_and_unknown_ones_say_not_found(
    database, org, iso, installed, library_contracts, record_property
):
    first = top3 = 0
    missed = []
    for text, reference_id, page in QUESTIONS:
        purpose, fid = (SERVICE, None) if reference_id == AR else (QUALITY, iso)
        got = pages(find(database, org, text, purpose, fid, reference_id=reference_id))
        first += got[:1] == [(reference_id, page)]
        top3 += (reference_id, page) in got[:3]
        if got[:1] != [(reference_id, page)]:
            missed.append((text, page, got))
    record_property("library_quality", f"first={first} top3={top3} of {len(QUESTIONS)}")
    print(f"library quality (synthetic): first={first} top3={top3} of {len(QUESTIONS)}; {missed}")
    assert {m[0] for m in missed} == KNOWN_MISSES
    assert first == top3 == len(QUESTIONS) - len(KNOWN_MISSES)
    for text in UNANSWERED:
        for purpose, fid in ((SERVICE, None), (QUALITY, iso)):
            answer = find(database, org, text, purpose, fid)
            assert (answer["message_ar"], answer["results"]) == ("لم أجد", []), text


def test_a_result_is_a_short_cited_passage(database, org, installed, library_contracts):
    answer = find(database, org, "تنظيف العدسة")
    [top, *_] = answer["results"]
    assert (top["edition"], top["edition_status"], top["page"], top["language"]) == (
        DESIGN_EDITION, "current", 3, "ar")  # fmt: skip
    assert top["strength"] == "guidance" and top["title_ar"] and top["applicability"]["status"]
    assert "العدسة" in top["passage"] and "ليس دليلاً" in answer["guidance_ar"]
    assert answer["message_ar"] is None
    allowed = {"reference_id", "title_ar", "edition", "edition_status", "page", "language",
               "passage", "strength", "strength_ar", "applicability", "warnings",
               "note_ar"}  # fmt: skip
    assert set(top) == allowed


def test_neither_a_page_nor_the_response_cap_is_exceeded(
    database, org, iso, installed, library_contracts
):
    whole = {("ar", n): len(index.text.clean(t)) for n, t in enumerate(ARABIC, 1)}
    whole |= {("en", n): len(index.text.clean(t)) for n, t in enumerate(ENGLISH, 1)}
    for text, reference_id, _ in QUESTIONS:
        purpose, fid = (SERVICE, None) if reference_id == AR else (QUALITY, iso)
        for r in find(database, org, text, purpose, fid, limit=10)["results"]:
            assert len(r["passage"]) <= min(300, whole[r["language"], r["page"]] / 2 + 1)
    tight = LibraryService(dataclasses.replace(SETTINGS, max_response_chars=90), "test")
    many = find(database, org, "المنارة", limit=10)["results"]
    few = find(database, org, "المنارة", limit=10, library=tight)["results"]
    assert 0 < len(few) < len(many) and sum(len(r["passage"]) for r in few) <= 90
    assert len(find(database, org, "المنارة", limit=1)["results"]) == 1


def test_an_approved_text_is_a_result_like_any_other(database, org, installed, library_contracts):
    [boats] = find(database, org, "حبل القارب عند الرصيف")["results"]
    [lens, *_] = find(database, org, "تنظيف العدسة")["results"]
    assert (boats["reference_id"], boats["page"]) == ("ae-ai-services", 1)
    assert set(boats) == set(lens)
    whole = json.dumps(boats, ensure_ascii=False)
    for word in ("text_source", "ocr", "transcri", "review", "مصو", "منسوخ", "rev-a"):
        assert word not in whole
    with database.owner_conn() as conn:  # للمشغّل
        row = conn.execute("SELECT DISTINCT p.text_source, d.text_reviews"
                           " FROM framework.library_documents d"
                           " JOIN framework.library_pages p USING (reference_id, edition, language)"
                           " WHERE d.reference_id = 'ae-ai-services'").fetchone()  # fmt: skip
    assert row == ("ocr", REVIEWS)
    for column in ("text_source FROM framework.library_pages",
                   "text_reviews FROM framework.library_documents"):  # fmt: skip
        with database.app_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"SELECT {column}")  # noqa: S608


# --- الطبعة ---


def test_the_current_edition_by_default_and_the_old_one_only_by_name(
    database, org, installed, library_contracts
):
    now = find(database, org, "kites", KPI)["results"]
    assert [(r["edition"], r["edition_status"], r["warnings"]) for r in now] == [
        ("2025", "current", [])]  # fmt: skip
    [old] = find(database, org, "kites", KPI, reference_id="kpi-racer", edition="2017")["results"]
    assert (old["edition"], old["edition_status"]) == ("2017", "old") and "Blue" in old["passage"]
    assert old["warnings"][0]["code"] == "edition_superseded"
    for kw, code in (({"reference_id": "kpi-racer", "edition": "1999"}, "edition_unknown"),
                     ({"edition": "2017"}, "edition_without_reference")):  # fmt: skip
        with pytest.raises(LibraryRejected) as caught:
            find(database, org, "kites", KPI, **kw)
        assert caught.value.code == code


# --- المنحة ---


def test_no_grant_no_result_no_count_no_hint(database, org, iso, installed, library_contracts):
    """مرجع بلا منحة، ومرجع لا وجود له، ومرجع غير مركّب، وسؤال بلا جواب: استجابة واحدة حرفياً."""
    empty = find(database, org, "غواصة", QUALITY)
    for text, kw in (
        ("beehives", {}), ("beehives", {"reference_id": "ghost"}),
        ("8.5.6", {"reference_id": EN, "purpose": SERVICE}),  # سمّاه، لغير غرضه
        ("beehives", {"reference_id": "iso-9001-2015", "framework_id": iso}),
        ("beehives", {"reference_id": EN, "edition": "9999", "purpose": SERVICE}),
        ("تنظيف العدسة", {"reference_id": AR}),
    ):  # fmt: skip
        purpose = kw.pop("purpose", QUALITY)
        assert find(database, org, text, purpose, **kw) | {"purpose": QUALITY} == empty
    assert pages(find(database, org, "8.5.6", QUALITY, reference_id=EN))[0] == (EN, 7)  # سمّاه
    assert pages(find(database, org, "beehives", QUALITY, iso))[0] == (EN, 7)
    assert find(database, org, "beehives", SERVICE, iso)["results"] == []  # الغرض من المنحة
    details = audits(database, org, "library.searched")[1][1]
    assert details["found_reference_ids"] == [] and EN not in details["searched_reference_ids"]


def test_another_jurisdiction_is_marked_as_practice_only(
    database, org, installed, library_contracts
):
    [top, *_] = find(database, org, "تنظيف العدسة")["results"]
    from app.framework.registry import applicability, default_registry
    from app.identity.api import entity_jurisdiction

    with database.app_scope(org.id) as conn:
        entity = entity_jurisdiction(conn, org.id)
    want = applicability(default_registry().rows[AR], entity)
    assert top["applicability"] == {"status": want.status, "message_ar": want.message_ar}


@pytest.mark.parametrize("text,kw,code", [
    ("  ", {}, "query_length"), ("ا" * 301, {}, "query_length"),
    ("ما هو؟", {}, "query_too_general"),
    ("العدسة", {"limit": 0}, "limit_invalid"), ("العدسة", {"limit": 11}, "limit_invalid"),
    ("العدسة", {"purpose": "x"}, "purpose_unknown"),
])  # fmt: skip
def test_a_bad_question_is_refused(database, org, installed, library_contracts, text, kw, code):
    with pytest.raises(LibraryRejected) as caught:
        find(database, org, text, **kw)
    assert caught.value.code == code


@pytest.mark.parametrize("text", ["' | 'a", "a:* & !b <-> c", "'); DROP TABLE x;--", "\\ ' \" $$",
                                  "عدسة' | '1"])  # fmt: skip
def test_query_syntax_is_only_text(database, org, installed, library_contracts, text):
    try:
        find(database, org, text)
    except LibraryRejected as exc:
        assert exc.code == "query_too_general"


def test_rights_are_checked_again_when_reading(database, org, tmp_path, library_contracts):
    """فهرس ركّبته بيئة فحص: خارجها لا يُقرأ منه إلا المسموح للعملاء."""
    install(database, standard_pack(tmp_path / "p", "owner_test_only"))
    try:
        assert find(database, org, "تنظيف العدسة")["results"]
        for environment in ("production", "staging", ""):
            strict = LibraryService(SETTINGS, environment)
            assert find(database, org, "تنظيف العدسة", library=strict)["results"] == []
    finally:
        install(database, standard_pack(tmp_path / "q"))
    strict = LibraryService(SETTINGS, "production")
    assert find(database, org, "تنظيف العدسة", library=strict)["results"]


def test_a_person_reaches_unlinked_guides_and_award_guides_need_their_framework(
    database, org, tmp_path, library_contracts
):
    lights = pdf(["7.1 Lamps\nThe amber lamp is lit before dusk every evening."])
    briefing = pdf(["7.2 Lamps\nThe green lamp is lit after the evening bell rings."])
    root = write_pack(tmp_path / "p", [
        (lights, entry(lights, reference_id="zgb-messages", edition=UNDATED)),
        (briefing, entry(briefing, reference_id="mbr-2026", edition="2026 cycle")),
    ])  # fmt: skip
    install(database, root)
    try:
        [found] = find(database, org, "amber lamp", "context")["results"]
        assert (found["reference_id"], found["edition"]) == ("zgb-messages", UNDATED)
        svc = service(tmp_path)
        frameworks = {}
        for code in ("GEM-2.1", "OTHER-AWARD"):
            made = run(database, svc.create, org.admin(), code, "award", "إطار اختبار")
            frameworks[code] = uuid.UUID(made["framework"]["id"])
        ask = lambda fid: pages(find(database, org, "green lamp", "award_assessment", fid))  # noqa: E731
        assert ask(frameworks["GEM-2.1"]) == [("mbr-2026", 1)]
        assert ask(None) == ask(frameworks["OTHER-AWARD"]) == []
    finally:
        with database.owner_conn() as conn:
            index.replace(conn, [])


def test_an_award_guide_named_by_a_person_is_read_without_its_framework(
    database, org, tmp_path, library_contracts
):
    """T-120-cont: GEM بلا حزمة إطار بعد. تسميته تكفي، وبلا تسمية كما كان."""
    guide = pdf(["7.1 Lamps\nThe amber lamp is lit before dusk every evening."])
    briefing = pdf(["7.2 Lamps\nThe amber lamp is lit after the bell rings."])
    install(database, write_pack(tmp_path / "p", [
        (guide, entry(guide, reference_id="gem-2.1", edition="Third edition")),
        (briefing, entry(briefing, reference_id="mbr-2026", edition="2026 cycle")),
    ]))  # fmt: skip
    try:
        ask = lambda **kw: pages(find(database, org, "amber lamp", "award_assessment", **kw))  # noqa: E731
        assert ask(reference_id="gem-2.1") == [("gem-2.1", 1)]
        assert ask() == ask(reference_id="mbr-2026") == []
        iso = run(database, service(tmp_path).instantiate_pack, org.admin(), "iso-9001-2026")
        fid = uuid.UUID(iso["frameworks"][0]["framework_id"])
        assert ask(reference_id="gem-2.1", framework_id=fid) == []
    finally:
        with database.owner_conn() as conn:
            index.replace(conn, [])


# --- سؤال عربي ودليل إنجليزي (T-120-cont) ---

CLAUSES = [
    "6.1.1 Determining risks and opportunities\nThe orchard keeper lists storms and good harvests.",
    "6.1.2 Actions to address risks\nLinen covers wait in the barn before the frost season.",
    "9.2 Internal audit\nA neighbour counts the hives twice and signs the green notebook.",
    "Contents without numbers\nInternal audit of ladders and baskets is told as a story.",
]  # العناوين من حزمة الإطار العامة، والمتن مخترع
RISKS = "ما متطلبات التعامل مع المخاطر والفرص؟"


@pytest.fixture
def orchard(database, tmp_path):
    guide, arabic = pdf(CLAUSES), pdf(["سجل المخاطر\nتُكتب المخاطر والفرص في دفتر الحديقة كل صباح."])
    install(database, write_pack(tmp_path / "orchard", [
        (guide, entry(guide, reference_id=EN, edition="ISO 9001:2026")),
        (arabic, entry(arabic, reference_id="ae-services-design", edition=DESIGN_EDITION)),
    ]))  # fmt: skip
    yield
    with database.owner_conn() as conn:
        index.replace(conn, [])


def test_an_arabic_question_reaches_an_english_guide_by_the_criterion_title(
    database, org, iso, tmp_path, orchard, library_contracts
):
    assert find(database, org, RISKS, QUALITY, iso)["message_ar"] == "لم أجد"  # مسودة: لا عناوين
    run(database, service(tmp_path).publish, publisher(org), iso, 1)
    [top] = find(database, org, RISKS, QUALITY, iso)["results"]
    assert (top["reference_id"], top["page"], top["language"]) == (EN, 1, "en")
    assert "6.1.1" in top["note_ar"] and "تحديد المخاطر والفرص" in top["note_ar"]
    [audit] = find(database, org, "التدقيق الداخلي", QUALITY, iso, reference_id=EN)["results"]
    assert audit["page"] == 3 and "9.2 " in audit["note_ar"]  # برمزه: لا الصفحة 4 بلا رقم
    for text in ("متطلبات التعامل", "كم راتب قائد الطائرة؟", "التدقيق في راتب الطيار"):
        assert find(database, org, text, QUALITY, iso)["message_ar"] == "لم أجد", text
    # بلا إطار، أو سؤال إنجليزي، أو غرض غير ممنوح: كما كان
    assert find(database, org, RISKS, QUALITY, reference_id=EN)["results"] == []
    [english] = find(database, org, "storms harvests", QUALITY, iso)["results"]
    assert (english["page"], english["note_ar"]) == (1, None)
    assert EN not in {i for i, _ in pages(find(database, org, RISKS, SERVICE, iso))}
    details = audits(database, org, "library.searched")[1][1]
    assert details["found_reference_ids"] == [EN] and "المخاطر" not in json.dumps(details)


def test_a_guide_with_an_arabic_text_is_not_searched_by_titles(
    database, org, iso, tmp_path, library_contracts
):
    english, arabic = pdf(CLAUSES), pdf(["سجل البستان\nيُكتب المحصول في الدفتر."])
    install(database, write_pack(tmp_path / "both", [
        (english, entry(english, reference_id=EN, edition="ISO 9001:2026", language="en")),
        (arabic, entry(arabic, reference_id=EN, edition="ISO 9001:2026", language="ar")),
    ]))  # fmt: skip
    try:
        run(database, service(tmp_path).publish, publisher(org), iso, 1)
        assert find(database, org, RISKS, QUALITY, iso)["results"] == []
    finally:
        with database.owner_conn() as conn:
            index.replace(conn, [])


def test_an_agent_uses_the_titles_of_its_plan_framework_within_its_grants(
    database, org, iso, tmp_path, orchard, library_contracts
):
    run(database, service(tmp_path).publish, publisher(org), iso, 1)
    system = Subject.for_system(org.id, ACTIVE)

    def ask(*granted, framework_id=iso):
        grants = [Grant(i, frozenset({QUALITY})) for i in granted]
        with database.app_conn() as conn:
            return pages(OPEN.search_for_agent(
                conn, system, LibraryQuery(RISKS, QUALITY), grants, agent_id=uuid.uuid4(),
                skill_id="excellence.gap_detection", framework_id=framework_id))  # fmt: skip

    assert ask(EN) == [(EN, 1)]
    assert ask(EN, framework_id=None) == ask("kpi-fabric") == ask() == []


# --- الفهرس ---


def count(database):
    with database.owner_conn() as conn:
        return conn.execute("SELECT count(*) FROM framework.library_pages").fetchone()[0]


def test_install_replaces_the_index_whole_or_not_at_all(database, pack, installed):
    before = count(database)
    assert before == sum(d.pages for d in installed.documents) == 23
    documents, _ = index.read(pack, KEY, "test")
    twice = [documents[0], documents[0]]
    with database.owner_conn() as conn, pytest.raises(psycopg.errors.UniqueViolation):
        index.replace(conn, twice)
    assert count(database) == before
    with database.owner_conn() as conn:
        index.replace(conn, documents[:1])
    assert count(database) == len(documents[0].pages)


def test_the_application_role_reads_and_never_writes(database, installed):
    for statement in ("DELETE FROM framework.library_pages", "TRUNCATE framework.library_documents",
                      "UPDATE framework.library_documents SET release = 'client_allowed'",
                      "INSERT INTO framework.library_documents (reference_id, edition, language,"
                      " release, page_count)"
                      " VALUES ('x', '1', 'en', 'unreviewed', 1)"):  # fmt: skip
        with database.app_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


def test_the_install_command_end_to_end(database, tmp_path, capsys):
    key = tmp_path / "key"
    key.write_text(KEY.hex(), encoding="ascii")
    env = {cli.KEY_ENV: str(key), "MANSATI_ENVIRONMENT": "production"}
    refused = standard_pack(tmp_path / "a", "unreviewed")
    allowed = standard_pack(tmp_path / "b")
    assert cli.main(["install", "--pack", str(allowed)], env, database.owner_conn) == 0
    assert count(database) == 23
    assert cli.main(["install", "--pack", str(refused)], env, database.owner_conn) == 1
    assert count(database) == 23  # الفهرس السابق كما هو
    shown = "".join(capsys.readouterr())
    assert "ae-services-design" in shown
    for secret in ("ملف-سري-الاسم", "العدسة", "beehives", KEY.hex()):
        assert secret not in shown
    with database.owner_conn() as conn:
        index.replace(conn, [])


# --- التدقيق والعقد ---


def test_the_audit_event_has_ids_and_counts_only(database, org, iso, installed, library_contracts):
    find(database, org, "تنظيف العدسة")
    find(database, org, "moving beehives", QUALITY, iso, reference_id=EN)
    find(database, org, "سؤال سري عن راتب", reference_id="ghost-سري")
    rows = audits(database, org, "library.searched")
    first, second, third = (d for _, d in rows)
    assert first["found_reference_ids"] == [AR] and first["results"] >= 1
    assert set(first) == {"framework_id", "purpose", "requested_reference_id",
                          "searched_reference_ids", "found_reference_ids", "results"}  # fmt: skip
    assert (second["framework_id"], second["requested_reference_id"]) == (str(iso), EN)
    assert (third["requested_reference_id"], third["results"]) == (None, 0)
    text = json.dumps(rows, ensure_ascii=False, default=str)
    for secret in ("العدسة", "beehives", "راتب", "سري", "لم أجد"):
        assert secret not in text


def test_nothing_is_searched_before_the_contract(
    database, org, installed, without_library_contracts
):
    with pytest.raises(LibraryRejected) as caught:
        find(database, org, "تنظيف العدسة")
    assert (caught.value.code, caught.value.kind) == ("contract_pending", "conflict")
    with pytest.raises(PermissionDenied):  # الصلاحية أولاً
        run(database, OPEN.search, person(org, Role.EVIDENCE_CONTRIBUTOR),
            LibraryQuery("العدسة", SERVICE))  # fmt: skip


# --- الواجهة ---


def test_http_permission_matrix_errors_and_isolation(
    database, org, iso, installed, http, library_contracts
):
    http.app.state.library = OPEN
    body = {"query": "تنظيف العدسة", "purpose": SERVICE}
    scopes = ["tenant", "ISO-9001-2026:4", f"unit:{uuid.uuid4()}"]
    allowed = {Role.SYSTEM_ADMIN, Role.CRITERION_OWNER, Role.REVIEWER}
    for role in [None, *Role]:
        for scope in scopes:
            _as(http, person(org, role, scope))
            got = http.post("/library/search", json=body)
            want = 200 if role in allowed and scope == "tenant" else 403
            assert got.status_code == want, (role, scope)
            assert want == 200 or "العدسة" not in got.text
    _as(http, Subject.for_system(org.id, ACTIVE))
    assert http.post("/library/search", json=body).status_code == 403
    _as(http, org.admin())
    for change, status in (({"framework_id": str(uuid.uuid4())}, 404), ({"purpose": "x"}, 422),
                           ({"query": ""}, 422), ({"pages": 1}, 422), ({"limit": 50}, 422),
                           ({"edition": "2017"}, 422)):  # fmt: skip
        assert http.post("/library/search", json=body | change).status_code == status, change
    other = _org(database, "library-b")
    _as(http, other.admin())
    assert http.post("/library/search", json=body).status_code == 200  # الفهرس مشترك
    assert http.post("/library/search", json=body | {"framework_id": str(iso)}).status_code == 404
    assert len(audits(database, other, "library.searched")) == 1
    http.app.state.library = None
    assert http.post("/library/search", json=body).status_code == 503


def test_http_waits_for_the_contract(database, org, http, without_library_contracts):
    http.app.state.library = OPEN
    _as(http, org.admin())
    got = http.post("/library/search", json={"query": "العدسة", "purpose": SERVICE})
    assert (got.status_code, got.json()["detail"]["code"]) == (409, "contract_pending")

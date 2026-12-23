# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-202-order على PostgreSQL حقيقي: «الأحدث» آخر ما كُتب لا أحدث ساعة، والساعة ثابتة ثم راجعة، في
تشغيل الفجوات (C5) والمسودة (C6) ومقترح الاستشاري (C23) والتعارض (C4) وطبعة المرجع (C3)؛ وما كُتب
قبل الهجرة 0059 يحتفظ بترتيبه (Q-331، Q-333)."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from psycopg import sql

from app.drafting import record as drafts
from app.organization.knowledge import KnowledgeService, KnowledgeSettings
from app.shared import migrate
from app.shared.db import DbSettings
from tests.evidence_helpers import T0
from tests.integration.test_advisor_pg import adv, play  # noqa: F401
from tests.integration.test_advisor_pg import series as indicator
from tests.integration.test_conflicts_pg import NAME, listed, series
from tests.integration.test_drafting_pg import draft_id, drafted, reviewer, world  # noqa: F401
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_framework_api_pg import _as, http  # noqa: F401
from tests.integration.test_gap_engine_pg import detect, spine  # noqa: F401
from tests.integration.test_reference_registry_pg import (  # noqa: F401
    NEW,
    SAME,
    org,
    post,
    racer,
    second_admin,
    settle,
)
from tests.proposed_contracts import (  # noqa: F401
    proposed_advisor,
    proposed_conflicts,
    proposed_drafting,
    proposed_gap,
    reference_contracts,
)

STEPS = pytest.mark.parametrize("step", [timedelta(0), timedelta(hours=-1)], ids=["fixed", "back"])
TABLES = ("gap_engine.runs", "drafting.drafts", "advisor.proposals", "evidence.conflicts",
          "framework.reference_reviews", "framework.reference_decisions")  # fmt: skip


@STEPS
def test_the_latest_gap_run_is_the_last_one_written(database, world, proposed_gap, step):
    made = []
    for n in range(6):
        world["gaps"]._clock = lambda at=T0 + step * n: at
        made.append(detect(database, world)["run_id"])
        shown = run(database, world["gaps"].latest, reviewer(world), world["framework_id"])
        assert shown["run_id"] == made[-1]
    assert len(set(made)) == 6


@STEPS
def test_the_latest_draft_and_its_claims_are_the_last_written(
    database, world, proposed_drafting, step
):
    approved(database, world)
    clock = None
    for n in range(4):
        service, view, _ = drafted(database, world)
        clock = clock or world["clock"]
        with database.app_scope(world["org"].id) as conn:
            [version] = conn.execute("SELECT framework_version_id FROM drafting.drafts"
                                     " WHERE id = %s", (draft_id(view),)).fetchone()  # fmt: skip
            assert drafts.latest_ids(conn, version) == [draft_id(view)]
            live = {c[0] for c in drafts.live_claims(conn, world["framework_id"], ["1.1.1"])}
            mine = {c.id for c in drafts.claims(conn, world["org"].id, draft_id(view))}
        assert mine and live == mine
        clock.now = T0 + step * (n + 1)


@STEPS
def test_the_latest_proposal_decides_whether_a_finding_is_new(
    database, adv, proposed_advisor, step
):
    """بُتّ في مقترحين لموضوع واحد: ما قامت عليه النتيجة يُقارن بآخرهما، فلا يتكرر الإنذار."""
    own = indicator(database, adv, {"2025": "85"}, unit="S1.D1")
    refs = [
        {"series_id": own["id"], "kind": "leading",
         "reference_series_id": indicator(database, adv, {"2025": v}, name=n)["id"]}
        for v, n in (("97", "رضا المتعاملين لدى جهة أولى"), ("99", "رضا المتعاملين لدى جهة ثانية"),
                     ("98", "رضا المتعاملين لدى جهة ثالثة"), ("96", "رضا المتعاملين لدى رابعة"))
    ]  # fmt: skip
    for n in range(1, 5):
        adv.service._clock = lambda at=T0 + step * n: at
        [made] = play(database, adv, "benchmarking", references=refs[:n])["proposals"]
        assert made["new"]
        run(database, adv.service.decide, adv.owner, uuid.UUID(made["id"]), "rejected", "لا يلزم")
        [again] = play(database, adv, "benchmarking", references=refs[:n])["proposals"]
        assert again == {"id": made["id"], "new": False}


@STEPS
def test_a_new_source_joins_the_conflict_opened_first(database, world, proposed_conflicts, step):
    """مرادف معتمد جمع اسمين لهما تعارضان مفتوحان: المصدر الجديد ينضم إلى أولهما فتحاً."""
    other, clock = "سعادة المراجعين", {"at": T0}
    world["svc"]._clock = lambda: clock["at"]
    series(database, world, {"2025": "85"})
    series(database, world, {"2025": "80"}, code="1.2.1")
    [first] = listed(database, world)["items"]
    clock["at"] = T0 + step
    series(database, world, {"2025": "70"}, name=other)
    series(database, world, {"2025": "60"}, name=other, code="1.2.1")
    lexicon = KnowledgeService(world["svc"], KnowledgeSettings.from_defaults(), clock=lambda: T0)
    term = {"term_ar": NAME, "definition_ar": "نسبة الراضين", "synonyms_ar": [other]}
    saved = run(database, lexicon.save, world["org"].admin(), "lexicon", term)["entry"]
    run(database, lexicon.decide, reviewer(world), "lexicon", uuid.UUID(saved["id"]),
        {"decision": "approve"})  # fmt: skip
    before = {c["id"]: c["revision"] for c in listed(database, world)["items"]}
    assert len(before) == 2
    series(database, world, {"2025": "50"}, name=other, code="1.2.1")
    after = {c["id"]: c["revision"] for c in listed(database, world)["items"]}
    assert after == {**before, first["id"]: before[first["id"]] + 1}


@STEPS
def test_reference_editions_apply_in_the_order_of_their_approval(
    database, http, org, reference_contracts, step
):
    """2025 ثم 2027 ثم 2028 ثم «لا تغيير»: الترتيب بالساعة كان يعيد 2027 أو يلغي 2028."""
    first, second = org.admin(), second_admin(database, org)
    moments = iter(T0 + step * n for n in range(20))
    http.app.state.frameworks._clock = lambda: next(moments)
    for base, edition in (("2025", "2027"), ("2027", "2028"), ("2028", "2029")):
        _as(http, first)
        body = NEW | {"base_edition": base, "edition": edition}
        made = post(http, body)
        assert made.status_code == 201, made.text
        _as(http, second)
        assert settle(http, made.json()["id"]).status_code == 200
        assert racer(http)["edition"] == edition
    assert racer(http)["superseded_editions"] == ["2017", "2025", "2027", "2028"]
    _as(http, first)
    http.app.state.frameworks._clock = lambda: T0 + timedelta(days=-1)
    assert post(http, SAME | {"base_edition": "2029"}).status_code == 201
    assert racer(http)["edition"] == "2029"


def test_the_order_is_not_the_writers_to_choose(database, world, proposed_gap):
    detect(database, world)
    with database.app_scope(world["org"].id) as conn:
        columns = ("tenant_id, framework_id, version_id, coverage_record_id, gap_record_id, gaps,"
                   " computed_by, computed_at")  # fmt: skip
        [old] = conn.execute("SELECT order_seq FROM gap_engine.runs").fetchone()
        [new] = conn.execute(
            f"INSERT INTO gap_engine.runs (id, order_seq, {columns}) SELECT %s, 1, {columns}"  # noqa: S608
            " FROM gap_engine.runs RETURNING order_seq", (uuid.uuid4(),)
        ).fetchone()  # fmt: skip
        assert new > old


# --- الترقية من 0058 ---

AT = datetime(2026, 1, 1, tzinfo=UTC)
LATER = AT + timedelta(days=1)


def _seed(conn, ids, late):
    """صفوف بوقت واحد وصف أحدث، من مستأجرين. الترتيب المعمول به قبل 0059 مكتوب عند كل توقع."""

    def rows(order):
        return [(i, AT) for i in order] + [(late, LATER)]

    u = uuid.uuid4
    for i, at in rows(ids):
        conn.execute(
            "INSERT INTO gap_engine.runs (tenant_id, id, framework_id, version_id,"
            " coverage_record_id, gap_record_id, gaps, computed_by, computed_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, 0, %s, %s)", (u(), i, u(), u(), u(), u(), u(), at),
        )  # fmt: skip
        conn.execute(
            "INSERT INTO drafting.drafts (tenant_id, id, framework_id, framework_version_id,"
            " node_id, node_code, criterion_key, status, document_type, register, situation,"
            " register_matrix_version, market, evidence_item_ids, requested_by, context_enc,"
            " created_at, updated_at) VALUES (%s, %s, %s, %s, %s, '1.1', 'k', 'requested', 'x',"
            " 'x', 'x', 1, 'ae', '{}', %s, '', %s, %s)", (u(), i, u(), u(), u(), u(), at, at),
        )  # fmt: skip
        conn.execute(
            "INSERT INTO advisor.proposals (tenant_id, id, subject_id, kind, code, lens, status,"
            " detail, evidence_item_ids, decision_record_id, engine_id, engine_version,"
            " suggested_register, situation, created_at, updated_at) VALUES (%s, %s, %s,"
            " 'gap_new', 'gap_x', 'macro', %s, '{}', '{}', %s, 'e', '1', 'x', 'x', %s, %s)",
            (u(), i, u(), "open" if i == ids[0] else "rejected", u(), at, at),
        )  # fmt: skip
        conn.execute(
            "INSERT INTO evidence.conflicts (tenant_id, id, fact_key, fact_ar, reason, opened_at)"
            " VALUES (%s, %s, 'k', 'ك', 'values_differ', %s)", (u(), i, at),
        )  # fmt: skip
    review = (
        "INSERT INTO framework.reference_reviews (tenant_id, id, reference_id, outcome, edition,"
        " source_url, reviewed_by, reviewed_at) VALUES (%s, %s, 'r', %s, %s, %s, %s, %s)"
    )
    tenant = u()
    new = ("new_edition", "2", "https://example.org/x")
    conn.execute(review, (tenant, ids[0], *new, u(), AT))
    conn.execute(review, (tenant, ids[1], "unchanged", None, None, u(), AT + timedelta(hours=1)))
    conn.execute(review, (tenant, ids[2], "unchanged", None, None, u(), LATER))
    conn.execute(
        "INSERT INTO framework.reference_decisions (tenant_id, review_id, decision, decided_by,"
        " decided_at) VALUES (%s, %s, 'approved', %s, %s)",
        (tenant, ids[0], u(), AT + timedelta(hours=2)),
    )


def test_rows_written_before_the_migration_keep_their_order(database):
    name, o = f"mansati_t_{secrets.token_hex(6)}", database.owner
    settings = DbSettings(o.host, o.port, name, o.user, o.password, o.connect_timeout)
    ids, late = sorted(uuid.uuid4() for _ in range(3)), uuid.uuid4()
    with o.connect() as conn:
        conn.autocommit = True
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        with settings.connect() as conn:
            every = migrate.discover()
            migrate.apply(conn, every[:58])
            conn.execute("SET session_replication_role = replica")
            _seed(conn, ids, late)
            conn.execute("SET session_replication_role = DEFAULT")
            migrate.apply(conn, every)

            def newest(table):
                query = f"SELECT id FROM {table} ORDER BY order_seq DESC"  # noqa: S608
                return [r[0] for r in conn.execute(query)]

            found = {t: newest(t) for t in TABLES[:4]}
            applied = [r[0] for r in conn.execute(
                "SELECT r.id FROM framework.reference_reviews r"
                " LEFT JOIN framework.reference_decisions d ON d.review_id = r.id"
                " ORDER BY coalesce(d.order_seq, r.order_seq)")]  # fmt: skip
            following = [conn.execute(f"SELECT nextval('{s}')").fetchone()[0] for s in (  # noqa: S608
                "gap_engine.run_order", "drafting.draft_order", "advisor.proposal_order",
                "evidence.conflict_order", "framework.reference_order")]  # fmt: skip
            guarded = conn.execute(
                "SELECT bool_and(c.relrowsecurity AND c.relforcerowsecurity), bool_and(NOT EXISTS ("
                "SELECT 1 FROM pg_trigger t WHERE t.tgrelid = c.oid AND t.tgenabled <> 'O'))"
                " FROM pg_class c WHERE c.oid = ANY(%s::regclass[])", (list(TABLES),)
            ).fetchone()  # fmt: skip
    finally:
        with o.connect() as conn:
            conn.autocommit = True
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
    a, b, c = ids
    assert found["gap_engine.runs"] == [late, c, b, a]  # computed_at DESC, id DESC
    assert found["drafting.drafts"] == [late, a, b, c]  # created_at DESC, id
    assert found["advisor.proposals"] == [late, a, c, b]  # القائم أولاً عند التساوي، ثم id DESC
    assert found["evidence.conflicts"] == [late, a, b, c]  # opened_at DESC, id
    assert applied == [b, a, c]  # الاعتماد من وقت قراره لا من وقت تسجيله
    assert following == [5, 5, 5, 5, 5]
    assert guarded == (True, True)

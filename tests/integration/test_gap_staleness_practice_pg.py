# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-117 (Q-322) على PostgreSQL حقيقي: التشغيل قديم حين تغيّر ما يقرؤه من منهجية مؤشر محتسب، أو رُبطت
ممارسة أو فُك ربطها أو رُفض اقتراحها، كل بسببه؛ ومن تغيّر ذلك خارج نطاقه لا يُقال له شيء، وجملة
النطاق عنده ثابتة قبل التغيير وبعده."""

from __future__ import annotations

import itertools
import uuid
from datetime import timedelta

import pytest

from app.gap_engine.staleness import SCOPE_AR, STALE_AR
from app.policy.api import Role
from tests.evidence_helpers import T0, person
from tests.integration.test_evidence_pg import run
from tests.integration.test_gap_engine_pg import detect, kpi, owner
from tests.integration.test_kpi_effectiveness_pg import (
    METHOD,
    RESULT_KEY,
    UP,
    adaep,  # noqa: F401 - مثبّت
    latest,
    unit_ids,
)
from tests.proposed_contracts import kpi_effectiveness  # noqa: F401

pytestmark = pytest.mark.usefixtures("kpi_effectiveness")


@pytest.fixture
def w(adaep):
    ticks = itertools.count(1)
    adaep["gaps"]._clock = lambda: T0 + timedelta(minutes=next(ticks))
    return adaep


def reasons(database, w, who=None):
    view = latest(database, w, who or owner(w))
    assert all(r["message_ar"] == STALE_AR[r["code"]] for r in view["stale_reasons"])
    return [r["code"] for r in view["stale_reasons"]]


def readers(database, w):
    home = unit_ids(database, w)
    return {
        "tenant": owner(w),
        "criterion": owner(w, RESULT_KEY),
        "other": owner(w, "ADAEP-2026-V2:1.2"),
        "unit": person(w["org"], Role.REVIEWER, f"unit:{home['S1.D2']}"),  # وحدة M2
        "beside": person(w["org"], Role.REVIEWER, f"unit:{home['S1.D1']}"),
    }


def told(database, w, people, code):
    found = {name: latest(database, w, who) for name, who in people.items()}
    for name, view in found.items():
        assert view["stale_scope_ar"] == (None if name == "tenant" else SCOPE_AR)
    return {n for n, v in found.items() if code in [r["code"] for r in v["stale_reasons"]]}


def test_links_and_rejections_mark_the_run_within_the_scope(database, w):
    detect(database, w)
    fid, gaps, who, people = w["framework_id"], w["gaps"], owner(w), readers(database, w)
    assert told(database, w, people, "practice_links") == set()
    affected = {"tenant", "criterion", "unit"}

    run(database, gaps.reject, who, fid, "mandate:M2", "3.1")
    assert reasons(database, w) == ["practice_rejected"]
    assert told(database, w, people, "practice_rejected") == affected
    assert detect(database, w)["stale"] is False
    run(database, gaps.reject, who, fid, "sop:SOP-1", "1.1.1")  # لم يُقترح في التشغيل
    assert reasons(database, w) == []

    run(database, gaps.link, who, fid, "mandate:M2", "3.1")
    assert reasons(database, w) == ["practice_links"]
    assert told(database, w, people, "practice_links") == affected
    run(database, gaps.unlink, who, fid, "mandate:M2", "3.1")
    assert reasons(database, w) == []  # عاد كما حُسب
    run(database, gaps.link, who, fid, "mandate:M2", "3.1")
    assert detect(database, w)["stale"] is False
    run(database, gaps.unlink, who, fid, "mandate:M2", "3.1")
    assert reasons(database, w) == ["practice_links"]


def test_a_practice_outside_the_run_counts_only_when_it_is_live(database, w):
    """اختصاص ينفذه إجراء ليس ممارسة قائمة بذاته، فربطه لا يغيّر حساباً ولا يجعله قديماً أبداً."""
    detect(database, w)
    run(database, w["gaps"].link, owner(w), w["framework_id"], "mandate:M1", "1.1.1")
    assert reasons(database, w) == []
    with database.app_scope(w["org"].id) as conn:  # ثم صار قائماً بحذف خطوات الإجراء الذي ينفذه
        conn.execute("DELETE FROM organization.raci_assignments")
        conn.execute("DELETE FROM organization.sop_steps")
    assert reasons(database, w) == ["practice_links"]
    assert told(database, w, readers(database, w), "practice_links") >= {"tenant", "beside"}


def test_methodology_marks_the_run_when_what_the_run_read_changed(database, w):
    created = kpi(database, w, UP, target="90")
    detect(database, w)
    sender, sid = person(w["org"], Role.EVIDENCE_CONTRIBUTOR), uuid.UUID(created["id"])

    def edit(**fields):
        run(database, w["svc"].set_methodology, sender, sid, {"methodology": {**METHOD, **fields}})

    people = readers(database, w)
    edit()
    assert reasons(database, w) == ["kpi_methodology"]
    # المؤشر على 3.1 بلا وحدة، فلا يخص إدارة
    assert told(database, w, people, "kpi_methodology") == {"tenant", "criterion"}
    assert detect(database, w)["stale"] is False
    edit(formula_ar="الراضون من كل المستجيبين", scope_ar="الجهة كلها")
    assert reasons(database, w) == []  # صياغة أخرى: ما قرأه الحساب كما هو
    edit(owner_unit_id=unit_ids(database, w)["S1.D1"])
    assert reasons(database, w) == ["kpi_methodology"]
    assert detect(database, w)["stale"] is False

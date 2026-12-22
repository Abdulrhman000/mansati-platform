# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-117 على PostgreSQL حقيقي (C5؛ DS-06.R007، DS-03.R026): تشغيل الفجوات قديم متى اختلف ما يُحتسب من
الأدلة عما حُسب به، بسبب مسمى، ولا يجعله قديماً ما لا يغيّر الحساب. ومن تغيّر دليل خارج نطاقه لا يُقال
له شيء."""

from __future__ import annotations

import itertools
import uuid
from datetime import timedelta

import pytest

from app.policy.api import Role
from tests import file_samples as s
from tests.evidence_helpers import KEY, OTHER_KEY, T0, person
from tests.integration.test_changed_evidence_pg import confirm, latest, publish, requirement
from tests.integration.test_conflicts_pg import clash, merge, only, rename, resolve, unit
from tests.integration.test_drafting_pg import owner, world  # noqa: F401 - مثبّت
from tests.integration.test_evidence_cont_pg import relay  # noqa: F401 - مثبّت
from tests.integration.test_evidence_pg import approved, run, upload
from tests.integration.test_gap_engine_pg import detect
from tests.proposed_contracts import changed_evidence, proposed_conflicts  # noqa: F401

CHANGED = ["evidence_changed"]


@pytest.fixture(autouse=True)
def _ordered(world):
    """ترتيب التشغيلات بوقتها، لا بمعرّف عشوائي."""
    ticks = itertools.count(1)
    world["gaps"]._clock = lambda: T0 + timedelta(minutes=next(ticks))


def reasons(database, world, who=None):
    view = latest(database, world, who)
    assert view["stale"] is bool(view["stale_reasons"])
    return [r["code"] for r in view["stale_reasons"]]


def test_only_what_counts_marks_the_run_stale(database, world):
    assert detect(database, world)["stale"] is False
    svc, org = world["svc"], world["org"]
    sender, reviewer = person(org, Role.EVIDENCE_CONTRIBUTOR), person(org, Role.REVIEWER)

    def add(name="a.png"):
        made = upload(database, world, s.png(), name, requirement_id=requirement(world))
        return uuid.UUID(made["id"])

    item, refused = add(), add("b.png")
    assert reasons(database, world) == []  # مسودة جديدة
    for i in (item, refused):
        run(database, svc.submit, sender, i)
    run(database, svc.reject, reviewer, refused, "غير واضح")
    assert reasons(database, world) == []  # لم يُحتسب شيء ولم يخرج شيء
    run(database, svc.approve, reviewer, item)
    assert reasons(database, world) == CHANGED
    [reason] = latest(database, world)["stale_reasons"]
    assert "الأدلة" in reason["message_ar"] and "أعد تشغيل" in reason["message_ar"]
    assert detect(database, world)["stale"] is False

    new = run(database, svc.replace, owner(world), item, s.jpeg(), "c.jpg", {"title_ar": "بديل"})
    new = uuid.UUID(new["id"])
    assert reasons(database, world) == []  # البديل مسودة، والأصل ما زال محتسباً
    run(database, svc.submit, owner(world), new)
    run(database, svc.approve, reviewer, new)
    assert reasons(database, world) == CHANGED
    assert detect(database, world)["stale"] is False


def test_suspension_and_release(database, world, tmp_path, relay, changed_evidence):
    item = approved(database, world, requirement_id=requirement(world))
    detect(database, world)
    publish(database, world, tmp_path, relay)
    assert reasons(database, world) == ["framework_version", *CHANGED]
    assert detect(database, world)["stale"] is False
    confirm(database, world, item)
    assert reasons(database, world) == CHANGED
    assert detect(database, world)["stale"] is False


@pytest.mark.parametrize("outcome", ["merge", "rename"])
def test_a_conflict_opened_then_decided(database, world, proposed_conflicts, outcome):
    detect(database, world)
    (first, _, _), (second, _, _) = clash(database, world)
    assert detect(database, world)["stale"] is False
    conflict = only(database, world)
    decision = (
        merge(conflict, first, unit=unit(database, world))
        if outcome == "merge"
        else rename(conflict, **{first: "رضا المتعاملين الأفراد", second: "رضا الشركات"})
    )
    resolve(database, world, conflict, decision)
    assert reasons(database, world) == CHANGED
    assert detect(database, world)["stale"] is False


def test_opening_a_conflict_marks_it(database, world, proposed_conflicts):
    clash(database, world, first="85", second="85")  # رقمان متفقان: لا تعارض
    assert detect(database, world)["suspension"] is None
    clash(database, world, first="70", second="70")
    assert reasons(database, world) == CHANGED


def test_a_change_outside_the_readers_scope_is_not_told(database, world):
    """المعيار والوحدة كلاهما: من تغيّر ما في نطاقه يعلم، وغيره لا يعلم أن شيئاً تغيّر."""
    with database.app_scope(world["org"].id) as conn:
        units = dict(conn.execute("SELECT code, id::text FROM organization.units").fetchall())
    home, beside = (units[c] for c in sorted(units) if c.count(".") == 1)
    detect(database, world)
    readers = {
        "tenant": owner(world),
        "mine": owner(world, KEY),
        "other": owner(world, OTHER_KEY),
        "home": owner(world, f"unit:{home}"),
        "beside": owner(world, f"unit:{beside}"),
    }
    assert {n for n, who in readers.items() if reasons(database, world, who)} == set()
    approved(database, world, requirement_id=requirement(world), unit_id=home)
    told = {n for n, who in readers.items() if reasons(database, world, who) == CHANGED}
    assert told == {"tenant", "mine", "home"}
    for name in ("other", "beside"):
        assert latest(database, world, readers[name])["stale"] is False

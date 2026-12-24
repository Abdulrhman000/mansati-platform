"""T-203-cont: المقارنة الثلاثية بين نسختي المنصة وقواعد الجهة (Q-342 البند 4، C25)."""

from __future__ import annotations

import copy
import re

from app.engines.api import RuleSet
from app.zero_bureaucracy.rules_labels import AREAS, described, label
from app.zero_bureaucracy.rules_merge import merge, units
from app.zero_bureaucracy.tool_import import changes, flat
from app.zero_bureaucracy.triage import PLATFORM_RULES, platform_rules, platform_version


def dump(content):
    return RuleSet.model_validate(content).model_dump(mode="json")


V1, V2 = dump(platform_rules(1)), dump(platform_rules())


def rule(content, code):
    return next(p for p in content["patterns"] if p["code"] == code)


def states(mine, base=V1, platform=V2):
    return {u.field: u.state for u in units(base, platform, mine) if u.state}


def test_the_current_platform_file_is_the_newest_published_one():
    files = PLATFORM_RULES.parent.glob("ruleset-v*.json")
    numbers = sorted(int(p.stem.removeprefix("ruleset-v")) for p in files)
    assert numbers == list(range(1, platform_version() + 1))


def test_an_untouched_entity_takes_the_whole_platform_version():
    assert set(states(V1).values()) == {"update"}
    made = merge(V1, V2, V1, ())
    assert (dump(made.content), made.kept, made.moved) == (V2, [], [])


def test_what_the_entity_changed_stays_and_is_named():
    mine = copy.deepcopy(V1)
    nine = {"value": "4", "basis": "calibrated", "source_ar": "محضر"}
    rule(mine, "WP-09")["threshold"] = nine  # غيّرته المنصة أيضاً
    rule(mine, "WP-09")["drives"] = None  # لم تغيّره المنصة إلا بنص مصدره
    rule(mine, "WP-02")["waste"] = "motion"  # لم تمسه المنصة
    found = states(mine)
    assert found["patterns.WP-09.threshold"] == "conflict"
    assert found["patterns.WP-02.waste"] == "own"
    made = merge(V1, V2, mine, ())
    assert rule(made.content, "WP-09")["threshold"] == nine
    assert rule(made.content, "WP-02")["waste"] == "motion"
    assert rule(made.content, "WP-02")["threshold"] == rule(V2, "WP-02")["threshold"]
    assert {"patterns.WP-09.threshold", "patterns.WP-09.treatment"} == set(made.kept)
    taken = merge(V1, V2, mine, ["patterns.WP-09.threshold"])
    assert rule(taken.content, "WP-09")["threshold"] == rule(V2, "WP-09")["threshold"]
    assert taken.kept == ["patterns.WP-09.treatment"]


def test_differences_name_values_and_set_source_text_apart():
    rows = {u.field: u.as_dict() for u in units(V1, V2, V1) if u.state}
    [basis] = rows["patterns.WP-09.threshold"]["changes"]
    assert basis["field"] == "patterns.WP-09.threshold.basis"
    assert (basis["before"], basis["after"]) == ("estimated", "sourced")
    assert rows["patterns.WP-01.name_ar"]["changes"][0]["field"] == "patterns.WP-01.name_ar"
    assert rows["thresholds.agent_volume"]["source_only"] is True
    assert rows["dictionary.زيارة"]["changes"]


def test_removed_rows_stay_removed_and_own_phrases_find_a_free_priority():
    mine = copy.deepcopy(V1)
    mine["patterns"] = [p for p in mine["patterns"] if p["code"] != "WP-14"]
    mine["dictionary"] = [p for p in mine["dictionary"] if p["phrase"] != "زيارة"]
    used = {p["priority"] for p in mine["dictionary"]}
    free = next(n for n in range(24, 77) if n not in used)
    mine["dictionary"].append({"phrase": "عبارة الجهة", "pattern": "WP-10", "priority": free})
    made = merge(V1, V2, dump(mine), ())
    content = dump(made.content)
    assert "WP-14" not in {p["code"] for p in content["patterns"]}
    phrases = {p["phrase"]: p["priority"] for p in content["dictionary"]}
    assert "زيارة" not in phrases and len(phrases) == 53
    assert {"patterns.WP-14", "dictionary.زيارة"} <= set(made.kept)
    after = phrases["عبارة الجهة"]
    assert made.moved == [{"phrase": "عبارة الجهة", "before": free, "after": after}]
    assert after == 39 if free <= 39 else after == 77  # رقم «زيارة» خلا، ثم ما بعد آخر عبارة


def test_every_rule_and_every_difference_has_an_arabic_name():
    latin = re.compile(r"[A-Za-z_]{2,}")
    fields = {*flat(V1), *flat(V2), *(u.field for u in units(V1, V2, V1))}
    for field in fields:
        name = label(field)
        assert not latin.search(re.sub(r"WP-\d\d", "", name)), (field, name)
    for row in described(changes(V1, V2)):
        texts = f"{row['before_ar']} {row['after_ar']}".replace("None", "")
        assert not latin.search(re.sub(r"WP-\d\d", "", texts)), row
    assert label("dictionary.أ.ب.priority") == "العبارة «أ.ب»، الأولوية"
    assert label("dictionary.زيارة") == "العبارة «زيارة»"
    assert (label("nothing"), label("nothing.here")) == ("nothing", "nothing، here")
    assert len(AREAS) == 7

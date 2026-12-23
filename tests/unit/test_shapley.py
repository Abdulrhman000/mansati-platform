"""محرك ``attribution.shapley`` (C17 ← C31، T-205-cont؛ DS-07.R008): القيم محسوبة باليد، والمجموع هو
الوفر نفسه بأصغر وحدة، والباقي حتمي، ولا قيمة تحالف تُخمَّن."""

from __future__ import annotations

import random
import uuid
from decimal import Decimal
from fractions import Fraction
from itertools import combinations

import pytest

from app.engines.shapley import AttributionShapley, ShapleyInputs, split

E = [str(uuid.UUID(int=n)) for n in range(1, 9)]


def body(values, amount="100.00"):
    players = sorted({p for key in values for p in key})
    coalitions = [{"members": list(k), "value": v, "evidence_item_ids": [E[i % 8]]}
                  for i, (k, v) in enumerate(values.items())]  # fmt: skip
    return {"players": players, "coalitions": coalitions, "amount": amount}


def shares(values, amount="100.00"):
    out = AttributionShapley().compute(ShapleyInputs.model_validate(body(values, amount)), None)
    return out.output


def test_shapley_values_by_hand():
    out = shares({"a": "6", "b": "2", "ab": "10"}, "50.00")  # أ: (6 + 8)/2 = 7، ب: (2 + 4)/2 = 3
    assert [(s.hours, s.share, s.amount) for s in out.shares] == [
        ("7.0000", 7000, "35.00"), ("3.0000", 3000, "15.00")]  # fmt: skip


def test_an_idle_player_gets_nothing_and_equals_get_the_same():
    out = shares({"a": "4", "b": "4", "c": "0", "ab": "8", "ac": "4", "bc": "4", "abc": "8"})
    assert [s.amount for s in out.shares] == ["50.00", "50.00", "0.00"]


def test_the_remainder_goes_one_unit_at_a_time_in_a_fixed_order():
    equal = {"".join(c): "1" for n in (1, 2, 3) for c in combinations("abc", n)}
    out = shares(equal, "100.00")  # ثلث لكل واحد: السنت الباقي للأول معجمياً
    assert [s.amount for s in out.shares] == ["33.34", "33.33", "33.33"]
    assert [s.share for s in out.shares] == [3334, 3333, 3333]
    assert [s.hours for s in out.shares] == ["0.3334", "0.3333", "0.3333"]
    assert split(5, [Fraction(1), Fraction(1), Fraction(2)]) == [1, 1, 3]  # الأكبر كسراً أولاً
    assert split(0, [Fraction(1), Fraction(2)]) == [0, 0]


def test_shares_always_add_up_and_order_never_matters():
    rng = random.Random(205)  # noqa: S311 - عينات اختبار ثابتة
    for _ in range(60):
        players = "abcde"[: rng.randint(2, 5)]
        gain = {p: rng.randint(0, 10**6) for p in players}
        gain[players[0]] += 1
        subsets = [c for n in range(1, len(players) + 1) for c in combinations(players, n)]
        values = {"".join(c): str(Decimal(sum(gain[p] for p in c)) / 10**4) for c in subsets}
        amount = str(Decimal(rng.randint(1, 10**9)) / 100)
        out = shares(values, amount)
        assert sum(Decimal(s.amount) for s in out.shares) == Decimal(amount)
        assert sum(Decimal(s.hours) for s in out.shares) == Decimal(values[players])
        assert sum(s.share for s in out.shares) == 10_000
        assert shares(dict(reversed(values.items())), amount) == out


def test_hours_only_has_no_amount():
    out = shares({"a": "1", "b": "1", "ab": "2"}, None)
    assert out.amount is None and [s.amount for s in out.shares] == [None, None]


@pytest.mark.parametrize(
    "values",
    [{"a": "1", "ab": "2"}, {"a": "3", "b": "1", "ab": "2"}, {"a": "0", "b": "0", "ab": "0"},
     {"a": "1"}],
)  # fmt: skip
def test_a_missing_or_contradicting_coalition_is_refused(values):
    with pytest.raises(ValueError):
        shares(values)


def test_a_repeated_player_or_a_bare_value_is_refused():
    good = body({"a": "1", "b": "1", "ab": "2"})
    ShapleyInputs.model_validate(good)
    with pytest.raises(ValueError):
        ShapleyInputs.model_validate({**good, "players": ["a", "a", "b"]})
    bare = [{**c, "evidence_item_ids": []} for c in good["coalitions"]]
    with pytest.raises(ValueError):
        ShapleyInputs.model_validate({**good, "coalitions": bare})

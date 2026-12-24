"""محركا العائد (C17 ← C31، T-205؛ DS-07.R003، DS-07.R006): الأرقام محسوبة باليد، والبصمة ثابتة، ولا
قيمة افتراضية لتكلفة ولا لوسيط، وإعدادات الدفتر بمصدرها."""

from __future__ import annotations

import copy
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.engines.roi import (
    AvoidanceInputs,
    CostAvoidance,
    DirectInputs,
    DirectSaving,
    HoursInputs,
    HoursSaved,
    NetInputs,
    NetPriced,
    NetSaving,
    NetWithoutModel,
    PricedInputs,
    StatedInputs,
    money,
)
from app.measurement.api import RoiSettings
from app.policy import authorize as az
from app.policy.api import Operation, Subject, attribution_check
from app.shared.config import load_defaults
from tests.policy_reference import ReferenceEngine

E = [str(uuid.UUID(int=n)) for n in range(6)]
DIRECT = {
    "procedure_id": "p1", "baseline_version": 1, "period": "2026-02", "outputs": ["d1"],
    "steps": [{"step_no": 1, "minutes": "90", "repetitions": "2", "evidence_item_ids": [E[1]]},
              {"step_no": 2, "minutes": "60", "repetitions": "1", "evidence_item_ids": [E[2]]}],
    "actual_hours": {"value": "2.5", "evidence_item_ids": [E[3]]},
    "volume": {"value": "10", "evidence_item_ids": [E[4]]},
    "hour_cost": {"reference_id": "r1", "value": "20.10", "currency": "XTS",
                  "evidence_item_ids": [E[5]]},
}  # fmt: skip
AVOIDED = {
    "reference_id": "r1", "reference_key": "study", "median": "1000.05", "tolerance": "0.10",
    "currency": "XTS", "median_evidence_ids": [E[1]], "output_evidence_ids": [E[2]],
}  # fmt: skip


def direct(**changes):
    inputs = DirectInputs.model_validate({**copy.deepcopy(DIRECT), **changes})
    return DirectSaving().compute(inputs, None).output


def test_direct_saving_is_baseline_minus_actual_times_volume_times_cost():
    out = direct()  # (90×2 + 60) / 60 = 4 ساعات؛ (4 − 2.5) × 10 = 15؛ 15 × 20.10
    assert (out.baseline_hours, out.hours_saved, out.amount) == ("4.0000", "15.0000", "301.50")
    assert Decimal(out.reduction) == Decimal("0.375") and out.currency == "XTS"
    assert list(map(str, out.evidence_item_ids)) == E[1:]


def test_hours_come_out_without_an_amount_before_the_hour_cost():
    body = {k: v for k, v in DIRECT.items() if k != "hour_cost"}
    out = HoursSaved().compute(HoursInputs.model_validate(body), None).output
    assert out.hours_saved == direct().hours_saved
    assert not {"amount", "currency"} & set(out.model_dump())


def test_a_longer_time_is_a_negative_saving_not_zero():
    out = direct(actual_hours={"value": "5", "evidence_item_ids": [E[3]]})
    assert (out.hours_saved, out.amount) == ("-10.0000", "-201.00")


def test_a_zero_baseline_has_no_reduction_ratio():
    zero = {"step_no": 1, "minutes": "0", "repetitions": "1", "evidence_item_ids": [E[1]]}
    out = direct(steps=[zero], actual_hours={"value": "0", "evidence_item_ids": [E[3]]})
    assert out.reduction is None and out.amount == "0.00"


def test_step_order_does_not_change_the_result():
    assert direct(steps=DIRECT["steps"][::-1]) == direct()


def test_avoidance_is_the_median_with_its_tolerance():
    out = CostAvoidance().compute(AvoidanceInputs.model_validate(AVOIDED), None).output
    assert (out.amount, out.low, out.high) == ("1000.05", "900.05", "1100.06")
    assert list(map(str, out.evidence_item_ids)) == E[1:3]


@pytest.mark.parametrize(
    ("model", "body", "field", "value"),
    [
        (DirectInputs, DIRECT, "hour_cost", None),
        (DirectInputs, DIRECT, "hour_cost", {**DIRECT["hour_cost"], "value": "0"}),
        (DirectInputs, DIRECT, "volume", {"value": "10", "evidence_item_ids": []}),
        (DirectInputs, DIRECT, "outputs", []),
        (AvoidanceInputs, AVOIDED, "median", "0"),
        (AvoidanceInputs, AVOIDED, "tolerance", "1"),
        (AvoidanceInputs, AVOIDED, "median_evidence_ids", []),
    ],
)  # fmt: skip
def test_no_figure_without_its_source(model, body, field, value):
    model.model_validate(body)
    with pytest.raises(ValueError):
        model.model_validate({**body, field: value})


def test_money_rounds_half_up_without_a_negative_zero():
    assert (money(Decimal("0.005")), money(Decimal("-0.001"))) == ("0.01", "0.00")


def test_only_the_tolerance_has_a_default_and_it_is_an_estimate():
    settings = {k: v for k, v in load_defaults().items() if k.startswith("measurement.")}
    assert set(settings) == {"measurement.avoidance.default_tolerance",
                             "measurement.ledger.max_limit"}  # fmt: skip
    assert {s.status for s in settings.values()} == {"تقدير"}
    assert RoiSettings.from_defaults().default_tolerance == Decimal("0.1")
    with pytest.raises(ValueError, match="measurement"):
        RoiSettings(Decimal(1), 10)


class Broken(ReferenceEngine):
    def __init__(self, answer):
        self.answer = answer

    def decide(self, document, query="authz"):
        return {**self.answer, "revision": self.revision}


@pytest.mark.parametrize(
    "answer",
    [{}, {"allowed": True, "reason": "allowed"},
     {"allowed": True, "reason": "shares_incomplete", "operations": []},
     {"allowed": False, "reason": "other", "operations": []}],
)  # fmt: skip
def test_an_unreadable_verdict_is_a_refusal(monkeypatch, answer):
    monkeypatch.setattr(az, "_current_engine", lambda: Broken(answer))
    subject = Subject(uuid.uuid4(), uuid.uuid4(), frozenset())
    day = date(2026, 2, 1)
    verdict = attribution_check(subject, "e", [Operation("a:1", day, day)], [])
    assert (verdict.allowed, verdict.reason) == (False, "policy_error")


# --- الوفر الصافي (T-205-cost) ---

RATE = {"reference_id": "r2", "value": "3.6725", "currency": "XTS", "base": "USD",
        "evidence_item_ids": [E[2]]}  # fmt: skip
NET = {
    "entry_id": "e1", "gross": "100.50", "currency": "XTS", "gross_record_id": E[0],
    "evidence_item_ids": [E[1]], "first": "2026-02-01", "last": "2026-02-28",
    "calls": [{"id": E[4], "local": True, "tokens": 3000},
              {"id": E[3], "local": False, "tokens": 10, "cost": "2.000000", "currency": "USD"}],
    "local_cost": {"reference_id": "r1", "value": "0.5", "currency": "USD",
                   "evidence_item_ids": [E[5]]},
    "rates": [RATE],
}  # fmt: skip


def net(**changes):
    inputs = NetInputs.model_validate({**copy.deepcopy(NET), **changes})
    return NetSaving().compute(inputs, None)


def test_the_net_is_the_saving_minus_the_priced_calls():
    made = net()  # (2 + 3000 × 0.5 ÷ 1,000,000) × 3.6725 = 7.35050875
    out = made.output
    assert (out.gross, out.model_cost, out.amount) == ("100.50", "7.35", "93.15")
    assert (out.calls, out.tokens, out.currency) == (2, 3010, "XTS")
    assert list(map(str, out.evidence_item_ids)) == [E[1], E[2], E[5]]
    half = {"reference_id": "r1", "value": "5", "currency": "XTS", "evidence_item_ids": [E[5]]}
    calls = [{"id": E[4], "local": True, "tokens": 1000}]  # 0.005 نصف للأعلى
    out = net(calls=calls, local_cost=half, rates=[]).output
    assert (out.model_cost, out.amount) == ("0.01", "100.49")


def test_small_calls_are_rounded_once_after_the_sum():
    calls = [{"id": str(uuid.UUID(int=n)), "local": False, "tokens": 1, "cost": "0.004",
              "currency": "XTS"} for n in range(100)]  # fmt: skip
    assert net(calls=calls, local_cost=None, rates=[]).output.model_cost == "0.40"


@pytest.mark.parametrize(
    "changes",
    [{"calls": []}, {"local_cost": None}, {"rates": []}, {"rates": [RATE, {**RATE, "base": "EUR"}]},
     {"rates": [{**RATE, "currency": "EUR"}]}, {"calls": [NET["calls"][1]]},
     {"calls": [{**NET["calls"][0], "cost": "1", "currency": "USD"}]},
     {"calls": [NET["calls"][0], {**NET["calls"][1], "cost": "0"}]},
     {"calls": [NET["calls"][0], {**NET["calls"][1], "cost": None}]},
     {"calls": [NET["calls"][0]] * 2}, {"evidence_item_ids": []}],
)  # fmt: skip
def test_an_incomplete_net_is_refused_not_estimated(changes):
    with pytest.raises(ValueError):  # noqa: PT011 - أي نقص يرفضه النموذج
        net(**changes)


# --- الصافي بإقرار (T-207-cont) ---

STATED = {k: NET[k] for k in NET if k not in ("calls", "local_cost", "rates")} | {
    "statement_id": E[3], "statement_evidence_ids": [E[2]]}  # fmt: skip


def test_a_stated_net_is_the_saving_itself_with_the_evidence_of_the_statement():
    out = NetWithoutModel().compute(StatedInputs.model_validate(STATED), None).output
    assert (out.gross, out.model_cost, out.amount) == ("100.50", "0.00", "100.50")
    assert (out.calls, out.tokens) == (0, 0)
    assert list(map(str, out.evidence_item_ids)) == [E[1], E[2]]
    for bare in ({"statement_evidence_ids": []}, {"calls": []}, {"statement_id": None}):
        with pytest.raises(ValueError):  # noqa: PT011 - أي نقص يرفضه النموذج
            StatedInputs.model_validate({**STATED, **bare})


# --- الصافي بسعر نموذج معتمد (T-205-link) ---

PRICE = {"reference_id": "r3", "model": "pub/m-1", "value": "3", "output_value": "15",
         "currency": "USD", "evidence_item_ids": [E[2]]}  # fmt: skip
PRICED = {**NET, "prices": [PRICE], "calls": [
    {"id": E[4], "model": None, "input_tokens": 1000, "output_tokens": 2000},
    {"id": E[3], "model": "pub/m-1", "input_tokens": 100_000, "output_tokens": 20_000}],
}  # fmt: skip


def priced(**changes):
    inputs = PricedInputs.model_validate({**copy.deepcopy(PRICED), **changes})
    return NetPriced().compute(inputs, None).output


def test_each_direction_is_priced_by_its_approved_value():
    out = priced()  # (3000×0.5 + 100000×3 + 20000×15) ÷ 1,000,000 × 3.6725 = 2.20900875
    assert (out.model_cost, out.amount, out.calls, out.tokens) == ("2.21", "98.29", 2, 123_000)
    assert list(map(str, out.evidence_item_ids)) == [E[1], E[2], E[5]]


@pytest.mark.parametrize(
    "changes",
    [{"prices": []}, {"prices": [PRICE, {**PRICE, "model": "pub/m-2"}]},
     {"prices": [{**PRICE, "model": "pub/m-2"}]}, {"prices": [{**PRICE, "output_value": "0"}]},
     {"prices": [{**PRICE, "evidence_item_ids": []}]}, {"prices": [PRICE, PRICE]},
     {"local_cost": None}, {"calls": [PRICED["calls"][1]]}, {"rates": []}, {"calls": []},
     {"calls": [PRICED["calls"][0], {**PRICED["calls"][1], "output_tokens": None}]}],
)  # fmt: skip
def test_a_price_without_its_model_or_evidence_is_refused(changes):
    with pytest.raises(ValueError):  # noqa: PT011 - أي نقص يرفضه النموذج
        priced(**changes)

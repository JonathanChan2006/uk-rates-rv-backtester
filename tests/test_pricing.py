import numpy as np
import pytest

from rvbt.curves import ZeroCurve
from rvbt.execution import CostModel
from rvbt.instruments import ZeroLeg, one_day_return
from rvbt.portfolio import gilt_vs_ois

MATS = np.array([0.5, 1, 2, 3, 5, 7, 10, 15, 20])


def curve(rates) -> ZeroCurve:
    return ZeroCurve(MATS, np.asarray(rates, dtype=float))


def test_price_is_discount_factor():
    c = curve(np.full(len(MATS), 0.04))
    assert ZeroLeg("gilt", 5.0).price(c) == pytest.approx(np.exp(-0.04 * 5))


def test_interpolation_between_nodes_and_out_of_range():
    c = curve(np.linspace(0.02, 0.05, len(MATS)))
    assert c.rate(4.0) == pytest.approx((c.rate(3.0) + c.rate(5.0)) / 2)
    with pytest.raises(ValueError):
        c.rate(25.0)


def test_missing_points_are_skipped():
    rates = np.full(len(MATS), 0.03)
    rates[0] = np.nan
    c = curve(rates)
    assert c.maturities[0] == 1.0


def test_dv01_matches_bump_and_reprice():
    c = curve(np.linspace(0.03, 0.045, len(MATS)))
    leg = ZeroLeg("gilt", 10.0)
    value = 1_000_000.0
    face = value / leg.price(c)
    loss_from_1bp_rise = face * (leg.price(c) - leg.price(c.shifted(1.0)))
    assert loss_from_1bp_rise == pytest.approx(value * leg.dv01_per_unit_value, rel=1e-3)
    assert leg.value_for_dv01(10_000.0) == pytest.approx(10_000.0 / (10.0 * 1e-4))


def test_attribution_sums_to_full_repricing():
    rng = np.random.default_rng(1)
    today = curve(0.03 + 0.001 * np.sqrt(MATS))
    nxt = curve(today.rates + rng.normal(0, 0.0005, len(MATS)))
    leg, dt, funding = ZeroLeg("gilt", 5.0), 3 / 365, 0.028
    r = one_day_return(leg, today, nxt, funding, dt)
    direct = nxt.discount(leg.tenor - dt) / today.discount(leg.tenor) - 1 - funding * dt
    assert r.total == pytest.approx(direct, abs=1e-14)


def test_upward_sloping_curve_has_positive_roll():
    today = curve(0.02 + 0.004 * np.sqrt(MATS))
    r = one_day_return(ZeroLeg("gilt", 5.0), today, today, 0.02, 1 / 365)
    assert r.roll > 0
    assert r.curve == 0
    assert r.carry == pytest.approx((today.rate(5.0) - 0.02) / 365)


def test_flat_unchanged_curve_financed_at_same_rate_earns_nothing():
    c = curve(np.full(len(MATS), 0.04))
    r = one_day_return(ZeroLeg("ois", 10.0), c, c, 0.04, 1 / 365)
    # Not exactly zero: the bond accrues with continuous compounding and the
    # financing is a simple rate. The gap is second order, about 6e-9.
    assert abs(r.total) < 1e-8


def test_cost_is_bp_times_dv01_traded():
    basket = gilt_vs_ois(5.0)
    costs = CostModel({"gilt": 0.5, "ois": 0.25})
    # Entering a 10,000 per bp spread trade: 10,000 * 0.5 + 10,000 * 0.25
    assert costs.cost(basket.legs, basket.leg_dv01(1, 10_000.0)) == pytest.approx(7_500.0)
    assert costs.cost(basket.legs, basket.leg_dv01(-1, 10_000.0)) == pytest.approx(7_500.0)

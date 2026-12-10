"""The one instrument the engine trades: a financed zero-coupon position.

Both sides of a gilt-vs-OIS trade reduce to the same thing.

  * Long a gilt, financed overnight: you own a bond priced off the gilt curve and
    pay an overnight rate on the cash you borrowed to buy it.
  * Receive fixed on an OIS: you receive a fixed rate and pay compounded SONIA.
    Its value moves exactly like a bond priced off the OIS curve whose purchase
    was financed at SONIA.

So a leg is "a zero-coupon bond on some curve, financed overnight". Being short
the leg (short a gilt, or paying fixed on the OIS) is the same with the sign flipped.

One-day P&L per 1 of market value, holding from today (t) to the next day (t+dt):

    total = P_next(T - dt) / P_today(T) - 1  -  funding * dt

and it splits exactly into three parts:

    carry  = (z_today(T) - funding) * dt
             Yield earned minus financing paid, if nothing else changed.
    roll   = P_today(T - dt) / P_today(T) - 1 - z_today(T) * dt
             The bond is one day shorter. If the curve slopes upward, a shorter
             bond has a lower yield, hence a higher price: "rolling down the curve".
    curve  = (P_next(T - dt) - P_today(T - dt)) / P_today(T)
             The effect of the curve itself moving overnight.
"""

from __future__ import annotations

from dataclasses import dataclass

from .curves import ZeroCurve

BP = 1e-4


@dataclass(frozen=True)
class ZeroLeg:
    """A zero-coupon position of maturity ``tenor`` years on curve ``curve``."""

    curve: str  # "gilt" or "ois"
    tenor: float

    def price(self, curve: ZeroCurve) -> float:
        """Price per 1 of face value."""
        return curve.discount(self.tenor)

    @property
    def dv01_per_unit_value(self) -> float:
        """DV01 per 1 of market value.

        DV01 is the money lost when the yield rises by one basis point. For a
        zero-coupon bond P = exp(-z*T), so dP/dz = -T*P: a 1bp rise loses
        T * 0.0001 per 1 of market value, whatever the level of rates.
        """
        return self.tenor * BP

    def value_for_dv01(self, dv01: float) -> float:
        """Market value needed to carry ``dv01`` of risk (sign preserved)."""
        return dv01 / self.dv01_per_unit_value


@dataclass(frozen=True)
class LegReturn:
    """One-day return per 1 of market value, split by source."""

    carry: float
    roll: float
    curve: float

    @property
    def total(self) -> float:
        return self.carry + self.roll + self.curve


def one_day_return(leg: ZeroLeg, today: ZeroCurve, next_day: ZeroCurve,
                   funding_rate: float, dt: float) -> LegReturn:
    """Return of holding ``leg`` from ``today`` to ``next_day``, ``dt`` years apart.

    ``funding_rate`` is the overnight rate paid on the financing (simple, annualised).
    """
    p_start = today.discount(leg.tenor)
    p_aged_same_curve = today.discount(leg.tenor - dt)
    p_aged_new_curve = next_day.discount(leg.tenor - dt)
    z = today.rate(leg.tenor)

    carry = (z - funding_rate) * dt
    roll = p_aged_same_curve / p_start - 1.0 - z * dt
    curve = (p_aged_new_curve - p_aged_same_curve) / p_start
    return LegReturn(carry=carry, roll=roll, curve=curve)


def running_carry(leg: ZeroLeg, curve: ZeroCurve, funding_rate: float) -> float:
    """Carry plus roll-down per year, per 1 of market value, if the curve stays put.

    This is what the position earns for simply being held. It is known at the
    close: it uses only today's curve and today's financing rate.
    """
    dt = 1.0 / 365.0
    r = one_day_return(leg, curve, curve, funding_rate, dt)
    return (r.carry + r.roll) / dt

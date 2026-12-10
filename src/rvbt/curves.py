"""A zero-coupon yield curve on a single date.

A zero rate z(T) is the yield on a bond that pays 1 at time T and nothing before.
With continuous compounding, the price today of that bond (the "discount factor")
is exp(-z(T) * T). Every price in this project comes from that one formula.
"""

from __future__ import annotations

import numpy as np


class ZeroCurve:
    """Zero rates at a set of maturities, with linear interpolation in between."""

    def __init__(self, maturities, rates):
        maturities = np.asarray(maturities, dtype=float)
        rates = np.asarray(rates, dtype=float)
        valid = ~np.isnan(rates)
        self.maturities = maturities[valid]
        self.rates = rates[valid]
        if len(self.maturities) < 2:
            raise ValueError("a curve needs at least two points")

    def rate(self, tau: float) -> float:
        """Zero rate (decimal, continuously compounded) for maturity ``tau`` years."""
        if tau < self.maturities[0] or tau > self.maturities[-1]:
            raise ValueError(
                f"maturity {tau:.3f}y is outside the curve "
                f"({self.maturities[0]:.3f}y to {self.maturities[-1]:.3f}y)"
            )
        return float(np.interp(tau, self.maturities, self.rates))

    def discount(self, tau: float) -> float:
        """Price today of 1 paid in ``tau`` years."""
        return float(np.exp(-self.rate(tau) * tau))

    def shifted(self, bp: float) -> "ZeroCurve":
        """The same curve with every rate moved by ``bp`` basis points."""
        return ZeroCurve(self.maturities, self.rates + bp * 1e-4)

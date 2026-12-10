"""Baskets: every trade in this project is a DV01-weighted set of legs.

A basket has a *yield*, the weighted sum of its legs' zero rates, in basis points:

    gilt vs OIS at 5y :  +1 * gilt(5y)  -1 * ois(5y)
    2s5s10s butterfly :  +1 * gilt(5y)  -0.5 * gilt(2y)  -0.5 * gilt(10y)
    2s10s slope       :  +1 * gilt(10y) -1 * gilt(2y)

Position convention: direction +1 means "positioned to profit if the basket yield
FALLS". That is, long the legs with positive weight and short the legs with
negative weight. Direction -1 is the opposite.

Sizing: ``risk_per_bp`` is the money made if the basket yield falls by 1bp (for
direction +1) with the legs' own weights holding. Each leg carries a DV01 of
weight * direction * risk_per_bp, so the legs offset: a parallel move in all
yields makes nothing when the weights sum to zero. That is "DV01-neutral".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data.loaders import MarketData
from .instruments import ZeroLeg


@dataclass(frozen=True)
class Basket:
    name: str
    legs: tuple[ZeroLeg, ...]
    weights: tuple[float, ...]

    def __post_init__(self):
        if len(self.legs) != len(self.weights):
            raise ValueError("one weight per leg")

    def yield_bp(self, md: MarketData) -> pd.Series:
        """Basket yield in basis points on every date. NaN if any leg is missing."""
        total = 0.0
        for leg, w in zip(self.legs, self.weights):
            total = total + w * leg_rate_series(md, leg)
        return (total * 1e4).rename(self.name)

    def leg_dv01(self, direction: int, risk_per_bp: float) -> np.ndarray:
        """DV01 held in each leg. Positive = long the bond / receiving fixed."""
        return np.array(self.weights) * direction * risk_per_bp

    def leg_values(self, direction: int, risk_per_bp: float) -> np.ndarray:
        """Market value held in each leg to deliver those DV01s."""
        dv01 = self.leg_dv01(direction, risk_per_bp)
        return np.array([leg.value_for_dv01(d) for leg, d in zip(self.legs, dv01)])


def leg_rate_series(md: MarketData, leg: ZeroLeg) -> pd.Series:
    """Zero rate of ``leg`` on every date (decimal)."""
    table = md.curves[leg.curve]
    if leg.tenor in table.columns:
        return table[leg.tenor]
    cols = table.columns.values
    return table.apply(
        lambda row: np.interp(leg.tenor, cols[row.notna().values], row.dropna().values), axis=1
    )


# The baskets used in the report.
def gilt_vs_ois(tenor: float) -> Basket:
    return Basket(f"gilt-OIS {tenor:g}y",
                  (ZeroLeg("gilt", tenor), ZeroLeg("ois", tenor)), (1.0, -1.0))


def butterfly(short: float, belly: float, long: float, curve: str = "gilt") -> Basket:
    return Basket(f"{curve} {short:g}s{belly:g}s{long:g}s fly",
                  (ZeroLeg(curve, short), ZeroLeg(curve, belly), ZeroLeg(curve, long)),
                  (-0.5, 1.0, -0.5))


def slope(short: float, long: float, curve: str = "gilt") -> Basket:
    return Basket(f"{curve} {short:g}s{long:g}s slope",
                  (ZeroLeg(curve, short), ZeroLeg(curve, long)), (-1.0, 1.0))

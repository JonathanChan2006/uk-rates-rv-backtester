"""Transaction costs.

Rates trades are quoted in yield, so the cost of crossing the bid-offer is
naturally measured in basis points: trading a leg costs

    cost = |DV01 traded| * half_spread_bp

where ``half_spread_bp`` is half the bid-offer width for that market, i.e. the
distance from mid to the price you actually get. The defaults below are
assumptions for liquid benchmark maturities, not sourced quotes, and the report
tests how results change as they vary.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .instruments import ZeroLeg

DEFAULT_HALF_SPREAD_BP = {"gilt": 0.5, "ois": 0.25}


@dataclass(frozen=True)
class CostModel:
    half_spread_bp: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_HALF_SPREAD_BP))

    def cost(self, legs: tuple[ZeroLeg, ...], dv01_traded: np.ndarray) -> float:
        """Money cost of trading ``dv01_traded`` in each leg (signs ignored)."""
        return float(sum(abs(d) * self.half_spread_bp[leg.curve]
                         for leg, d in zip(legs, dv01_traded)))

    def scaled(self, factor: float) -> "CostModel":
        return CostModel({k: v * factor for k, v in self.half_spread_bp.items()})


ZERO_COST = CostModel({"gilt": 0.0, "ois": 0.0})

"""Strategy: turns the signal into a desired position, one day at a time.

The engine calls ``on_close(z)`` once per day with that day's z-score and gets
back the direction the strategy wants to hold: +1, 0 or -1. The strategy never
sees prices or future data, only the signal value for the day it is deciding on.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class ZScoreMeanReversion:
    """Fade large z-scores, on the view that the basket yield returns to its average.

    z > +entry : yield is unusually HIGH, expect it to fall  -> direction +1
    z < -entry : yield is unusually LOW,  expect it to rise  -> direction -1
    |z| < exit : back near average                           -> take profit, go flat
    |z| > stop : moved much further against us               -> cut the loss
    held longer than max_hold days                           -> give up

    After a stop or a time-out the strategy waits for |z| to come back inside the
    entry level before it may open a new trade, so it does not re-enter the same
    stretched move the next day.

    Optional carry filter: with ``min_carry`` set, a trade is opened only if the
    position would earn at least that much carry plus roll-down (bp of risk per
    year) while it waits. ``min_carry=0`` means "never pay to hold the trade".
    """

    entry: float = 2.0
    exit: float = 0.5
    stop: float = 4.0
    max_hold: int = 60
    min_carry: float | None = None

    position: int = field(default=0, init=False)
    days_held: int = field(default=0, init=False)
    armed: bool = field(default=True, init=False)
    last_event: str = field(default="", init=False)

    def reset(self) -> None:
        self.position, self.days_held, self.armed, self.last_event = 0, 0, True, ""

    def on_close(self, z: float, carry: float = float("nan")) -> int:
        """``z`` is today's z-score; ``carry`` is the running carry of direction +1."""
        self.last_event = ""
        if z is None or math.isnan(z):
            if self.position != 0:
                self.last_event = "no signal"
            self.position, self.days_held = 0, 0
            return 0

        if self.position != 0:
            self.days_held += 1
            stretch = z * self.position  # how far the yield still sits on the side we entered
            if stretch < self.exit:  # back near average, or through it
                self._close("target")
            elif stretch > self.stop:
                self._close("stop")
                self.armed = False
            elif self.days_held >= self.max_hold:
                self._close("time")
                self.armed = False
        else:
            if not self.armed and abs(z) < self.entry:
                self.armed = True
            if self.armed and abs(z) > self.entry and abs(z) < self.stop:
                direction = 1 if z > 0 else -1
                if self.min_carry is None or direction * carry >= self.min_carry:
                    self.position = direction
                    self.days_held = 0
                    self.last_event = "entry"
                else:
                    self.last_event = "skipped: carry"
        return self.position

    def _close(self, reason: str) -> None:
        self.position, self.days_held, self.last_event = 0, 0, reason

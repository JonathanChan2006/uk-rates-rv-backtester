"""Signals. Everything here uses only data up to and including the day it is dated."""

from __future__ import annotations

import numpy as np
import pandas as pd


def rolling_zscore(series: pd.Series, window: int) -> pd.Series:
    """How many standard deviations today's value is from its recent average.

    The mean and standard deviation on day t use the ``window`` observations ending
    on day t. No later data enters, so the value is known at the close of day t.
    The first ``window - 1`` days are NaN.
    """
    mean = series.rolling(window, min_periods=window).mean()
    std = series.rolling(window, min_periods=window).std()
    return ((series - mean) / std.where(std > 0)).rename("z")


def half_life(series: pd.Series) -> dict[str, float]:
    """Estimate how fast a series reverts, by fitting  change = a + b * level.

    If b < 0 the series pulls back toward its mean, and a gap closes by half in
    -ln(2) / ln(1 + b) days. The t-statistic of b is the Dickey-Fuller statistic:
    values below about -2.86 reject "no mean reversion" at the 5% level.
    """
    s = series.dropna()
    level = s.shift(1).dropna()
    change = s.diff().dropna()
    x = np.column_stack([np.ones(len(level)), level.values])
    coef, *_ = np.linalg.lstsq(x, change.values, rcond=None)
    resid = change.values - x @ coef
    sigma2 = resid @ resid / (len(change) - 2)
    se_b = float(np.sqrt(sigma2 * np.linalg.inv(x.T @ x)[1, 1]))
    b = float(coef[1])
    hl = -np.log(2) / np.log(1 + b) if -1 < b < 0 else np.inf
    return {"b": b, "t_stat": b / se_b, "half_life_days": float(hl)}


# --- Kalman filter: the "local level" model ---------------------------------
#
#     observed[t] = level[t] + noise[t]          noise variance  r
#     level[t]    = level[t-1] + shock[t]        shock variance  q * r
#
# The observed series is a hidden level that wanders, plus noise that does not
# persist. The filter's estimate of the level is updated each day by a fraction
# (the gain) of that day's surprise. Only the ratio q matters for the estimate:
# a small q means "mostly noise", so the level moves slowly; a large q means
# "mostly real", so the level follows the data.


def local_level_filter(series: pd.Series, q: float) -> pd.DataFrame:
    """Run the filter with shock-to-noise variance ratio ``q`` (noise variance 1).

    Columns, all known at the close of the day they are dated:
      predicted   the level expected for today, from data up to yesterday
      surprise    today's value minus ``predicted``
      variance    the model's variance of ``surprise`` (in units of the noise variance)
      gain        the fraction of the surprise added to the level
      level       the level after seeing today's value
    """
    y = series.values.astype(float)
    n = len(y)
    out = np.full((n, 5), np.nan)
    level, p = y[0], 1.0  # start on the first observation, uncertain by one noise variance
    out[0] = [np.nan, np.nan, np.nan, 1.0, level]
    for t in range(1, n):
        p_pred = p + q
        f = p_pred + 1.0
        k = p_pred / f
        v = y[t] - level
        out[t] = [level, v, f, k, level + k * v]
        level, p = level + k * v, p_pred * (1.0 - k)
    return pd.DataFrame(out, index=series.index,
                        columns=["predicted", "surprise", "variance", "gain", "level"])


def fit_local_level(series: pd.Series) -> dict[str, float]:
    """Choose ``q`` by maximum likelihood on ``series``; also returns the noise variance.

    For each q on a grid the noise variance has a closed-form best value, so
    the search is over one number.
    """
    best = None
    for q in 10.0 ** np.arange(-5.0, 3.01, 0.05):
        f = local_level_filter(series, q).dropna()
        r = float(np.mean(f["surprise"] ** 2 / f["variance"]))
        loglik = -0.5 * (len(f) * np.log(r) + np.log(f["variance"]).sum())
        if best is None or loglik > best["loglik"]:
            best = {"q": float(q), "r": r, "loglik": float(loglik), "gain": steady_gain(q)}
    return best


def steady_gain(q: float) -> float:
    """The gain the filter settles to for a given ``q``."""
    p = (q + np.sqrt(q * q + 4.0 * q)) / 2.0
    return float(p / (p + 1.0))


def q_for_gain(gain: float) -> float:
    """The ``q`` whose settled gain is ``gain``. Inverse of ``steady_gain``."""
    return gain * gain / (1.0 - gain)


def kalman_zscore(series: pd.Series, q: float, scale_window: int) -> pd.Series:
    """Today's surprise against the filtered level, in units of its recent size.

    The divisor is the root-mean-square surprise over the last ``scale_window``
    days, so the score adapts to calm and volatile periods the same way the
    rolling z-score does.
    """
    surprise = local_level_filter(series, q)["surprise"]
    scale = np.sqrt((surprise ** 2).rolling(scale_window, min_periods=scale_window).mean())
    return (surprise / scale.where(scale > 0)).rename("z")

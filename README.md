# Does the gilt-OIS spread mean-revert enough to trade?

A backtest of relative-value strategies in UK rates, January 2016 to October 2026.

## Summary

This project builds a small backtest engine for rates and uses it to test five mean-reversion trades: the spread between gilt yields and SONIA OIS rates at 2, 5 and 10 years, a 2s5s10s gilt butterfly, and the 2s10s gilt slope.

**The strategies do not make money.** With a one-day gap between signal and trade, profit before costs is close to zero for four of them and negative for the slope. After costs every one loses.

- Net Sharpe ratios at the default parameters range from -0.25 to -1.04.
- Only 7 of 60 parameter combinations have a positive net Sharpe, and none exceeds +0.4.
- Parameters chosen on 2016-2021 lose money on 2022-2026 in four of five cases.

**The most useful finding is about the backtest, not the strategy.** If the engine is allowed to trade on the same close that generated the signal, the 10-year spread strategy shows a net Sharpe of +0.86. Trading one day later turns that into -0.48. The apparent profit comes from one-day noise in the fitted yield curves that has already reversed by the time anyone could trade on it.

Five extensions follow. The first two move the test closer to how a desk approaches the spread; the third replaces the rolling average with a Kalman filter; the fourth and fifth leave the fitted curves behind and use minute-by-minute futures quotes.

- **A carry filter and a smoothed signal improve the result in every case, but do not produce a strategy.** The best full-sample net Sharpe among the variants is +0.34, and only 3 of 15 are positive in both halves of the sample.
- **Central-bank supply does move the spread, by less than it costs to trade.** In the three days before a Bank of England QT sale, the gilt-OIS spread at the maturity being sold widens by 0.76bp on average, against 0.17bp for a typical three days in that period. A round trip costs 1.5bp.
- **A Kalman filter does not find a long-term average to revert to.** Fitted to the data, it puts 56% to 81% of each day's move in the spreads into the level, so its "average" is close to the spread itself. Forced to move slowly, it loses less than the 60-day average and still loses in all five baskets.
- **Intraday, on real futures quotes, there is a small edge before costs and a loss after them.** Fading gaps between the Long Gilt future and SONIA futures has a gross Sharpe of 1.64 in 2019-2022 and 0.58 in the held-back 2023-2026. Paying the quoted bid-offer turns both into about -1.4.
- **A Bank of England decision is priced in about ten minutes.** SONIA futures move nine times as much as usual in the ten minutes around the noon announcement, the bid-offer more than doubles for a few minutes, and the first move says nothing about the rest of the day. Following it loses; fading it does not cover costs.

## Data

All data is public and comes from the Bank of England.

- **Gilt and OIS zero curves.** Daily fitted curves of continuously compounded zero-coupon rates, at monthly maturities out to 5 years and half-yearly beyond. The sample is 2,737 business days from 4 January 2016 to 30 October 2026.
- **SONIA.** The daily overnight fixing, used as the financing rate.

The Bank's notes say the OIS curve was extended from 5 to 25 years in December 2021. The downloaded archive nevertheless contains maturities to 25 years from January 2016, so the 10-year spread has the full sample. One day (1 May 2024) lacks OIS data beyond 5 years and is skipped for trades that need it.

![Gilt minus OIS spreads](report/figures/spreads.png)

The spreads are not stable around a fixed level. The 2-year spread fell below -100bp in late 2022, when short-dated gilts yielded far less than OIS, and all three have risen since 2023 as gilts cheapened against swaps.

![Curve baskets](report/figures/curve_baskets.png)

| Basket | Mean (bp) | Std dev (bp) | Daily change sd (bp) | 60-day sd, median (bp) | Half-life (days) | DF t-stat |
|---|---:|---:|---:|---:|---:|---:|
| gilt-OIS 2y | -17.87 | 26.01 | 2.51 | 2.60 | 153 | -2.45 |
| gilt-OIS 5y | -4.63 | 21.68 | 2.14 | 2.31 | 147 | -2.49 |
| gilt-OIS 10y | 22.84 | 18.61 | 2.24 | 2.45 | 99 | -3.04 |
| gilt 2s5s10s fly | -13.88 | 6.32 | 0.68 | 1.57 | 102 | -3.33 |
| gilt 2s10s slope | 49.60 | 45.34 | 2.95 | 6.93 | 255 | -2.19 |

Reading the table:

- **Mean reversion is slow.** Half-lives are 99 to 255 trading days.
- **The statistical evidence for mean reversion is weak.** Only the 10-year spread and the butterfly pass the Dickey-Fuller test at the 5% level (statistic below -2.86).
- **The spreads are noisy day to day.** For the three spreads, one day's change has about the same standard deviation as the level over 60 days. This matters later.

## Method

### Engine

The engine follows the pipeline common to industry backtesters: market data, signal, strategy, execution with costs, accounting, analytics. Each stage is a separate module (see Architecture below).

- **Instruments.** Every leg is a zero-coupon position on the gilt or OIS curve, financed overnight at SONIA, and repriced each day from the curve with `P = exp(-zT)`. A receive-fixed OIS and a financed gilt are the same object on different curves.
- **Sizing.** Each trade carries £10,000 of risk per basis point of its basket yield, with legs weighted to be DV01-neutral. P&L is reported in "bp of risk": pounds divided by 10,000.
- **Timing.** A signal computed on day t's close trades on day t+1's close. A unit test confirms that removing all data after day t leaves every position up to day t unchanged.
- **Costs.** Half the bid-offer is charged on the DV01 traded in each leg: 0.5bp for gilts and 0.25bp for OIS. These are assumptions, not sourced quotes. A round trip costs 1.5bp on a spread trade and 2bp on the butterfly or slope.
- **Attribution.** Daily P&L splits exactly into carry, roll-down and curve change.
- **Scheduled trades.** For events announced in advance, the engine can hold a pre-planned position path through the same accounting and cost code.

### Strategy

The basket yield is compared with its own recent history through a rolling z-score.

- Enter when |z| > 2, against the move: if the yield is unusually high, position for it to fall.
- Exit when the z-score returns inside 0.5.
- Stop out if |z| exceeds 4, or after 60 trading days.
- After a stop, wait for |z| to fall back below 2 before trading again.

Defaults are a 60-day window and the thresholds above, fixed before any results were seen.

![Signal example](report/figures/signal_example.png)

The chart shows the weakness directly. From August 2024 the 10-year spread rose by more than 20bp over six months. The strategy bet on a fall, and the rolling average climbed up to meet the spread rather than the spread coming back down.

## Results

### Gilt vs OIS spread

| Basket | Net P&L (bp) | Gross (bp) | Costs (bp) | Sharpe (net) | Sharpe (gross) | Max drawdown (bp) | Trades | Hit rate | Avg trade (bp) | Avg days held | Time in market |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gilt-OIS 2y | -76.73 | 25.27 | 102.00 | -0.25 | 0.08 | -113.00 | 68 | 46% | -1.13 | 20 | 36% |
| gilt-OIS 5y | -127.03 | -13.03 | 114.00 | -0.56 | -0.06 | -130.95 | 76 | 32% | -1.67 | 17 | 32% |
| gilt-OIS 10y | -107.12 | 17.38 | 124.50 | -0.48 | 0.08 | -110.73 | 83 | 37% | -1.29 | 15 | 31% |

![Spread strategy P&L](report/figures/spread_pnl.png)

Before costs the three trades end near zero. Costs of 102 to 125bp over the sample decide the result.

| Basket | Carry | Roll-down | Curve change | Gross | Costs | Net |
|---|---:|---:|---:|---:|---:|---:|
| gilt-OIS 2y | 9.1 | 10.8 | 5.3 | 25.3 | 102.0 | -76.7 |
| gilt-OIS 5y | 4.4 | -0.2 | -17.3 | -13.0 | 114.0 | -127.0 |
| gilt-OIS 10y | 2.4 | 0.1 | 14.9 | 17.4 | 124.5 | -107.1 |

Carry and roll-down add a little, mainly at 2 years. Costs outweigh every other term.

| Net P&L (bp) by period | gilt-OIS 2y | gilt-OIS 5y | gilt-OIS 10y |
|---|---:|---:|---:|
| 2016-19 pre-COVID | 11.2 | -21.6 | -19.5 |
| 2020-21 COVID and QE | -10.5 | -26.8 | -6.6 |
| 2022 hikes and LDI crisis | 14.0 | 3.1 | -8.0 |
| 2023-26 QT era | -91.5 | -81.7 | -73.0 |

Most of the loss comes in 2023-2026, when the spreads trended upward for three years.

| Basket and exit | Trades | Avg trade (bp) | Total (bp) |
|---|---:|---:|---:|
| gilt-OIS 2y, exit on stop | 3 | -10.09 | -30.28 |
| gilt-OIS 2y, exit on target | 62 | 0.52 | 32.30 |
| gilt-OIS 2y, exit on time | 3 | -26.25 | -78.75 |
| gilt-OIS 5y, exit on stop | 3 | -16.20 | -48.61 |
| gilt-OIS 5y, exit on target | 71 | -0.77 | -54.44 |
| gilt-OIS 5y, exit on time | 2 | -11.99 | -23.98 |
| gilt-OIS 10y, exit on target | 81 | -0.94 | -76.34 |
| gilt-OIS 10y, exit on time | 2 | -15.39 | -30.78 |

Trades that reach their target roughly break even after costs. A handful that end in a stop or time-out lose 10 to 26bp each. This is the usual shape of a mean-reversion strategy applied to a series that sometimes trends.

### Gilt curve trades

| Basket | Net P&L (bp) | Gross (bp) | Costs (bp) | Sharpe (net) | Sharpe (gross) | Max drawdown (bp) | Trades | Hit rate | Avg trade (bp) | Avg days held | Time in market |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gilt 2s5s10s fly | -92.01 | 3.99 | 96.00 | -1.04 | 0.05 | -94.55 | 48 | 19% | -1.92 | 36 | 43% |
| gilt 2s10s slope | -154.72 | -59.72 | 95.00 | -0.44 | -0.17 | -175.15 | 48 | 65% | -3.22 | 36 | 44% |

![Curve strategy P&L](report/figures/curve_pnl.png)

| Basket | Carry | Roll-down | Curve change | Gross | Costs | Net |
|---|---:|---:|---:|---:|---:|---:|
| gilt 2s5s10s fly | 0.3 | -5.5 | 9.2 | 4.0 | 96.0 | -92.0 |
| gilt 2s10s slope | 25.5 | -5.1 | -80.1 | -59.7 | 95.0 | -154.7 |

| Net P&L (bp) by period | gilt 2s5s10s fly | gilt 2s10s slope |
|---|---:|---:|
| 2016-19 pre-COVID | -27.7 | -122.8 |
| 2020-21 COVID and QE | -5.5 | 6.5 |
| 2022 hikes and LDI crisis | -15.9 | 57.7 |
| 2023-26 QT era | -42.9 | -96.2 |

The butterfly has the worst Sharpe of the five. Only 19% of its trades are profitable: a 60-day standard deviation of about 1.6bp is too small to cover a 2bp round-trip cost. The slope loses mainly through curve change, consistent with it following the rate cycle and not reverting over weeks.

## Robustness

### Parameters

![Sensitivity heatmap](report/figures/sensitivity_heatmap.png)

The result is not specific to the default parameters. Losses shrink with longer windows and higher entry thresholds. Those settings also trade less often, so they pay less in costs.

### Train and test

Parameters were chosen by net Sharpe on 2016-2021, then applied unchanged to 2022-2026.

| Basket (best in-sample parameters) | Window | Entry (sd) | Train Sharpe 2016-21 | Test Sharpe 2022-26 | Test net (bp) | Default-params test Sharpe |
|---|---:|---:|---:|---:|---:|---:|
| gilt-OIS 2y | 120 | 2.00 | 0.29 | -0.38 | -63.79 | -0.43 |
| gilt-OIS 5y | 20 | 2.50 | -0.23 | -0.53 | -30.90 | -0.61 |
| gilt-OIS 10y | 250 | 2.50 | 0.33 | -0.01 | -0.64 | -0.69 |
| gilt 2s5s10s fly | 120 | 2.50 | -0.26 | -0.05 | -1.99 | -1.18 |
| gilt 2s10s slope | 120 | 2.50 | 0.13 | 0.59 | 93.73 | -0.21 |

Four of the five lose out of sample. The slope is positive out of sample, but its in-sample Sharpe was only 0.13, and one success among five trades and twelve parameter sets each is what chance alone would produce. It is not evidence of an edge.

### Costs

| Net P&L, bp per year, by cost multiple | 0x | 0.5x | 1x | 2x | 4x |
|---|---:|---:|---:|---:|---:|
| gilt-OIS 2y | 2.3 | -2.4 | -7.1 | -16.5 | -35.2 |
| gilt-OIS 5y | -1.2 | -6.4 | -11.7 | -22.2 | -43.2 |
| gilt-OIS 10y | 1.6 | -4.1 | -9.9 | -21.3 | -44.3 |
| gilt 2s5s10s fly | 0.4 | -4.1 | -8.5 | -17.3 | -35.0 |
| gilt 2s10s slope | -5.5 | -9.9 | -14.2 | -23.0 | -40.5 |

![Cost sensitivity](report/figures/cost_sensitivity.png)

Even at zero cost, no trade earns more than about 2bp of risk a year. The strategies do not fail because the cost assumption is too harsh.

### Execution timing

The last check asks what a careless backtest would have reported. The "same-close" columns let the strategy trade on the close that generated its signal, which is not achievable in practice.

| Basket | Day-to-day autocorrelation | Same-close Sharpe (not tradable) | Same-close net (bp) | Next-day Sharpe | Next-day net (bp) |
|---|---:|---:|---:|---:|---:|
| gilt-OIS 2y | -0.23 | 0.23 | 68.52 | -0.25 | -76.73 |
| gilt-OIS 5y | -0.32 | 0.60 | 136.21 | -0.56 | -127.03 |
| gilt-OIS 10y | -0.37 | 0.86 | 182.96 | -0.48 | -107.12 |
| gilt 2s5s10s fly | 0.25 | -1.24 | -107.05 | -1.04 | -92.01 |
| gilt 2s10s slope | 0.07 | -0.49 | -172.53 | -0.44 | -154.72 |

For the three spreads, same-close execution produces positive Sharpe ratios, up to +0.86 at 10 years. Next-day execution reverses the sign.

The first column explains why. Daily changes in the spreads are negatively autocorrelated (-0.23 to -0.37): a rise one day tends to be partly undone the next. Gilt and OIS zero rates on their own show no such pattern. That is the signature of measurement noise in the difference between two separately fitted curves. A 2-standard-deviation signal is often just one noisy observation, which corrects itself before a trade could be placed. The cause of the noise was not investigated; curve-fitting error and the two markets being sampled at slightly different times are both plausible.

The butterfly shows the opposite: positive autocorrelation (+0.25), so fading its moves loses under either timing.

## Extension 1: a carry filter and a smoothed signal

The base strategy fades any large move, whatever it costs to hold the position and however noisy the observation. Two changes address that. Both were fixed in advance and nothing else was tuned.

- **Smoothed signal.** The z-score is taken on a 5-day average of the basket yield, so one noisy day cannot trigger a trade.
- **Carry filter.** A trade is opened only if its carry plus roll-down is not negative. The engine computes this each day from that day's curves and SONIA.

| Basket and signal | Trades | Signal days skipped | Gross (bp) | Net (bp) | Sharpe 2016-26 | Sharpe 2016-21 | Sharpe 2022-26 |
|---|---:|---:|---:|---:|---:|---:|---:|
| gilt-OIS 2y, base | 68 | 0 | 25.27 | -76.73 | -0.25 | 0.01 | -0.43 |
| gilt-OIS 2y, smoothed | 40 | 0 | 2.47 | -56.78 | -0.18 | 0.14 | -0.37 |
| gilt-OIS 2y, carry filter | 44 | 100 | 95.04 | 29.04 | 0.11 | 0.27 | 0.03 |
| gilt-OIS 2y, smoothed + carry filter | 25 | 116 | 43.22 | 5.72 | 0.02 | 0.26 | -0.11 |
| gilt-OIS 5y, base | 76 | 0 | -13.03 | -127.03 | -0.56 | -0.53 | -0.61 |
| gilt-OIS 5y, smoothed | 40 | 0 | 19.28 | -40.72 | -0.17 | -0.20 | -0.16 |
| gilt-OIS 5y, carry filter | 45 | 132 | 42.68 | -24.82 | -0.13 | 0.37 | -0.43 |
| gilt-OIS 5y, smoothed + carry filter | 24 | 152 | 19.00 | -17.00 | -0.09 | 0.24 | -0.26 |
| gilt-OIS 10y, base | 83 | 0 | 17.38 | -107.12 | -0.48 | -0.26 | -0.69 |
| gilt-OIS 10y, smoothed | 40 | 0 | 63.37 | 3.37 | 0.01 | 0.08 | -0.04 |
| gilt-OIS 10y, carry filter | 41 | 142 | 10.76 | -50.74 | -0.32 | 0.09 | -0.58 |
| gilt-OIS 10y, smoothed + carry filter | 18 | 172 | 25.05 | -1.95 | -0.01 | 0.20 | -0.14 |
| gilt 2s5s10s fly, base | 48 | 0 | 3.99 | -92.01 | -1.04 | -0.94 | -1.18 |
| gilt 2s5s10s fly, smoothed | 41 | 0 | -6.92 | -87.92 | -0.93 | -0.70 | -1.16 |
| gilt 2s5s10s fly, carry filter | 24 | 159 | 21.16 | -26.84 | -0.46 | -0.60 | -0.37 |
| gilt 2s5s10s fly, smoothed + carry filter | 22 | 176 | 12.15 | -31.85 | -0.52 | -0.37 | -0.66 |
| gilt 2s10s slope, base | 48 | 0 | -59.72 | -154.72 | -0.44 | -0.74 | -0.21 |
| gilt 2s10s slope, smoothed | 42 | 0 | 109.00 | 26.00 | 0.07 | -0.26 | 0.36 |
| gilt 2s10s slope, carry filter | 28 | 172 | 66.24 | 11.24 | 0.04 | 0.08 | 0.02 |
| gilt 2s10s slope, smoothed + carry filter | 26 | 191 | 144.49 | 93.49 | 0.34 | 0.03 | 0.57 |

"Signal days skipped" counts days on which the z-score called for a trade and the carry filter refused it.

- **Every variant beats the base strategy on net P&L**, in all five baskets.
- **Much of the gain comes from trading less.** Trade counts fall, by about half for the three spreads, and costs fall with them.
- **No variant is convincing.** The best full-sample net Sharpe is +0.34 (slope, both changes). Only 3 of the 15 variants are positive in both 2016-2021 and 2022-2026, and with 15 attempts a few small positives are expected by chance.

The carry filter is the more interesting of the two. It is an economic rule, not a statistical one, and it turns the 2-year spread from the base strategy's -77bp to +29bp. But a Sharpe of 0.11 is not a result to trade on.

## Extension 2: supply events

The research on this spread points to supply as a driver. That suggests a different kind of test: not "is the spread far from its average?" but "is a large, known flow about to hit this part of the curve?".

### Events

The Bank of England publishes the result of every gilt operation it conducts, bond by bond. Two sets fall in the sample:

- **QT sales** from November 2022: the Bank sells gilts it holds. This is supply.
- **QE purchases** from 2016 to 2021: the Bank buys gilts. This is demand.

Operation dates and maturity sectors are announced in advance. One event is one operation in one sector on one date. The spread is measured at the average maturity of the bonds actually traded, rounded to the nearest half year.

| Operation and sector | Events | First | Last | Avg maturity (years) | Avg size (£m) |
|---|---:|---:|---:|---:|---:|
| QE purchases, short | 176 | Jan 2016 | Dec 2021 | 5.0 | 1273.7 |
| QE purchases, medium | 222 | Jan 2016 | Dec 2021 | 12.1 | 1109.4 |
| QE purchases, long | 172 | Jan 2016 | Dec 2021 | 32.9 | 1182.7 |
| QT sales, short | 46 | Nov 2022 | Sep 2026 | 4.1 | 751.8 |
| QT sales, medium | 44 | Nov 2022 | Aug 2026 | 11.6 | 723.0 |
| QT sales, long | 30 | Jan 2023 | Apr 2026 | 33.7 | 664.6 |

The hypothesis is the "concession" pattern that traders describe around government bond auctions: the maturities about to be sold cheapen beforehand, as dealers make room, and recover afterwards. Purchases should do the opposite.

### What the spread does

![Event paths](report/figures/event_paths.png)

| Operation and sector | Events | 3 days before (bp) | t | Operation day (bp) | t  | 3 days from close before (bp) | t   |
|---|---:|---:|---:|---:|---:|---:|---:|
| QT sales, all | 120 | 0.76 | 2.89 | -0.19 | -0.85 | -0.36 | -1.19 |
| QT sales, short | 46 | 1.44 | 3.29 | -0.42 | -0.99 | -1.04 | -1.86 |
| QT sales, medium | 44 | 0.25 | 0.57 | -0.42 | -1.14 | 0.25 | 0.58 |
| QT sales, long | 30 | 0.47 | 1.02 | 0.48 | 1.41 | -0.20 | -0.39 |
| QE purchases, all | 570 | -0.12 | -0.79 | -0.27 | -2.37 | -0.15 | -1.05 |
| QE purchases, short | 176 | -0.33 | -1.33 | -0.19 | -1.18 | -0.23 | -0.99 |
| QE purchases, medium | 222 | 0.15 | 0.71 | -0.16 | -0.92 | 0.05 | 0.22 |
| QE purchases, long | 172 | -0.27 | -0.77 | -0.48 | -1.95 | -0.32 | -1.03 |

Positive numbers mean gilts cheapen against OIS. The t-statistics in this table treat every operation as independent, which overstates their strength, because operations in the same week share market moves.

For reference, a typical three-day change in the 10-year spread:

| 10y spread, 3-day change | Mean (bp) | Std dev (bp) |
|---|---:|---:|
| All days in the QT sales period | 0.17 | 2.85 |
| All days in the QE purchases period | -0.06 | 2.35 |

- **QT sales: gilts cheapen beforehand.** The spread widens 0.76bp in the three days before a sale, against a 0.17bp drift for any three days in the period. The effect is largest in the short sector (1.44bp).
- **After a sale the widening pauses but does not clearly reverse.** From the close before the sale, the spread falls 0.36bp over three days, which is not distinguishable from zero.
- **QE purchases: almost nothing.** Gilts richen by 0.27bp on the day of a purchase, and the surrounding days are flat.

### Trading it

Each event is traded through the engine, with costs, at £10,000 per bp:

- **Pre:** held for the three days up to the close before the operation. Short the gilt against OIS before a sale; long before a purchase.
- **Post:** the opposite position, from the close before the operation for three days.

| Operation, period and trade | Events | Gross per trade (bp) | Net per trade (bp) | Hit rate | Net total (bp) | Sharpe (net) | t-stat (net, daily) | t-stat (gross, daily) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| QT sales, all, pre (short gilt vs OIS) | 120 | 0.72 | -0.78 | 60% | -93.78 | -0.85 | -1.67 | 1.54 |
| QT sales, all, post (long gilt vs OIS) | 120 | 0.44 | -1.06 | 55% | -127.38 | -1.38 | -2.73 | 1.15 |
| QT sales, Nov 2022-Jun 2024, pre (short gilt vs OIS) | 78 | 0.76 | -0.74 | 60% | -57.42 | -0.91 | -1.17 | 1.22 |
| QT sales, Nov 2022-Jun 2024, post (long gilt vs OIS) | 78 | 0.39 | -1.11 | 51% | -86.44 | -1.71 | -2.20 | 0.79 |
| QT sales, Jul 2024-2026, pre (short gilt vs OIS) | 42 | 0.63 | -0.87 | 60% | -36.35 | -0.88 | -1.32 | 0.97 |
| QT sales, Jul 2024-2026, post (long gilt vs OIS) | 42 | 0.53 | -0.97 | 62% | -40.94 | -1.08 | -1.62 | 0.90 |
| QE purchases, all, pre (long gilt vs OIS) | 570 | 0.19 | -1.31 | 53% | -748.20 | -1.05 | -2.57 | 0.37 |
| QE purchases, all, post (short gilt vs OIS) | 570 | -0.20 | -1.70 | 46% | -966.80 | -2.25 | -5.48 | -0.65 |
| QE purchases, 2016-19, pre (long gilt vs OIS) | 191 | -0.04 | -1.54 | 52% | -293.96 | -2.00 | -3.86 | -0.10 |
| QE purchases, 2016-19, post (short gilt vs OIS) | 191 | -0.40 | -1.90 | 43% | -362.80 | -2.32 | -4.47 | -0.97 |
| QE purchases, 2020-21, pre (long gilt vs OIS) | 379 | 0.30 | -1.20 | 54% | -454.24 | -1.20 | -1.61 | 0.41 |
| QE purchases, 2020-21, post (short gilt vs OIS) | 379 | -0.09 | -1.59 | 47% | -604.00 | -2.89 | -3.87 | -0.23 |

The daily t-statistics are computed on the daily P&L of all event trades together, so operations in the same week are not counted as independent.

- **Before costs, both QT trades make money**, in both halves of the QT period: +0.72bp and +0.44bp per trade.
- **After a 1.5bp round-trip cost, both lose.**
- **The evidence is suggestive, not conclusive.** The daily t-statistics on gross P&L are 1.54 and 1.15, below the usual threshold of 2.
- **The QE trades show no pattern** before costs.

The direction of the QT result matches the supply story, and the test used one pre-chosen holding period and no fitted parameters. Its size is the point: under 1bp. A dealer who earns the bid-offer instead of paying it might capture this; a strategy that crosses the spread cannot.

## Extension 3: a Kalman filter for the average

The base strategy compares the spread with its 60-day average. A Kalman filter is another way to estimate that average. It assumes the observed spread is a hidden level that wanders, plus noise that lasts one day. Each day it moves its estimate of the level by a fraction of that day's surprise. The fraction is called the gain. Near 0, the filter treats moves as noise and the level barely changes. Near 1, it treats them as real and the level follows the data.

Two versions were run, both fixed before any P&L was looked at. The signal in each is the day's surprise divided by its root-mean-square size over the last 60 days. Entry, exit, stop, costs and the one-day trading lag are unchanged.

- **Fitted.** The gain follows from the variance of the level and the variance of the noise, both estimated by maximum likelihood on 2016-2021 only.
- **Slow.** The gain is set to 2/61, which gives the filter the same memory as a 60-day average.

| Basket | Level-to-noise ratio q | Gain | Noise s.d. (bp) | Daily change autocorrelation |
|---|---:|---:|---:|---:|
| gilt-OIS 2y | 3.55 | 0.81 | 0.73 | -0.17 |
| gilt-OIS 5y | 1.78 | 0.71 | 0.84 | -0.24 |
| gilt-OIS 10y | 0.71 | 0.56 | 1.16 | -0.34 |
| gilt 2s5s10s fly | 1000.00 | 1.00 | 0.02 | 0.23 |
| gilt 2s10s slope | 1000.00 | 1.00 | 0.08 | 0.08 |

**The fitted filter finds no slow average.** For the three spreads it puts 56% to 81% of each day's surprise into the level. It estimates the noise at 0.7 to 1.2bp, less than the 1.5bp cost of a round trip. For the butterfly and the slope the estimate stopped at the top of the search range: the filter finds no noise, and its level is yesterday's value.

![Kalman levels](report/figures/kalman_levels.png)

| Basket and average | Gain | Trades | Avg days held | Gross (bp) | Costs (bp) | Net (bp) | Sharpe 2016-26 | Sharpe 2016-21 | Sharpe 2022-26 | Sharpe if traded same close |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gilt-OIS 2y, 60-day average (base) | n/a | 68 | 20 | 25.27 | 102.00 | -76.73 | -0.25 | 0.01 | -0.43 | 0.23 |
| gilt-OIS 2y, Kalman, fitted | 0.81 | 103 | 2 | 51.69 | 154.50 | -102.81 | -0.78 | -1.36 | -0.45 | 0.16 |
| gilt-OIS 2y, Kalman, slow | 0.03 | 46 | 16 | 45.80 | 69.00 | -23.20 | -0.10 | -0.13 | -0.09 | 0.35 |
| gilt-OIS 5y, 60-day average (base) | n/a | 76 | 17 | -13.03 | 114.00 | -127.03 | -0.56 | -0.53 | -0.61 | 0.60 |
| gilt-OIS 5y, Kalman, fitted | 0.71 | 115 | 2 | 1.86 | 172.50 | -170.64 | -1.71 | -2.35 | -1.22 | 0.54 |
| gilt-OIS 5y, Kalman, slow | 0.03 | 53 | 15 | -37.80 | 79.50 | -117.30 | -0.65 | -0.62 | -0.71 | 0.58 |
| gilt-OIS 10y, 60-day average (base) | n/a | 83 | 15 | 17.38 | 124.50 | -107.12 | -0.48 | -0.26 | -0.69 | 0.86 |
| gilt-OIS 10y, Kalman, fitted | 0.56 | 124 | 2 | 13.28 | 186.00 | -172.72 | -1.42 | -1.86 | -1.21 | 1.25 |
| gilt-OIS 10y, Kalman, slow | 0.03 | 56 | 12 | 55.92 | 84.00 | -28.08 | -0.16 | 0.04 | -0.36 | 0.93 |
| gilt 2s5s10s fly, 60-day average (base) | n/a | 48 | 36 | 3.99 | 96.00 | -92.01 | -1.04 | -0.94 | -1.18 | -1.24 |
| gilt 2s5s10s fly, Kalman, fitted | 1.00 | 127 | 3 | 22.39 | 254.00 | -231.61 | -3.83 | -4.03 | -3.64 | -4.46 |
| gilt 2s5s10s fly, Kalman, slow | 0.03 | 31 | 30 | 36.64 | 61.00 | -24.36 | -0.37 | -0.67 | -0.16 | -0.66 |
| gilt 2s10s slope, 60-day average (base) | n/a | 48 | 36 | -59.72 | 95.00 | -154.72 | -0.44 | -0.74 | -0.21 | -0.49 |
| gilt 2s10s slope, Kalman, fitted | 1.00 | 110 | 2 | 3.99 | 220.00 | -216.01 | -1.21 | -1.49 | -0.90 | -1.75 |
| gilt 2s10s slope, Kalman, slow | 0.03 | 32 | 31 | 28.81 | 63.00 | -34.19 | -0.12 | -0.31 | 0.02 | -0.13 |

- **The fitted filter is worse than the base strategy in all five baskets.** Its signal is close to "fade yesterday's move", so trades last about two days and there are 103 to 127 of them. Costs of 155 to 254bp swamp a gross profit of 2 to 52bp.
- **The slow filter loses less than the base strategy in all five, and still loses in every one** (net -23 to -117bp). It trades less, 31 to 56 trades against 48 to 83, and its gross P&L is higher in four of the five.
- **No Kalman variant has a positive net Sharpe**, over the full sample or in both halves.
- **A slow filter is a choice, not a finding.** Setting the gain by hand is the same decision as choosing the window length, which the parameter grid already covered. The filter with a fixed gain is an exponentially weighted average.

The filter does give a model for the execution-timing result. It describes each spread as a level that moves like a random walk plus about 1bp of noise that lasts a day. Under that description the only predictable move is the noise reversing the next day, and a trade placed the next day is too late for it. For the 10-year spread the fitted filter's same-close Sharpe is 1.25, against 0.86 for the 60-day average: it isolates the noise better, and the noise is not tradable.

## Extension 4: intraday, with futures

Everything above uses one fitted curve per day. This extension uses quotes that could have been traded on: the best bid and offer each minute, January 2019 to November 2026, for two ICE futures (data from Databento).

- **Long Gilt future.** Its price follows gilts of roughly ten years' maturity. The contract with the most volume the day before is used.
- **Three Month SONIA futures.** Each one settles on average SONIA over a future quarter, so its price is the market's forecast of Bank Rate for that quarter. The strategy uses a basket of the four quarterly contracts starting one to two years ahead.

This is not the gilt-OIS spread at one maturity. Futures do not offer that: short and medium gilt futures barely trade. It is a ten-year gilt position hedged with one-to-two-year SONIA, held for hours.

### Rules

All fixed before any P&L was computed, and not changed afterwards.

- **Hedge.** Each morning, regress 15-minute moves in the gilt future on moves in the SONIA basket over the previous 60 days. The slope is the hedge ratio. Its yearly average ranges from 5.6 to 10.9 gilt points per SONIA point.
- **Signal.** From 08:30, track the gap between the gilt future's move and the hedge's move, divided by its usual size for that time of day. Open a position against the gap beyond 2, close inside 0.5, stop beyond 4.
- **Hours.** New positions from 09:00 to 16:30. Everything is closed from 17:30, so nothing is held overnight.
- **Timing.** A decision on one minute's quotes trades on the next minute's quotes.
- **Costs.** Buy at the offer and sell at the bid, on both legs, using the quotes in the data.
- **Split.** 2019-2022 is the build period. 2023-2026 was held back and run once.

P&L is in ticks of the gilt future per contract hedged. One tick is 0.01 price points, 10 pounds on one contract, and roughly 0.1bp of ten-year yield.

### Results

| Period | Days | Trades | Gross (ticks) | Costs (ticks) | Net (ticks) | Sharpe (gross) | Sharpe (net) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Build, 2019-2022 | 933 | 292 | 1773.92 | 3972.00 | -2198.08 | 1.64 | -1.42 |
| Hold-out, 2023-2026 | 986 | 247 | 350.14 | 1236.14 | -886.00 | 0.58 | -1.43 |
| Whole sample | 1919 | 539 | 2124.06 | 5208.14 | -3084.08 | 1.20 | -1.30 |

| Period (ticks per trade) | Hit rate | Avg gross per trade | Avg cost per trade | Avg net per trade | Avg minutes held |
|---|---:|---:|---:|---:|---:|
| Build, 2019-2022 | 45% | 6.08 | 13.60 | -7.53 | 182 |
| Hold-out, 2023-2026 | 55% | 1.42 | 5.00 | -3.59 | 190 |
| Whole sample | 50% | 3.94 | 9.66 | -5.72 | 186 |

![Intraday P&L](report/figures/intraday_pnl.png)

- **Before costs the strategy makes money in both periods**, with a gross Sharpe of 1.64 in the build period and 0.58 in the hold-out.
- **After costs it loses in both**, with a net Sharpe of -1.42 and -1.43. Net P&L is negative in seven of the eight years.
- **The edge before costs is much weaker out of sample.** It is 1.4 ticks per trade in the hold-out against 6.1 in the build period, and the hold-out figure is not statistically distinguishable from zero (t-statistic 1.18). Of the build period's gross profit, 59% came in 2022.
- **A round trip costs about 5 ticks in the hold-out.** That is more than three times the 1.4 ticks earned.

| Year | Trades | Gross (ticks) | Costs (ticks) | Net (ticks) | Sharpe (net) | Avg cost per trade | Hedge ratio |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2019 | 46 | 294.68 | 1597.98 | -1303.30 | -2.37 | 34.74 | 8.27 |
| 2020 | 69 | 291.57 | 1135.58 | -844.01 | -3.57 | 16.46 | 7.78 |
| 2021 | 72 | 146.41 | 645.77 | -499.36 | -2.17 | 8.97 | 10.86 |
| 2022 | 105 | 1041.27 | 592.67 | 448.60 | 1.27 | 5.64 | 5.55 |
| 2023 | 65 | -44.90 | 344.00 | -388.90 | -1.67 | 5.29 | 5.83 |
| 2024 | 70 | 175.26 | 342.04 | -166.78 | -1.49 | 4.89 | 6.49 |
| 2025 | 57 | -4.32 | 299.14 | -303.46 | -2.34 | 5.25 | 6.99 |
| 2026 | 55 | 224.11 | 250.97 | -26.86 | -0.24 | 4.56 | 6.03 |

**The SONIA leg is most of the cost.** A SONIA future's tick is 0.5bp, about five times the gilt future's in yield terms, and in 2023-2026 the hedge needs about 6.3 SONIA points per gilt point. With both markets quoted one tick wide, a round trip costs 1 tick on the gilt leg and about 3.2 on the SONIA leg. In 2019 and 2020 SONIA futures were new and thinly quoted, and the average round trip cost 35 and 16 ticks.

| Exit | Trades | Avg gross (ticks) | Avg net (ticks) |
|---|---:|---:|---:|
| end of day | 181 | -9.58 | -16.49 |
| stop | 41 | -36.46 | -60.02 |
| target | 317 | 16.89 | 7.45 |

The gaps do close. 59% of trades reach their target, and those earn 16.9 ticks before costs. The trades still open at 17:30, a third of the total, and the stops give back about 60% of that.

### Checks

| Variant | Days | Trades | Gross (ticks) | Costs (ticks) | Net (ticks) | Sharpe (gross) | Sharpe (net) |
|---|---:|---:|---:|---:|---:|---:|---:|
| As run | 1919 | 539 | 2124.06 | 5208.14 | -3084.08 | 1.20 | -1.30 |
| Excluding flagged days | 1768 | 509 | 1837.59 | 5007.24 | -3169.65 | 1.11 | -1.41 |
| Same-minute fills (not achievable) | 1919 | 539 | 2612.93 | 5281.00 | -2668.07 | 1.45 | -1.20 |

- **The result is not a timing artefact.** Filling on the same minute as the signal lifts the gross Sharpe from 1.20 to 1.45. On the daily fitted curves the same change turned a loss into a Sharpe of 0.86. Here most of the edge before costs survives a one-minute delay.
- **Days that Databento flags as degraded do not drive it.** Dropping them leaves the net Sharpe at -1.41.

This is the supply-event result again at a different frequency. The mispricing is there and it corrects, by less than the bid-offer. Someone who earns the spread by resting orders in the book faces different arithmetic; this backtest crosses the spread on every trade and cannot test that.

## Extension 5: Bank of England decision days

The Monetary Policy Committee announces Bank Rate at 12:00 London time, about eight times a year. The same minute data shows what the two futures do around it. The windows and the trade below were fixed before any result was computed.

There were 65 decisions between January 2019 and November 2026. The two emergency cuts of March 2020 are left out because they were not noon announcements, leaving 63. Four of those lack complete quotes at the minutes needed, all in the thinly quoted early SONIA data, so most tables use 59. The comparison is every other trading day.

| Outcome | Decisions |
|---|---:|
| hike | 15 |
| hold | 42 |
| cut | 6 |

### How big is the move?

| Window (average absolute move) | Decision days | Other days | Ratio |
|---|---:|---:|---:|
| Morning, 08:30-11:59, SONIA basket (bp) | 2.09 | 2.08 | 1.00 |
| Morning, 08:30-11:59, Gilt future (ticks) | 21.22 | 19.96 | 1.06 |
| Announcement, 11:59-12:10, SONIA basket (bp) | 3.96 | 0.45 | 8.89 |
| Announcement, 11:59-12:10, Gilt future (ticks) | 24.82 | 4.50 | 5.52 |
| Afternoon, 12:10-17:00, SONIA basket (bp) | 3.65 | 2.89 | 1.26 |
| Afternoon, 12:10-17:00, Gilt future (ticks) | 34.21 | 28.09 | 1.22 |

![SONIA move around the announcement](report/figures/mpc_paths.png)

- **In the ten minutes around noon the SONIA basket moves 4.0bp on average**, against 0.45bp in the same ten minutes on other days: nine times as much. The gilt future moves 25 ticks against 4.5.
- **The morning before is no different from any other morning** (ratios of 1.00 and 1.06). There is no sign of the market moving early.
- **The afternoon is a little more active than usual**, by about a quarter. On the quarterly Report days the press conference follows the announcement.

### Which way?

| Outcome | Decisions | SONIA, avg absolute (bp) | SONIA, avg signed (bp) | Gilt, avg absolute (ticks) | Rates rose |
|---|---:|---:|---:|---:|---:|
| hike | 15 | 5.78 | -2.64 | 39.27 | 27% |
| hold | 38 | 3.13 | -0.70 | 19.28 | 39% |
| cut | 6 | 4.66 | 1.97 | 23.83 | 67% |

**A hike did not mean market rates rose.** After the 15 hikes, the SONIA basket rate fell by 2.6bp on average and rose only 27% of the time. After the 6 cuts it rose in 4. The market moves on the decision compared with what was already priced, and on the vote and the wording, not on the direction of the change. The pattern is not statistically significant (t-statistic -1.37 for hikes), so it describes this period and is not a rule. Holds move the market too, by 3.1bp on average.

### How much reaches gilts?

| Window | Days | Gilt ticks per bp of SONIA | t-stat | Correlation |
|---|---:|---:|---:|---:|
| Decision days, 11:59-12:10 | 59 | 5.32 | 12.62 | 0.86 |
| Other days, 11:59-12:10 | 1915 | 6.32 | 42.52 | 0.70 |

At the announcement the gilt future moves 5.3 ticks for each basis point of SONIA, against 6.3 in the same ten minutes on other days, and the correlation is higher (0.86 against 0.70). The two markets move together more tightly on the news, and slightly less of each basis point reaches the ten-year point. That is consistent with policy news mattering most for the next couple of years.

### What happens to trading costs?

| Time (average quoted bid-offer) | SONIA basket (bp), decision days | Gilt future (ticks), decision days | SONIA basket (bp), other days | Gilt future (ticks), other days |
|---|---:|---:|---:|---:|
| 11:30 | 0.77 | 1.13 | 0.77 | 1.09 |
| 11:59 | 1.39 | 1.49 | 0.79 | 1.09 |
| 12:01 | 1.93 | 1.84 | 0.78 | 1.09 |
| 12:05 | 1.17 | 1.28 | 0.78 | 1.09 |
| 12:10 | 0.90 | 1.19 | 0.78 | 1.10 |
| 12:30 | 0.90 | 1.27 | 0.81 | 1.13 |

The SONIA basket's bid-offer goes from its usual 0.8bp to 1.4bp a minute before the announcement and 1.9bp a minute after, and is back near normal by 12:10. The gilt future's goes from 1.1 ticks to 1.8. Market-makers widen their quotes ahead of the news and narrow them again within ten minutes.

### Does the first move continue or reverse?

| Later move regressed on first move | Days | Slope | t-stat | Correlation |
|---|---:|---:|---:|---:|
| SONIA basket (bp), decision days, 2019-2022 | 28 | 0.01 | 0.06 | 0.01 |
| SONIA basket (bp), decision days, 2023-2026 | 31 | -0.14 | -0.64 | -0.12 |
| SONIA basket (bp), decision days, All | 59 | -0.08 | -0.66 | -0.09 |
| SONIA basket (bp), other days, All | 1896 | -0.04 | -0.31 | -0.01 |
| Gilt future (ticks), decision days, 2019-2022 | 28 | -0.03 | -0.13 | -0.03 |
| Gilt future (ticks), decision days, 2023-2026 | 31 | -0.19 | -0.67 | -0.12 |
| Gilt future (ticks), decision days, All | 59 | -0.09 | -0.49 | -0.06 |
| Gilt future (ticks), other days, All | 1896 | 0.25 | 1.83 | 0.04 |

![First move against later move](report/figures/mpc_scatter.png)

Neither. The move from 12:10 to 17:00 is unrelated to the move from 11:59 to 12:10: every slope on decision days is close to zero, with no t-statistic above 0.7 in size.

### Trading it

One trade, chosen in advance: at 12:10, take a position in the direction of the first move, fill at the 12:11 quotes, and close at 17:01. Every scheduled decision is traded, so there is no threshold to tune.

| Follow the first move | Trades | Avg gross | Avg cost | t-stat (gross) | Avg net | t-stat (net) | Hit rate | Avg gross, same-minute fill |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| SONIA basket (bp), 2019-2022 | 26 | -1.23 | 1.09 | -1.69 | -2.32 | -3.15 | 23% | -1.48 |
| SONIA basket (bp), 2023-2026 | 30 | -0.24 | 0.60 | -0.22 | -0.85 | -0.76 | 40% | -0.24 |
| SONIA basket (bp), All | 56 | -0.70 | 0.83 | -1.03 | -1.53 | -2.23 | 32% | -0.81 |
| Gilt future (ticks), 2019-2022 | 27 | 3.07 | 1.19 | 0.35 | 1.89 | 0.22 | 44% | 3.04 |
| Gilt future (ticks), 2023-2026 | 31 | -3.13 | 1.23 | -0.36 | -4.35 | -0.50 | 32% | -4.58 |
| Gilt future (ticks), All | 58 | -0.24 | 1.21 | -0.04 | -1.45 | -0.24 | 38% | -1.03 |

- **Following the first move loses in both markets** over the whole sample.
- **In SONIA the loss after costs is statistically clear** (-1.53bp per trade, t-statistic -2.23), but more than half of it is cost: 0.83bp per round trip. Before costs the loss is 0.70bp with a t-statistic of -1.03.
- **There is a hint of reversal in SONIA in 2019-2022** (-1.23bp before costs, t-statistic -1.69) that is absent in 2023-2026 (-0.24bp). Fading the move would have earned 0.70bp before costs over the whole sample, less than the 0.83bp it costs.
- **In the gilt future the sign flips between the two periods**, +3.1 ticks then -3.1, with t-statistics below 0.4.

The market absorbs a decision in about ten minutes. What can be measured is the size of the reaction, the brief jump in trading costs and the pass-through to gilts. What cannot be found is a way to trade the aftermath.

## Conclusions

1. **Simple z-score mean reversion on these spreads is not profitable** over 2016-2026, before or after costs, across parameters and sub-periods.
2. **The spreads behave as slow-moving regimes with noise on top**, not as a series oscillating around a stable mean. This fits the research view that the gilt-OIS spread is set by gilt supply, QE and QT, dealer balance-sheet costs and pension demand, which change slowly and persistently.
3. **Execution timing can create a strategy that does not exist.** One day of lag removed a Sharpe ratio of +0.86.
4. **Requiring non-negative carry helps**, and is the one change that rests on an economic reason, though it is not enough to make a strategy. The slow Kalman filter helps by a similar amount: it does better than the carry filter in two baskets and worse in three.
5. **Known supply moves the spread in the expected direction**, but by less than 1bp around a QT sale. The effect is visible to a market-maker and too small for a price-taker.
6. **A Kalman filter confirms the picture rather than changing it.** Its fitted level tracks the spread closely, which says there is no stable average underneath, only a wandering level and one-day noise.
7. **With tradable intraday quotes there is an edge before costs, and the cost is larger.** Gaps between the gilt future and SONIA futures tend to close within the day, though the effect is weak in 2023-2026. Crossing the quoted spread costs more than three times what the trade earns in 2023-2026.
8. **Rate decisions are priced within about ten minutes.** The reaction is nine times a normal ten minutes in SONIA futures, costs jump briefly, and the first move does not predict the rest of the day.

## Limitations

- **Fitted curves, not tradable prices.** The Bank of England curves are spline estimates. Real trades use specific gilts and par swaps.
- **Zero-coupon proxy.** The spread between zero rates approximates, but is not, the traded asset swap spread.
- **Financing.** Gilts are financed at SONIA because no free daily repo data exists. Repo rates for scarce gilts can differ materially, especially at the short end in 2022.
- **Costs are assumed**, and held constant. Bid-offer widened sharply in episodes such as September 2022.
- **Multiple testing.** Sixty parameter combinations, fifteen signal variants and ten Kalman variants were examined. No correction such as the deflated Sharpe ratio was applied, because no result was strong enough to need deflating.
- **Long-sector events are measured at 25 years**, where the OIS curve ends, although the bonds traded average about 33 years.
- **Government auctions are missing.** The Debt Management Office sells far more gilts than the Bank does, but its results pages block automated downloads, so only the Bank's operations are covered.
- **Event trades are not netted.** Overlapping events at the same maturity each pay their own costs, which slightly overstates total cost.
- **The intraday hedge is statistical.** A ten-year gilt future against one-to-two-year SONIA futures still carries curve risk. The gross P&L includes it.
- **Intraday fills are simplified.** Trades fill in full at the best quote of the next minute, in fractional contracts. Quotes unchanged for up to 10 minutes are carried forward. Size at the best quote and queue position are ignored.
- **The decision-day sample is small.** There are 59 usable decisions, and each window is one pre-chosen choice. Market expectations before each decision were not measured directly; the first move stands in for the surprise.
- **No capital or margin model.** Results are in basis points of risk, not return on capital.

## What I would do next

- Measure each decision's surprise properly, from the SONIA future covering the meeting date, and relate the reaction to the vote split.
- Test resting orders instead of crossing the spread in the intraday strategy. That needs full order-book data to model the queue.
- Rebuild the spread from actual gilt prices and swap quotes taken at the same time of day, to remove the fitting noise.
- Add Debt Management Office auctions to the event study. They are larger and more frequent than QT sales, so the test would have more power.
- Replace the rolling mean with a fair-value model that uses the drivers the research identifies: gilt issuance, QT sales and the level of rates.
- Test whether the slow drift is itself tradable as a carry or trend position, with the same out-of-sample discipline.

## Sources

- Bank of England, yield curve data and methodology: <https://www.bankofengland.co.uk/statistics/yield-curves>
- Bank of England, results of gilt sale and purchase operations: <https://www.bankofengland.co.uk/markets/bank-of-england-market-operations-guide/results-and-usage-data>
- Bank of England (2022), "The local supply channel of QE": <https://www.bankofengland.co.uk/working-paper/2022/the-local-supply-channel-of-qe-evidence-from-the-bank-of-englands-gilt-purchases>
- Bank Underground (2024), "Sharing interest rate risk: who is trading and what affects the costs?": <https://bankunderground.co.uk/2024/10/03/sharing-interest-rate-risk-who-is-trading-and-what-affects-the-costs/>
- BIS Quarterly Review (December 2024), on negative swap spreads: <https://www.bis.org/publ/qtrpdf/r_qt2412y.htm>
- Klingler and Sundaresan, "An explanation of negative swap spreads", BIS Working Paper 705: <https://www.bis.org/publ/work705.htm>
- Jermann, "Negative swap spreads and limited arbitrage": <https://nber.org/papers/w25422>
- Pinter (2023), "An anatomy of the 2022 gilt market crisis", Bank of England working paper: <https://www.bankofengland.co.uk/working-paper/2023/an-anatomy-of-the-2022-gilt-market-crisis>
- Bailey and López de Prado, "The deflated Sharpe ratio": <https://papers.ssrn.com/abstract=2460551>
- QuantStart, "Event-driven backtesting with Python": <https://www.quantstart.com/articles/Event-Driven-Backtesting-with-Python-Part-I>
- QuantConnect LEAN algorithm framework: <https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/overview>

## Run it

New to rates? Start with [docs/concepts.md](docs/concepts.md).

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python scripts/01_download_data.py     # about 53 MB from bankofengland.co.uk
.venv/bin/python scripts/02_explore_spreads.py
.venv/bin/python scripts/run_gilt_ois_mr.py
.venv/bin/python scripts/run_curve_trades.py
.venv/bin/python scripts/run_sensitivity.py
.venv/bin/python scripts/run_signal_variants.py
.venv/bin/python scripts/run_supply_events.py
.venv/bin/python scripts/run_kalman.py
.venv/bin/python -m pytest
```

### Intraday futures data (optional, paid)

The intraday work uses one-minute quotes for ICE Long Gilt and Three Month SONIA futures from Databento. This needs a Databento account and costs about $76 for 2019 to 2026.

```bash
.venv/bin/pip install -e ".[intraday]"
.venv/bin/python scripts/03_quote_intraday.py                         # prints the price, buys nothing
.venv/bin/python scripts/04_download_intraday.py --confirm --max-usd 80   # buys and downloads
.venv/bin/python scripts/05_build_intraday.py                         # cleans into minute tables
.venv/bin/python scripts/run_intraday_rv.py                           # the intraday strategy
.venv/bin/python scripts/run_mpc_events.py                            # Bank of England decision days
```

Put the API key in a file named `.env` as `DATABENTO_API_KEY=...`; it is git-ignored. The download script records each purchase before doing anything else, so running it again resumes the download and never buys twice.

Figures and tables are written to `report/figures/` and `report/tables/`.

## Architecture

The engine follows the pipeline that industry backtesters share (QuantConnect LEAN, QSTrader, NautilusTrader): each stage has one job and can be swapped without touching the others.

```
market data ──> signal ──> strategy ──> execution ──> accounting ──> analytics
 loaders.py    signals.py  strategy.py  execution.py   engine.py    analytics.py
 curves.py                 portfolio.py                instruments.py  plots.py
```

| Module | Responsibility |
|---|---|
| `data/download.py`, `data/loaders.py` | Fetch the Bank of England workbooks; parse them into date × maturity tables |
| `data/intraday.py`, `data/minutes.py` | Request futures quotes from Databento; clean them into one row per contract per minute |
| `curves.py` | A zero curve on one date: interpolate a rate, compute a discount factor |
| `instruments.py` | A financed zero-coupon position; one-day P&L split into carry, roll-down and curve change |
| `portfolio.py` | A trade is a DV01-weighted basket of legs; converts risk per bp into leg sizes |
| `signals.py` | Rolling z-score, half-life and a Kalman local-level filter, using only past data |
| `strategy.py` | Entry, exit, stop and time-out rules as a small state machine |
| `execution.py` | Bid-offer costs in basis points of DV01 traded |
| `engine.py` | The daily loop: account, execute yesterday's decision, decide for tomorrow. Also runs pre-planned position paths |
| `events.py` | Bank of England gilt sales and purchases as dated events; spread paths and trades around them |
| `analytics.py`, `plots.py` | Sharpe, drawdown, trade statistics, regime tables, charts |
| `intraday.py` | The intraday engine: hedge ratio from earlier days, minute-by-minute rules, fills at the quoted bid and offer |
| `mpc.py` | Decision dates from the Bank's voting history; moves, spreads and a follow-the-move trade over fixed clock windows |
| `experiments.py` | Baskets and parameters shared by the scripts |

Design choices:

- **Hybrid of vectorised and event-driven.** Signals are computed as array operations. Positions and P&L go through an explicit daily loop, which keeps path-dependent rules (stops, time-outs) simple and puts the timing rule in one place.
- **One instrument type.** A gilt financed overnight and a receive-fixed OIS are both a zero-coupon bond on its own curve financed at SONIA, so one class prices every leg.
- **Every strategy is a basket.** The engine sees weights and legs. It does not know whether it is running a spread, a butterfly or a slope.
- **No look-ahead by construction.** A decision on day t trades on day t+1. A test checks that deleting all later data leaves earlier positions unchanged.

## Tests

`pytest` covers pricing and DV01 against bump-and-reprice, P&L attribution summing to full repricing, DV01-neutrality, cost arithmetic, the strategy state machine and carry filter, the one-day trading lag, the no-look-ahead property, scheduled trades, the Kalman filter (no look-ahead, settled gain, parameter recovery on simulated data), the intraday engine (hedge ratio from earlier days only, costs equal to the quoted spread, one-minute lag, nothing held overnight, no look-ahead), contract selection, the decision-day tools (units and signs, no filling from later quotes, fills after the signal), and the workbook and event parsers.

## Data files

Data is downloaded from the Bank of England by `scripts/01_download_data.py` and is not stored in this repository. The intraday futures quotes come from Databento and are not stored here either.

# Concepts used in this project

A short primer for someone who knows Python and statistics but is new to rates. Each section says where the idea appears in the code.

## Yields, zero rates and discount factors

A bond is a promise of future cash. Its **yield** is the single interest rate that makes the value of those promises equal to today's price. Price and yield move in opposite directions: if the market demands a higher yield, the same future cash is worth less today.

A **zero-coupon bond** pays once, at maturity. Its yield is called a **zero rate**, written z(T) for maturity T. With continuous compounding, the price today of £1 paid in T years is

    P = exp(-z(T) × T)

This number is the **discount factor**. Example: at z = 4.5% and T = 10 years, P = exp(-0.45) = 0.638, so £1 in ten years is worth about 64p today.

A **zero curve** is z(T) for every maturity. The Bank of England publishes two each day, and this project uses both. Code: `rvbt/curves.py`.

## Gilts, SONIA and OIS

- **Gilts** are UK government bonds. The gilt zero curve is fitted by the Bank of England to gilt prices.
- **SONIA** is the average rate at which banks lend sterling overnight. It tracks the Bank of England's policy rate (Bank Rate) closely.
- An **overnight index swap (OIS)** is a contract in which one side pays a fixed rate and the other pays SONIA compounded daily, on an agreed notional amount, for an agreed term. No principal changes hands. The fixed rate the market agrees for a 5-year OIS is, roughly, the market's expectation of average SONIA over five years plus a risk premium. "Receiving fixed" profits when rates fall, like owning a bond. "Paying fixed" profits when rates rise.

The OIS curve is the cleanest market measure of where the policy rate is expected to go. That is why it matters for central-bank analysis.

## The gilt minus OIS spread

A 10-year gilt and a 10-year OIS both lock in a sterling interest rate for ten years, so their rates should be close. They are not identical, and the gap moves. The **spread** is

    spread(T) = gilt zero rate(T) - OIS rate(T),   in basis points (1bp = 0.01%)

A positive spread means gilts yield more than swaps: gilts are "cheap". Research from the Bank of England and the BIS attributes the gap to things that affect bonds but not swaps:

- **Supply.** The government issues gilts; someone must hold them. More issuance, or the Bank selling its holdings (quantitative tightening, QT), pushes gilt yields up relative to swaps. Bank purchases (quantitative easing, QE) do the opposite.
- **Balance-sheet cost.** A bond must be bought and financed, which uses a dealer's balance sheet. A swap needs almost none. Dealers want compensation for holding bonds.
- **Pension and insurer demand.** These investors need long-dated fixed income and often get it through swaps, which pushes long swap rates down relative to gilts.
- **Collateral scarcity.** Short gilts are in demand as collateral, which can push their yields well below OIS. In late 2022 the 2-year spread fell below -100bp.

The traded version of this spread is called the **asset swap spread** or **swap spread** (sign conventions vary).

## DV01 and DV01-neutral trades

**DV01** ("dollar value of one basis point") is the money a position loses when its yield rises by 1bp. It is the unit of risk in rates.

For a zero-coupon bond, P = exp(-zT) gives dP/dz = -T × P. So per £1 of market value, a 1bp rise costs T × 0.0001:

| Maturity | Market value needed for a DV01 of £10,000 |
|---|---|
| 2 years | £50 million |
| 5 years | £20 million |
| 10 years | £10 million |

A spread trade wants exposure to the spread only, not to the level of rates. So the two legs are sized to equal and opposite DV01. If gilt and OIS rates both rise 10bp, one leg loses what the other makes. If only the gilt yield rises 1bp, the trade makes or loses £10,000. That is **DV01-neutral**. Code: `rvbt/portfolio.py`.

## Carry, roll-down and financing

Holding a bond earns money even if nothing moves.

- **Financing.** A trading desk does not pay cash for a gilt. It borrows the cash overnight in the **repo** market, using the gilt as collateral. This project has no free repo data, so it assumes financing at SONIA.
- **Carry** is the yield earned minus the financing rate paid. A 10-year gilt yielding 4.5% financed at 4.0% carries +0.5% a year.
- **Roll-down.** Tomorrow the bond is one day shorter. If the curve slopes upward, a shorter bond has a lower yield and so a higher price. That gain is roll-down.
- **Curve change** is everything else: the curve itself moved.

The engine splits every day's P&L into these three parts, and they sum exactly to the total. Code: `rvbt/instruments.py`.

One simplification makes the engine small. A receive-fixed OIS behaves exactly like a zero-coupon bond on the OIS curve that was bought with money borrowed at SONIA. So both legs of every trade are the same object: a financed zero-coupon position on some curve.

## Supply events and the concession

When a large amount of bonds is about to be sold on a known date, the dealers who will absorb it want to be paid for the risk. They tend to sell or avoid those maturities beforehand, so the bonds cheapen into the sale and recover once it has passed. This dip is called a **concession**. The same logic runs in reverse for a known buyer.

Two kinds of flow come from the Bank of England itself: **QE** purchases, where the Bank buys gilts to push yields down, and **QT** sales, where it sells them back. Both are announced in advance and the results are published bond by bond, which makes them clean events to study. Code: `rvbt/events.py`.

## Curve trades

- **Slope (2s10s):** the 10-year yield minus the 2-year yield. A "steepener" profits when this rises. The slope mostly follows the interest-rate cycle.
- **Butterfly (2s5s10s):** the 5-year yield minus the average of the 2-year and 10-year. It measures how bent the curve is. With DV01 weights of -0.5, +1, -0.5 it is neutral to parallel moves, and largely neutral to steepening.

## The signal

A **z-score** says how unusual today's value is: (today - recent average) / recent standard deviation, using the last N days. Mean reversion bets that an unusual value returns to average. The strategy enters when |z| exceeds 2 and exits when |z| falls below 0.5. Code: `rvbt/signals.py`, `rvbt/strategy.py`.

A **half-life** is how long a gap from the average takes to halve. The **Dickey-Fuller statistic** tests whether a series mean-reverts at all; values below about -2.86 reject "no mean reversion" at the 5% level.

## The Kalman filter

A rolling average answers "what was the typical value lately?" A **Kalman filter** answers a different question: "given what I just saw, where is the true value now?" This project uses its simplest form, the **local level model**:

    observed spread = hidden level + noise
    hidden level    = yesterday's level + a random shock

Each day the filter compares the new observation with the level it expected. The difference is the **surprise**. It then moves its level by a fraction of the surprise, called the **gain**:

    new level = old level + gain × surprise

The gain is not picked by hand. It follows from how large the shocks to the level are compared with the noise. If the data are mostly noise the gain is small and the level is a slow average. If the data are mostly real moves the gain is close to 1 and the level follows the data. Those two variances can be estimated from the data by **maximum likelihood**: choose the values under which the observed surprises are least surprising.

With a constant gain the filter is an exponentially weighted moving average. What it adds is a way to estimate the right speed from the data. Code: `rvbt/signals.py`, `scripts/run_kalman.py`.

## Futures, ticks and crossing the spread

A **future** is an exchange-traded contract whose price follows an underlying rate or bond. The intraday part of this project uses two.

- The **Long Gilt future** follows gilts of about ten years' maturity. Its price rises when yields fall.
- A **Three Month SONIA future** settles on average SONIA over one future quarter. Its price is 100 minus that rate, so 95.50 means the market expects SONIA to average 4.50% in that quarter. A row of these contracts, quarter after quarter, is the market's forecast path for Bank Rate.

A **tick** is the smallest price step. For the Long Gilt future it is 0.01, worth 10 pounds per contract. For the SONIA future it is 0.005, which is 0.5bp of interest rate.

At any moment the market shows a **bid** (the best price someone will pay) and an **offer** (the best price someone will sell at). A trader who wants to trade now buys at the offer and sells at the bid, and so loses the gap between them on every round trip. This is **crossing the spread**. A market-maker does the opposite: rests orders at the bid and offer and earns the gap when others cross.

A **hedge ratio** says how much of one instrument offsets another. Here it is how many points the gilt future typically moves when the SONIA basket moves one point, estimated by regression. Code: `rvbt/intraday.py`.

## Rate decisions and surprises

The Bank of England's **Monetary Policy Committee (MPC)** has nine members and sets **Bank Rate** about eight times a year. The decision is published at 12:00 on a Thursday, with the vote (for example 7 to 2) and the minutes.

Markets do not react to the decision itself. They react to the **surprise**: the decision compared with what prices already implied. If SONIA futures had priced a 25bp hike with near certainty and the hike arrives, nothing needs to move. If the hike comes with two members voting against it, or with wording that suggests fewer hikes ahead, market rates can fall on a hike. This is why the project measures the surprise by what SONIA futures do in the first ten minutes. Code: `rvbt/mpc.py`.

## Measuring results

- **Bp of risk.** P&L divided by the trade size in £ per bp. A trade that makes "3bp" captured 3bp of spread movement, whatever its size.
- **Sharpe ratio.** Average daily P&L divided by its standard deviation, annualised by √252. Financing is already inside the P&L, so no risk-free rate is subtracted.
- **Look-ahead bias.** Using information in a backtest that was not available at the time. The engine guards against it by trading one day after each decision.

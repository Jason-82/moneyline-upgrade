# Pre-registration: the MoneyLine on shorter bars, with more confirmation

Written 2026-12-25, committed before any strategy was run on the hourly data. Code: `analysis_2026/timeframe.py`
(study) and `analysis_2026/timeframe_data.py` (data). Results: `analysis_2026/results_timeframe/`.

## The question

The user asked whether the MoneyLine was ever tested on 4-hour or 1-hour bars. Shorter bars should give more false
breakouts, but perhaps a shorter bar *plus more verification of the move* beats the daily version.

## What is already known (disclosed, so it cannot be "discovered")

- **4-hour bars were run once** (leverage study, 2026-10-14, HANDOFF 5.14): instant flips only (N=1), 20 surviving
  coins, 1x perpetuals with funding. Worse than daily: median Sharpe 0.50 vs 0.62, CAGR 10.8% vs 21.9%, mean trade 0.9%
  vs 11.0%, about six times as many trades.
- **Daily bars, more confirmation** (HANDOFF 5.15): on crypto the top-20 basket is worse at every N ≥ 2. On stocks
  N=5 is better than N=1.
- **Weekly bars** (HANDOFF 5.2, 5.6): worse than daily on crypto; optional insurance on SPX and NDX.
- **Never run:** 1h, 2h, 6h, 8h or 12h bars; any confirmation above N=1 on intraday bars; any combination of time
  frames other than daily with weekly; intraday stocks or ETFs; any intraday test that includes dead coins.
- Before this file was committed, only data-quality checks were run on the hourly prices (bar counts, gaps, high/low
  consistency, daily closes against an older export).

**What I expect:** the short-bar rules (U1-U5) fail; the staggered and blended rules (H2, H3) help slightly but not
significantly. This is written down so the reader can judge the result against it.

## Scope

- **Indicator:** the old MoneyLine (`moneyline_ref.py`, ATR 10 × 2.0 on hl2, reset on flip) with the N-close
  confirmation of `agentic.indicator.moneyline_confirmed`.
- **Not covered:** the new October 2026 Bullmania MoneyLine. It is not replicated, and the Bullmania connector returns
  only its current state and last flip per time frame, with no history.

## Data

| sample | prices | members | window |
|---|---|---|---|
| **C** crypto (primary) | Binance spot 1h bars, UTC, dead coins included | each year's top 20 by prior 90-day volume (15 in 2019), the lists of `results_altcoins/coin_years_retail.csv` | 2019-01-01 to 2026-11-30 |
| **M** large US companies (primary) | TradingView 1h bars, regular session (7 a day, the last a half hour), split-adjusted, no dividends | each year's 20 largest S&P 500 companies at the prior year-end (`results_megacap_dip/topcap_lists.csv`), so no hindsight | 2016-01-01 to 2026-11-30 (2015 is warm-up) |
| **E** 13 ETFs (secondary) | same as M | SPY QQQ IWM EFA EEM TLT IEF TIP LQD HYG GLD SLV VNQ | same as M |

- October and November 2026 have not been used by any earlier study.
- A ticker reused after a gap of more than 7 days is split into separate coins (old LUNA ends 2022-05-13).
- If the stock pages cannot all be fetched (the connector has a call quota), M and E run on what is complete, and the
  missing names are listed.

## Bars and confirmation: the grid

A bar of h hours starts at a multiple of h hours from 00:00 UTC. Stock bars are built inside each session.

| crypto bar | N (consecutive closes beyond the line) |
|---|---|
| 1h | 1, 2, 3, 6, 12, 24, 48, 72, 120 |
| 2h | 1, 2, 3, 6, 12, 24, 36, 60 |
| 4h | 1, 2, 3, 6, 12, 18, 30 |
| 6h | 1, 2, 4, 8, 12, 20 |
| 8h | 1, 2, 3, 6, 9, 15 |
| 12h | 1, 2, 4, 6, 10 |
| 1 day (reference) | 1, 2, 3, 5 |

That is 41 intraday variants. The largest N of every bar size spans five days.

| stock bar (bars a session) | N |
|---|---|
| 1h (7) | 1, 2, 3, 7, 14, 21, 35, 70 |
| 2h (4: 09:30, 11:30, 13:30, 15:30) | 1, 2, 4, 8, 12, 20, 40 |
| half session (2: 09:30, 13:30) | 1, 2, 4, 6, 10, 20 |
| 1 day (reference) | 1, 2, 3, 5, 8 |

That is 21 intraday variants.

## Trading rules shared by every variant

- Long while green, T-bills while red. No shorting and no leverage.
- Decided on a closed bar and filled at the next hour's open. For stocks a signal on the session's last bar fills at the
  next session's open.
- **Costs per side:** crypto 0.15% (primary) and 0.95% (Robinhood direct); stocks and ETFs 0.03%.
- After-tax: 35% of each calendar year's growth, losses carried forward. Buy & hold: 20% once at the end.
- **Basket:** equal weight of the year's members, rebalanced daily (primary, as in the split-delay study). "Held"
  (equal money on 1 January, then drifting) is reported next to it. Coins that stop trading leave the daily basket, and
  sit in T-bills in the held one.
- All returns are compounded to calendar days before any statistic, so every bar size is compared at the same frequency.

## Primary tests

Benchmark for crypto: daily bars, N=1. For stocks: daily bars, N=5 (`confirm5`, the live stock mode).

**Family U, the user's idea: a shorter bar with more confirmation**

| | sample | candidate | test window |
|---|---|---|---|
| U1 | C | the best of the 41 intraday variants by Sharpe in 2019-2022 | out of sample, 2023-01 to 2026-11 |
| U2 | C | 4h bars, N=6: a full day of 4-hour closes | full |
| U3 | C | 1h bars, N=24: a full day of hourly closes | full |
| U4 | M | the best of the 21 intraday variants by Sharpe in 2016-2020 | out of sample, 2021-01 to 2026-11 |
| U5 | M | 1h bars, N=35: five sessions of hourly closes | full |

**Family H, other ways to use the shorter bars**

| | sample | candidate | test window |
|---|---|---|---|
| H1 | C | **hourly trigger on the daily line:** the line is computed on daily bars as usual, but the colour flips as soon as 4 hourly closes in a row are beyond it | full |
| H2 | C | **staggered daily:** 24 equal parts, each on daily bars cut at a different UTC hour | full |
| H3 | C | **time-frame blend:** one third each in 4h N=6, 12h N=2 and daily N=1 | full |

- **Statistic:** gain in the annualised Sharpe ratio of daily returns above T-bills, candidate minus benchmark, on the
  daily-rebalanced basket at the primary cost.
- **p-value:** paired stationary bootstrap, one-sided, 5,000 draws, mean block 180 days for crypto and 250 sessions for
  stocks. Holm correction across all eight.
- **PASS** needs all of:
  1. Holm p < 0.05
  2. a positive gain in both halves of the test window
  3. a positive gain in the held basket too
  4. a maximum drawdown no more than 5 points deeper than the benchmark's
- **LEAD** (not a result): unadjusted p < 0.10 with conditions 2 to 4.
- **Usable live** is a separate question. A passing crypto rule must also be ahead after tax at 0.95% per side, by at
  least 2 points a year, because an intraday rule needs several runs a day.
- **Power.** Earlier bootstraps of similar pairs had a standard deviation of about 0.1-0.2 in the Sharpe gain, so these
  tests can reliably see only gains of about 0.25-0.5. A failed test is therefore not proof of no effect, and the write-up
  gives confidence intervals.

**Details fixed now:**
- **H1.** Between daily closes the line is the last closed daily bar's line. The count of hourly closes beyond it resets on
  a close back inside. On the 4th the colour flips, and the line restarts at the fresh band of the last closed daily bar.
  At each daily close the line trails as usual, but the daily close itself triggers nothing; only the hourly count does.
- **U1 and U4.** Ties go to the longer bar, then to the smaller N.

## Secondary analyses (descriptive; they cannot turn a fail into a pass)

1. The full grid: Sharpe, CAGR, after-tax CAGR, drawdown, orders a year and exposure, at both costs, full / in-sample /
   out of sample, daily-rebalanced and held.
2. White reality check over the whole grid against the daily benchmark.
3. **False breakouts by bar size:** the share of flips reversed within 4 bars and within 4 days, the share of losing trades,
   mean and median trade, and the average trade against its cost.
4. **Break-even cost:** the cost per side at which each variant's CAGR equals the daily benchmark's.
5. **Timing luck:** daily bars cut at each of the 24 hours, and 4h and 12h bars at every phase. If the spread between cuts is
   as large as the gap between bar sizes, that gap means little.
6. **Same line, sampled more often:** ATR length × k and factor × √k for k bars a day (1h, 4h, 12h), so the line sits about
   as far away as the daily one. This separates "checks more often" from "a tighter line".
7. **Hourly trigger on the daily line** with 1, 2, 4, 8, 12 and 24 closes.
8. **Agreement rules:** daily AND an intraday state, daily OR an intraday state (4h N=1 and N=6, 1h N=1 and N=24, 12h N=1),
   and 1h + 4h + daily all green.
9. **Blends with the daily rule** (half and half), also against the live `split` mode.
10. **Longer bars:** 2 days, 3 days, 1 week.
11. **ETF route for BTC and ETH:** the same signals, executed only in New York hours at 0.02% per side, on the coin's own
    prices.
12. **Per coin:** the 21 surviving coins one by one, and 15- and 30-minute bars for BTC, ETH and SOL.
13. **The ETF sample E**, with the same tests as M.
14. **Robustness of the primaries:** fills one hour later, without LUNA, against the average of the 24 daily cuts instead of
    the 00:00 UTC cut, mean blocks of 60 and 360 days, other seeds.

## Checks before the run (the study stops if one fails)

- The fast indicator equals `moneyline_confirmed` bar for bar on real and random data.
- The hourly engine fed with a daily signal equals `agentic.backtest.weights_returns` on gapless data.
- Daily bars built from hourly data reproduce the committed crypto basket (`results_split_delay/metrics.csv`, P3, to
  2026-09-30): N=1, N=5, split and buy & hold, both constructions, both costs, within 0.03 Sharpe.
- No look-ahead: cutting the data at random hours changes no earlier position in any rule family.

## After the run

An adversarial audit (independent rebuild, look-ahead, statistics, costs and realism), then confirmation of every serious
finding, fixes, and a rerun. Failures are reported as plainly as successes. Raw prices are not committed.

---

## Addendum A, 2026-12-25: execution in New York hours (written after the first crypto run, before this test was run)

**What was seen first.** Secondary analysis 11 (BTC and ETH, New York hours only, 0.02% per side) showed 12-hour bars ahead
of daily bars: Sharpe 1.35 vs 0.98 over 2019-2026, and 0.98 vs 0.86 out of sample. SOL looked similar out of sample. On the
24/7 basket the same 12-hour rule trails daily bars, so the likely reason is waiting time: a daily bar closes at 00:00 UTC
and its order waits about 14 hours for New York.

**Why a new test.** Two or three coins, looked at after the fact, prove nothing. The other coins of the yearly top-20 lists
have not been looked at under this execution rule, so they can test the idea.

**Sample.** The yearly top-20 lists **without BTC, ETH and SOL**, 2019-01 to 2026-11. Most of these coins have no ETF: they
stand in for the effect of the execution rule, not for a tradable portfolio. They are correlated with BTC and ETH, so this
is a partly independent check, not a fully independent one.

**Execution.** Orders fill only at hourly opens from 10:00 to 15:00 New York time on NYSE trading days, at 0.02% per side,
on the coin's own prices. A signal at any other time waits for the next such hour. The benchmark is daily bars cut at
00:00 UTC, N=1, under the same execution.

| | candidate | reason |
|---|---|---|
| A1 | 12h bars, N=1 | the rule that looked good on BTC and ETH |
| A2 | daily bars cut at 13:00 UTC, N=1 | the same speed as daily, but known 1-2 hours before New York trades: isolates the waiting time |
| A3 | hourly trigger on the daily line, 1 close | reacts inside the session |
| A4 | daily AND 4h N=6 both green | the best agreement rule on the 24/7 basket |

**Test.** As for the primaries (Sharpe gain, daily-rebalanced basket, block 180 days, 5,000 draws), Holm across these four,
and the same PASS and LEAD conditions. The other daily cuts and rules are reported as description.

## Addendum B, 2026-12-25: other kinds of verification (written before these rules were run)

The grid above verifies a move only by counting closes. Two other common checks are a **bigger break** and **higher volume**.
They are tested on the short bars, with the same data, costs and engine.

- **Distance (d):** a close counts only if it is beyond the line by at least d × ATR(10) of that bar size.
- **Volume (v):** a close counts only if that bar's volume is at least v × the median volume of the 20 bars before it.
- A close that is beyond the line but fails the check neither flips nor resets the count. A close back inside resets it.
- **Rules, for each bar size:** d0.5, d1, d2, v1.5, v3, d1+v1.5 (all with N=1).
  - Crypto: 1h, 4h and 12h bars, 18 rules.
  - Stocks: 1h and half-session bars, 12 rules.

| | sample | candidate | benchmark | window |
|---|---|---|---|---|
| B1 | C, cost 0.15% | the best of the 18 by Sharpe in 2019-2022 | daily N=1 | 2023-01 to 2026-11 |
| B2 | M, cost 0.03% | the best of the 12 by Sharpe in 2016-2020 | daily N=5 | 2021-01 to 2026-11 |

Same statistic and the same PASS and LEAD conditions, Holm across the two. A reality check over each full set on the full
window is reported next to them. Expectation: both fail, because the short bars trail daily bars even at zero cost.

## Addendum C, 2026-12-26: written after the crypto half and its audit, before any rule was run on a stock or ETF price

**Status.** All registered crypto tests (U1-U3, H1-H3, A1-A4, B1) failed. Four auditors checked them; no verdict changed.
For stocks and ETFs only data checks were run so far (bar counts, session times, the trading calendar).

**1. Stricter conditions for the stock tests.** The audit showed that mean blocks of 180 days or 250 sessions make the
intervals too narrow: a "95%" interval covers about 86-91%. The daily gains have almost no memory, so shorter blocks fit
better. For U4, U5 and B2:
- a PASS also needs Holm p < 0.05 when all tests are repeated with mean blocks of 20 and of 60 days or sessions;
- a LEAD also needs unadjusted p < 0.10 with both of those blocks.

**2. A new test of "verification": hold only when a short bar agrees with the daily line.** On crypto, "daily AND 4h N=6
both green" failed as registered, but it was ahead at all 24 start hours of the day, with a smaller drawdown. That rule was
the best of 11, so more crypto data from the same years cannot confirm it. Stocks can: no rule has been run on them.

| | sample | candidate | benchmark | window |
|---|---|---|---|---|
| C1 | M, cost 0.03% | daily N=5 AND half-session bars N=2, both green | daily N=5 | full |
| C2 | E, cost 0.03% | the same | daily N=5 | full |

- It is the closest stock version of the crypto rule: the live daily rule plus a bar of about four hours that needs one
  full day of closes.
- **Control:** daily N=5 AND daily N=1, both green. The audit found that a second *daily* line helped crypto about as much
  as a short bar did. If the control does as well, the short bar is not the reason.
- Same statistic as the primaries, Holm across the two. **PASS:** the registered conditions, the stricter ones of point 1,
  and a higher Sharpe than the control. **LEAD:** unadjusted p < 0.10 with all three blocks, and all other conditions.
- Expectation: both fail. The extra condition makes the rule leave sooner, and on stocks leaving sooner (N=1 instead of
  N=5) was worse.

**3. Data rule for stocks.** On days when New York closes at 13:00, TradingView's feed has a few bars after the close
through 2022 (0.1% of the day's volume). Bars that start at 13:00 or later on those days are dropped.

**4. Descriptive only:** stock "daily" bars cut at each of the seven hourly marks instead of the close, N=1 and N=5, to see
how much luck there is in the closing time.

**5. Corrections to the crypto half** (from the audit; the registered tests, windows and rules stay the same):
- FTM is no longer left out of the 2025 basket. The code dropped any coin with 20 or fewer days in a year, which this
  document does not allow and which uses later knowledge.
- A position that is still open when a coin's data end pays the cost of one more sale.
- The New York calendar had three wrong days (2018-12-05, 2021-12-31, 2025-01-09) and ignored 13:00 closes.
- Orders a year of the blended rules are counted as orders, not as full-position switches.
- The daily benchmark is cut at 00:00 UTC, the second luckiest of the 24 possible hours. Every comparison is now also given
  as an average over all start hours, next to the registered one.
- Intervals are given for mean blocks of 20, 60 and 180 days.

## Addendum D, 2026-12-26: a stand-in for the new Money Line (written before any return of it was computed)

**Why.** The user asked about both lines. The new October 2026 line has no usable history: the Bullmania scanner shows only
each asset's current colour and the date of its last flip, per time frame. That is not enough to backtest it, but it is
enough to see how fast it is.

**What the scanner shows** (read 2026-12-26 03:00 UTC; the 26 coins among the 40 largest that trade on Binance):

| time frame | new line: last flip, mean days ago | old line (ATR 10 × 2, one close), same coins, same day |
|---|---|---|
| 1h | 4 | 0.2 |
| 4h | 37 | 3 |
| 12h | 57 | 10 |
| 1 day | 57 | 37 |

At the same bar size the new line is several times slower. On a 4-hour chart it flips about as often as the old line does on
a daily chart. So the results above for the old line on 4-hour bars say little about the new one.

**The stand-in.** A plain trailing line on hl2 with ATR length 50 and factor 5.0 that restarts on each flip and needs
**5 closes** beyond it (the new line's own default; HANDOFF section 2).
- ATR length and factor were picked from 66 combinations **only** by colour and last flip date on the 26 coins and four time
  frames. No return was looked at.
- It has the new line's colour in 87% of the 104 cases, and its last flip is within two days in 49% (old line: 31% and 19%).
  On 1h bars the match is near complete, on longer bars it is moderate.
- It is **not a replica**. The new line's distance adapts to volatility, and its formula is not known. Neighbouring settings
  match about as well, so ATR 30 × 5.5, 50 × 4.5, 50 × 5.5 and 100 × 5.5 are reported next to it.

**Tests.** Sample C, 0.15% per side, 2019-01 to 2026-11, daily-rebalanced basket. Each side is the average Sharpe over the 24
start hours, because the 00:00 UTC cut turned out to be a lucky one.

| | candidate | benchmark | question |
|---|---|---|---|
| D1 | stand-in on 4h bars | stand-in on daily bars | is 4 hours the better chart for a slow line? |
| D2 | stand-in on 4h bars | old line, daily bars, one close | does it beat what runs now? |
| D3 | stand-in on daily bars | old line, daily bars, one close | the same on daily bars |

- Holm across the three. **PASS:** Holm p < 0.05 with mean blocks of 180, 60 and 20 days, a positive gain in both halves and in
  the held basket, and an average maximum drawdown no more than 5 points deeper. **LEAD:** unadjusted p < 0.10 with all three
  blocks and the other conditions.
- Descriptive: the stand-in and its four neighbours on 1h, 2h, 4h, 6h, 8h, 12h and daily bars, at 0%, 0.15% and 0.95%; the same on
  the stock and ETF samples (1h, 2h, half-session and daily bars).
- Expectation: no clear winner. The audit already tried plain lines up to 6 × ATR on 1h-12h bars and found none that beats daily
  bars reliably.

## Data status before the stock run, 2026-12-26 (written before any rule was run on a stock or ETF price)

- The TradingView connector allows about 50 calls a day. 55 of the 78 stock pages are in, and all 39 ETF pages.
- **Sample E is complete** (13 ETFs, 2015-01 to 2026-12, no missing session against the New York calendar).
- **Sample M has 170 of 220 company-years**, 13 to 17 of the 20 companies in every year. As registered above, the tests run on
  what is complete. Left out:

  | company | years left out |
  |---|---|
  | DIS, GE, KO | 2016 (all three), 2017 (GE, KO) |
  | T, WFC | 2016-2020, 2016-2019 |
  | PFE, VZ | 2016-2019 and 2022-2023, 2016-2021 |
  | INTC, PYPL | 2018-2020, 2021 |
  | HD, MA | 2020-2025, 2020-2026 |
  | LLY, ORCL, PLTR | 2023-2026, 2025-2026, 2026 |

- The order of the download decided who is missing (largest and longest-serving companies first), not returns. The sample
  leans towards the biggest winners, which lifts buy & hold and all rules alike.
- If the missing pages are added later, the same code runs once more, both runs are reported, and a PASS then needs both.

---

## Errata, 2026-12-26 (after the second audit; the registered text above is unchanged)

- **"Data status": the missing companies are not random with respect to returns.** Fetching the largest and longest-serving
  companies first left out the weaker ones: the 50 missing company-years returned 4% a year on average, the 170 present ones 20%.
  All levels on sample M are too high. No verdict changes, but the gains look too high as well: with the gaps filled by plausible
  values U4 falls from +0.08 to about 0, B2 from +0.07 to −0.11 and C1 from −0.18 to −0.27.
- **B2 rests on thin data.** The hourly stock volume covers about 6-7% of the market, and that share nearly tripled on 2023-03-31. With
  each day scaled to full volume the gain is −0.16 instead of +0.07; it fails either way.
- **Addendum D was not a fresh test.** A nearly identical 4-hour rule (ATR 60 × 4.9 with six closes) and a nearly identical slow rule (the
  old line on weekly bars) were already in the committed results. D1 to D3 are one finding, not three.
- **Addendum D, matching.** 198 settings were compared (1, 3 and 5 closes), of which 66 have five closes. The best overall match had one
  close; five were required because the new line uses five. By time frame (1h / 4h / 12h / 1 day) the stand-in has the right colour on
  22 / 20 / 24 / 24 of 26 coins and the right last flip on 20 / 14 / 6 / 11, so "near complete" on 1h bars was too strong. Chance levels are
  75% (colour) and 24% (last flip). A 27th Binance coin (GRAM) was left out because its prices start in July 2026.
- **Data gaps:** BAC lacks 2021-01-08; the last bar of 2019-08-12 is missing for most stocks and ETFs; TIP lacks 11 hourly bars since 2016.

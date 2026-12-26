# MoneyLine research: every experiment and finding, in one file

**Purpose.** This file brings a new agent up to speed on the research behind this repo (Aug to Dec 2026). It covers the
MoneyLine trend indicator, when to act on its flips (immediately, after 5 closes, or half and half), what was tested
on top of it, the alternative strategies, and the live trading system built from the results.

- **As of:** 2026-12-26.
- **Repo:** https://github.com/Jason-82/moneyline-upgrade (public), branch `claude/add-price-data-csvs-MTD46`.
- **Deeper sources:**
  - `HANDOFF.md` is the authoritative running summary.
  - `analysis_2026/FINDINGS.md` is the dated log with every table. Several early entries there are wrong; trust its
    audit-correction sections (2026-10-13) and section 10 below.
  - The result folders are listed in section 13.
- **Numbers** are copied from committed result files or from those two documents unless marked otherwise.

**Evidence labels used below:**

| label | meaning |
|---|---|
| **[PRE-REG PASS]** / **[PRE-REG FAIL]** | A primary test written down before the study's main runs (a `*_PREREG.md` file in later studies; the script docstring or `screener/README.md` in earlier ones), then adversarially audited. The SSO/gold and leverage studies saw some data first (C4's 2007-25 result; a BTC engine smoke test). |
| **LEAD** | A registered test that missed the pass mark but has an unadjusted p below 0.10 and meets the other conditions. A reason to test again on new data, not to trade. |
| **[EXPLORATORY]** | Not pre-registered; descriptive, or chosen after seeing data. Weaker evidence. |
| **[CHAT]** | Computed in an earlier chat session and reported to the user, but not saved in a committed results file. Re-run before relying on it. |
| **[SUPERSEDED]** | An earlier claim later found wrong; listed so nobody repeats it (section 10). |

No personal financial data is in this file: no account numbers, balances, positions, or tickers from the user's private
config. Keep it that way: the repo is public.

---

## 0. The short version

1. **The indicator** (the "old" MoneyLine, by Ivan on Tech, used on TradingView) is an ATR trailing stop: a
   reset-on-flip SuperTrend with Wilder ATR(10) × 2.0 around hl2.
   - It is replicated bar for bar on IWM daily and weekly OHLC (`analysis_2026/moneyline_ref.py`), and it is
     consistent with 23 of 24 close-only TradingView exports. It has not yet been checked bar for bar on crypto candles
     (section 11).
   - Every backtest here uses this version, except a stand-in for the new line in section 3.6. So does the live system.
   - The October 2026 "Bullmania MoneyLine" is a *different* indicator. It has a built-in 5-close confirmation and a
     wider adaptive level, and it is not replicated. Old results do not transfer to it.
2. **Crypto.**
   - The daily signal beats buy & hold before costs, mainly by sidestepping bear markets.
   - Costs, fill timing and taxes decide whether that survives. The gate verdicts:
     - ETH: trade it via the spot ETF.
     - SOL: probation.
     - BTC, BNB and ZEC: no signal; hold or skip.
3. **Stocks, ETFs and indices.** No unleveraged timing rule tested here beats buy & hold after tax. The closest is a
   rough tie on the pre-1928 Dow: LARSSON-PRICE made 6.8% vs 6.7% realised.
   - The exception is the leveraged 2x/200-day rule (item 7). It is ahead after federal tax only (+0.56/yr since 1972)
     and about break-even with NIIT and state tax.
   - The daily signal on indices is never worth trading.
   - The weekly signal on SPX/NDX qualifies as optional crash insurance: it costs 1.7-2.9 points a year to cut
     drawdowns 16-36 points. On IWM it does not qualify.
   - A plain 200-day or 50-200 average rule is cheaper drawdown insurance than the weekly signal, at about 1-3 points a
     year after tax (section 7.4).
4. **When to act on a flip** (the question asked most often; section 3):
   - **Stocks and ETFs, if traded at all: wait for 5 closes (`confirm5`).** Holding wins after tax, and the gate says
     hold SPY, QQQ and IWM.
     - On the point-in-time S&P 500 basket its Sharpe_xs beats acting at once and all 36 split variants, in sample and
       out of sample. A few long-exit splits edge it on after-tax return, with much deeper drawdowns.
     - Its drawdown is about a third smaller than acting at once (−22% vs −34%; buy & hold −58%).
     - On single index ETFs (SPY, QQQ, IWM) it has the best after-tax return of the three modes. But it has the
       deepest drawdown of the three on SPY and QQQ (−39%, −49%), and the smallest only on IWM.
     - It is still a risk reducer: CAGR and after-tax return stay well below buy & hold.
   - **Crypto: act at once (`immediate`) or split 50/50 (`split`).**
     - Crypto flips are rarely false, and breakouts run within days, so waiting for days costs. At study costs `confirm5` is the
       worst mode.
     - Split vs immediate is a statistical tie; split has slightly shallower drawdowns.
     - At Robinhood's ~0.95% direct-crypto cost the ranking is mixed.
       - Per coin, split beats immediate after tax on 16 of 21 coins; confirm5 is mixed (12-14 of 21).
       - The full-sample basket leans to `immediate`: 22.2 vs 21.4 after tax daily-rebalanced, and a tie when held
         (26.5 vs 26.8).
       - The 2023-26 out-of-sample basket favours the delayed modes.
       - These two leanings belong to daily bars that close at 00:00 UTC. Averaged over all 24 closing hours split is slightly
         ahead over the full window (Sharpe 0.74 vs 0.72), and in 2023-26 the two tie, with confirm5 behind (section 3.6).
       - Split is never the worst there either.
   - **The second half of `split`: keep 5 closes in and 5 out.**
     - A pre-registered sweep of 36 timings found no variant significantly better.
     - Its in-sample pick lost to (5,5) out of sample in all three samples.
   - **Live configuration:** crypto `split`, stocks `confirm5` (since 2026-10-20).
   - **Which chart: daily, for the old line** (section 3.6). No shorter bar beats daily bars by more than luck, on crypto, large US
     stocks or ETFs, however many closes or distance checks are added.
     - Shorter bars give more losing trades: 67% (1h) and 65% (4h) of the crypto trades lose after costs, against 57% on daily
       bars. Quick reversals are equally common on every bar size; what shrinks is the gain per trade.
     - More closes repair part of the damage on crypto: 4-hour bars rise from 0.41 to 0.80, daily bars have 0.97. On large stocks
       a day of extra closes makes hourly bars worse (0.70 to 0.30).
     - What counts is how fast the line is, not the bar. With a slower, wider line every bar size from 1 hour to 1 day reaches
       0.97 to 1.00 on crypto, none more.
     - For the new Bullmania line the question is open. On daily crypto bars a stand-in scored 0.53, against 0.97 for the old line
       and 0.48 for holding. Until exports show how the real one did, act on the old line on daily bars.
     - A daily order for coins traded directly may be placed up to 12 hours after the close at no measurable cost.
5. **Late entry into an existing green run.**
   - Within about 20 bars of the flip it earns about the same as entering at the flip.
   - After more than 20 bars it is clearly worse for stocks.
   - The live system's limits (join within 20 bars and at most 50% above the flip close) are risk controls, not a
     measured edge.
6. **Things layered on the indicator that made it worse or gave no robust gain:**
   - ATR stop-losses.
     - Fixed stops' small median gains on the close are not robust: Ivan's rule turns negative with resting orders
       (−2.7 at w=0.4), and the buy-back variant at w=0.6 (−4.5).
     - Trailing daily-ATR stops cost 37-54 CAGR points.
   - confirmation filters (daily-and-weekly, breakouts, squeezes, retests)
   - leverage (3x blows up 85% of coins; Kelly ≤ 1.85x)
   - 4-hour bars and volatility targeting
   - stock baskets picked by past indicator fit
   - Two related results:
     - Tight stops hurt as well, though they were tested on breakout entries.
     - Regime switching beat the plain indicator on every ETF and index, but never on coins, and it still trailed buy &
       hold after tax.
7. **Other strategies, all tested with pre-registration:**
   - 9 of 10 textbook anomalies fail. The one pass, crypto cash-and-carry, has decayed to about zero, or negative
     since 2025.
   - The Larsson Line (EMA 32/58) fails all 5 tests.
   - 50% 2x-S&P + 50% gold is a gold bet, not an edge.
   - "2x S&P above its 200-day average, else T-bills" passes over 1929-2026. In tradable eras it is +1.8 to +3.1%/yr
     (p 0.03-0.13), which does not survive correction, and about zero after top-bracket tax.
   - Buying a mega-cap after a 25% drop fails all 3 tests. The "Mag 7" version is pure hindsight.
   - A 12-month trend-following sleeve is crash insurance, not a way to beat SPY.
   - Style and sector mean reversion has no edge.
8. **The pattern across about 75 pre-registered tests** (19 of them in the time-frame study).
   - Risk-reduction rules do cut drawdowns, but they pay for it in return, and more so after tax.
   - Published anomalies decay after publication.
   - Only three pre-registered tests found a rule that beat its benchmark:
     - the flip delay on stocks/ETFs (a risk-adjusted improvement over the immediate flip, not over buy & hold)
     - crypto cash-and-carry (since decayed)
     - the 2x/200-day rule (era-dependent)
   - Other pre-registered "passes" did not produce a better strategy:
     - A selection test found that past indicator skill persists a little (top-20 test skill +1.75 vs −1.91,
       p < 0.002), but baskets built on it did not beat SPY after tax.
     - The trend sleeve's H1/H2 passed only against a bar later judged too lenient.
     - The leverage study's H1, H3 and H4 predicted that leverage, tight stops and 4-hour bars would hurt, and were
       confirmed, except H1's Sharpe clause for ETH at 3x. Its H2, that breakouts have positive expectancy, failed its
       t ≥ 2 bar on BTC+ETH.
9. **The live system** (section 9).
   - Python plans every order, and Claude copies the plan's calls through a hook that fails closed.
   - On the first live day Robinhood executed an agent order without approval while about 5 proposals were pending.
     That led to the 4-order cap, the pending-proposal guard and the sticky STOP.

---

## 1. The indicator

### 1.1 The old MoneyLine (used by the live system and by every backtest except the stand-in in section 3.6)

```
atr  = Wilder RMA(10) of true range   (seeded with the SMA of the first 10 TRs)
lo   = hl2 − 2.0·atr ;  hi = hl2 + 2.0·atr      (hl2 = (high + low) / 2)
GREEN: line = max(line[1], lo); if close < line → RED,   line = hi (fresh band)
RED:   line = min(line[1], hi); if close > line → GREEN, line = lo (fresh band)
```

**Replication** (`analysis_2026/replicate.py`):

| test | state agreement | flips |
|---|---|---|
| IWM daily, 3,790 bars | 100.000% | 213/213 on the same day; line error median 0.0004% |
| IWM weekly 2010+ | 100% | 38/38 |

- It is consistent with 23 of 24 TradingView exports; CRCL weekly is too short to test.
- Neighbouring settings fit clearly worse: ATR14×2 98.2%, ATR10×2.5 87.8%, ATR10×3 78.9%, close-only input 72.2%.

**Relation to TradingView's built-in `ta.supertrend(2, 10)`:**
- The rules differ only on flip bars, where this version restarts at the fresh band.
- The colour agrees on 99.97% of bars (212 of 213 IWM flips land on the same day).
- On about 10% of flips the built-in's line stays different for a while afterwards.
- So TradingView's Supertrend (factor 2, ATR 10) is essentially the old MoneyLine at N=1.

**Inputs needed to match the chart:**
- real highs and lows
- split-adjusted but *not* dividend-adjusted prices (TradingView's default)
- closed bars only
- 150-250 bars of warm-up

The same parameters drive daily and weekly bars, for stocks and crypto alike. Weekly bars are Monday-labelled.

**Typical geometry:**
- At a fresh flip, price sits a median 10-18% above the line on crypto daily bars (BTC 10.0, ETH 13.5, SOL 15.9,
  BNB 12.6, ZEC 18.3%). Daily SPX, NDX and IWM sit only about 3-4% above it.
- Later in a crypto run the distance is 6.6-11.6%.
- The line is about 2.4 daily ATR(14) below the close at a flip.
- Exits fill past the line by a median 1.5-2.3% (same bar) or 1.0-2.9% (next session). The worst cases are 10-40%.

### 1.2 The new October 2026 "Bullmania MoneyLine" (not replicated)

This was examined on seven private daily exports; the files are not committed.
- **Confirmation:** every flip (205 of 205) came after exactly 5 consecutive closes beyond the level (input
  "Confirmation Candles = 5").
- **Columns:** `Direction` always equals `Daily Dir`. The weekly direction is displayed but does not gate flips.
- **The level:**
  - It is much wider than ATR10×2 and adaptive. Against Wilder ATR(14), it starts about 4-5.5 ATR from hl2 at a flip,
    then ratchets in to about 1-2.5 ATR.
  - The implied multiple falls when short-term ATR is high relative to long-term ATR.
  - It sometimes lands exactly on an earlier high or low.
- **Speed:** about 1.5-2 round trips a year (3-4 colour changes), against about 7 round trips (14 colour changes) for the old
  version. That the 1.5-2 are round trips is inferred, not checked on the exports. Section 3.6 counts colour changes.
- **No formula found:** dozens of candidates were tested, and none explains more than about 80% of the level.
- **Not MoneyLine plots:** the `LA1`, `LA2`, `ATR` and `ATR.1` columns in those exports belong to the Larsson Line,
  a separate indicator on the same charts. So the new MoneyLine's ATR length is unknown.
- **Scanner reading of 2026-12-26 (26 coins).** On 1h / 4h / 12h bars the new line's last flip was on average 4 / 37 / 57 days ago, against
  0.2 / 3 / 10 for the old line: it is several times slower there. On 4h bars it was as old as the old line's on daily bars (37 days
  each). The daily reading (57 vs 37) shows little, because the whole market turned in October and November.
  - The Bullmania connector shows only the current colour and last flip, so it gives nothing to backtest. TradingView exports do
    (`agentic/README.md` sections 7 and 8); the ones made so far are private daily charts.
  - The price change since the flip, also shown, gives the exact flip bar. It confirms five closes on 1h, 4h, 12h and daily bars.
    Logging the scanner regularly would build a real history from now on.
  - A plain stand-in matched to those dates was too slow on daily crypto bars and about as good as the old daily line on 4-hour
    bars (section 3.6: a lead, not a result).
- **Consequence:** test the new indicator from exports until it is replicated. Our `confirm5` mode (the old line plus a
  5-close confirmation) is related in spirit but is *not* the new indicator: its level is the old, narrower line.
- **Read `ConfirmCount`, not `Direction`.** In 19 exports (349 flips), `Direction` changed one bar after `ConfirmCount`
  reached 5. So a test that reads `Direction` acts on the 6th close.
  - The live system's export reader (`signal.tv_confirm`) defaults to `count`, which acts when `ConfirmCount` reaches 5
    (`agentic/README.md`).

### 1.3 The flip-confirmation delay ("N/5", Ivan's hourglass)

The rule is in `analysis_2026/flip_delay.py` and `agentic/indicator.py`:
- While a flip is pending, the line keeps trailing under the current colour's rule.
- Each close beyond the line adds 1 to a count, and a close back inside resets it to 0.
- On the N-th consecutive close beyond the line, the colour flips and the line restarts at that bar's fresh band.
- N=1 is the original indicator; this is checked exactly in code.
- A variant that freezes the flip point at the first crossing is identical on all but 20 of about 30M bars.

### 1.4 Execution modes (as implemented in `agentic/`)

| mode | tranches |
|---|---|
| `immediate` | 100% at N=1 (enter and exit on the first close beyond the line) |
| `split` | 50% at N=1 + 50% at N=5 (5 closes to enter, 5 to exit) |
| `confirm5` | 100% at N=5 |
| custom | any list of `{weight, n_entry, n_exit}` whose weights sum to 1; asymmetric N is supported, e.g. buy at 1 and sell at 8 |

Entry rules apply per tranche. In `split`, if the N=1 half's flip is too old to join but the 5-close half flipped
recently, the plan buys only the fresh half (`agentic/README.md`).

---

## 2. Conventions: read before comparing numbers

Numbers for "the same thing" differ between tables because studies used different conventions. The main ones:

| topic | convention(s) |
|---|---|
| Positions | Long while green, flat while red; no shorting. Cash earns T-bills in the later studies. |
| Fills | The early studies used **same-bar close** fills: the Aug 2026 crypto, index and single-stock runs (with next-bar fills as a sensitivity), and the Oct 2026 ATR-stop study (same-bar only; its sensitivity was the resting-order wick). Same-bar fills can't be executed for stocks, ETFs or the spot-ETF route. Later studies decide at the close and fill at the **next open or close**. Results can move a lot between the two. |
| Costs per side | Robinhood direct crypto about **0.95%**; ETFs 0.02%; stocks 0.03%. Crypto "study costs" vary by study: 0.15% for every coin in the Aug 2026 studies, the single-coin mode tests and the split-delay study (which also charges ETFs 0.03%); 0.10% (BTC/ETH) / 0.15% (others) in the flip-delay study and the mode tests' crypto basket; 0.10% for every coin in the late-entry study. |
| After-tax (a) | Strategies pay 35% on each calendar year's growth (losses carried forward); buy & hold pays 20% once at the end. Used by the execution-mode, split-delay and Larsson "pre-reg" figures. |
| After-tax (b) | Everything, buy & hold included, pays 35% on each year's growth. Used by the flip-delay study; conservative for buy & hold. |
| After-tax (c) | Realised lot-level tax: FIFO lots, 35% short-term / 20% long-term (28% on the gold fund's long-term gains), dividends 20%, T-bill interest 35% yearly, losses carried. Used by SSO/gold (`sso_gold.simulate`) and the Larsson audit column. The mega-cap 10-slot portfolio has its own FIFO 35%/20% engine on total-return prices, with cash held in SPY. |
| Sharpe (a) | Sharpe on **total** returns. The flip-delay study: S&P basket 0.53 → 0.70. |
| Sharpe (b) | `Sharpe_xs` on returns **above T-bills**. Used by the split-delay, execution-mode, Larsson and S1-S10 studies. On it the split-delay and Larsson S&P baskets read 0.352 → 0.515. Comparisons against buy & hold look less flattering on (b). |
| Baskets | **Daily-rebalanced** equal weight (the default in most studies) vs **held** (equal money on 1 January, then drifting). Daily rebalancing keeps buying collapsing coins: it depresses the crypto buy & hold basket (15.3% vs 20.6% held) and so flatters the strategies' lead over it. |
| Main data sets | Point-in-time S&P 500 incl. ~400 dead/acquired companies (1995/2001-2026, Johnbrick123/sp500-data); crypto top-20 by prior volume incl. dead coins (2019-2026, Binance archive); 21 surviving coins; 13 ETFs (SPY QQQ IWM EFA EEM TLT IEF TIP LQD HYG GLD SLV VNQ); TradingView exports for the early crypto and index work. The TradingView exports are committed. The other data sets are gitignored downloads (rebuild recipes in `HANDOFF.md` section 3). |
| Statistics | Paired stationary block bootstrap; Holm correction across a study's primary tests; White reality check over grids; sign tests across assets; MDE80 = the gain a test would detect 80% of the time. |

---

## 3. When to act on a flip: immediate vs wait 5 closes vs split

This is the core trading question. Four pieces of evidence, then the combined answer.

### 3.1 Flip-delay study, N = 1..10 [PRE-REG; D2 PASSES on 2 of 3 classes]

- **Files:** `analysis_2026/flip_delay.py`, `analysis_2026/results_delay/`; FINDINGS 2026-10-14; HANDOFF 5.15.
- **Pre-registered:** D1 (trades fall with N), D2 (primary: N=5 vs N=1 in crypto20, etf13 and the S&P basket; the
  delay "helps" if it passes in 2 of 3), D3 (delays cut whipsaws and deepen losses).
- **Audit:** two lenses. Independent rebuilds reproduced all 3,864 per-asset values and both baskets exactly, with no
  look-ahead.
- **Conventions:** full position per N; fills at the next open; Sharpe on total returns; after-tax model (b).

**Baskets by N (equal weight, daily-rebalanced; `results_delay/baskets.csv`):**

| N | S&P PIT basket 2001-2026: CAGR / Sharpe / maxDD / after tax | crypto top-20 incl. dead coins 2019-2026: CAGR / Sharpe / maxDD / after tax |
|---|---|---|
| 1 | 4.99% / 0.53 / −33.8% / 3.27% | 48.72% / 1.14 / −50.3% / 33.48% |
| 2 | 5.68 / 0.60 / −25.9 / 3.72 | 45.85 / 1.07 / −57.0 / 32.40 |
| 3 | 6.34 / 0.67 / −23.8 / 4.15 | 39.92 / 0.97 / −56.4 / 28.25 |
| 4 | 6.54 / 0.69 / −22.1 / 4.28 | 34.32 / 0.87 / −60.4 / 24.20 |
| **5** | **6.62 / 0.70 / −22.5 / 4.33** | **34.59 / 0.87 / −59.6 / 23.89** |
| 6 | 6.85 / 0.72 / −22.0 / 4.49 | 35.25 / 0.88 / −48.9 / 24.54 |
| 7 | 6.72 / 0.71 / −21.3 / 4.40 | 34.61 / 0.87 / −57.1 / 23.91 |
| 8 | 6.76 / 0.71 / −21.2 / 4.43 | 37.93 / 0.92 / −55.8 / 26.37 |
| 9 | 6.63 / 0.70 / −23.9 / 4.35 | 37.32 / 0.91 / −60.8 / 26.35 |
| 10 | 6.53 / 0.68 / −25.7 / 4.28 | 33.59 / 0.84 / −61.1 / 23.83 |

The buy & hold references use the same S&P members over 2001-2026:
- **Equal-weight basket:** CAGR 10.89%, Sharpe 0.60, maxDD −58.2%, after tax (b) 7.17%.
- **SPY:** 9.02%, 0.55, −55.2%, 5.97%.

**D2 verdicts at N=5:**
- **S&P basket: PASS, robust.**
  - Sharpe 0.53 → 0.70, CAGR 5.0 → 6.6%, maxDD −34 → −22%.
  - Bootstrap 95% CI for the Sharpe gain is [+0.03, +0.31], p ≤ 0.009; the reality check over N gives p 0.004-0.03.
  - Every delay definition and every N ≥ 2 helps, in both halves and in 19 of 26 years. 61% of 969 stocks improve.
  - Restricting to clean (non-approximated) members gives the same gain (+0.168).
- **ETFs: PASS but fragile.**
  - Median +0.11 Sharpe; 10 of 13 improve (sign p 0.046).
  - A joint bootstrap that keeps ETF correlation gives p 0.06-0.10, and Bonferroni over N gives 0.42.
  - The direction holds for every N, every definition and both halves.
  - Sub-periods (median ΔSharpe at N=5): 2005-15 +0.21 (7/9 improve); 2016-26 +0.07 (11/13).
- **Crypto: FAIL.**
  - Only 6 of 21 coins improve at N=5 (median ΔSharpe −0.075).
  - The top-20 basket is worse at every N, in 7 of 8 years and under every definition (Sharpe 1.14 → 0.87). This holds for daily
    bars that close at 00:00 UTC. Averaged over all 24 closing hours N=2 ties with N=1, and N=3 and N=5 trail by 0.07 and 0.14, not
    significantly (section 3.6).
  - Bootstrap p ≈ 0.10, so "doesn't help" is robust, while "hurts" is likely but not established.
  - Robinhood-like 0.95%/side: "a 3-day delay helps" was an N=3 quirk in the per-coin median ΔSharpe (+0.098 at N=3;
    +0.003, −0.031 and −0.010 at N=5, 7 and 10). The basket at 0.95% is worse at every N ≥ 2 at the 00:00 UTC close, but
    not on average over closing hours (section 3.6).
  - At 0.95% the mode tests' per-coin after-tax medians favour confirm5 over immediate only with the 120-bar warm-up:
    15.7 vs 12.0, against 10.4 vs 12.6 with a 200-bar warm-up. The paired count favours confirm5 on 12-14 of 21 coins
    (section 3.2).

**Per-class medians, N=5 vs N=1 (`results_delay/summary.txt`):**

| class | ΔSharpe | improved | ΔCAGR | trades/yr N=1 → N=5 | whipsaw share N=1 → N=5 | avg loss N=1 → N=5 |
|---|---|---|---|---|---|---|
| crypto (21 coins) | −0.075 | 6/21 | −4.5 pts | 7.0 → 4.0 | 7.1% → 6.1% | −11.3% → −14.9% |
| ETFs (13) | +0.110 | 10/13 | +1.25 pts | 7.2 → 3.6 | 44.5% → 34.1% | −2.6% → −3.6% |
| 7 single stocks (TSLA HOOD COIN CRCL MSTR NVDA PLTR) | +0.266 | 5/7 | +14.2 pts | 6.6 → 3.4 | 10.5% → 5.3% | −8.6% → −10.1% |
| weekly bars (SPY QQQ IWM BTC ETH) | +0.093 | 3/5 | +1.7 pts | 1.3 → 0.55 | | |

The whipsaw share uses a fixed ±2% band, which exaggerates the gap between classes. The false-flip rates below are the
volatility-free comparison.

**Mechanism (audit's decomposition):**
- **False flips:** immediate flips reverse within 4 bars 10-13% of the time in stocks and ETFs, against 5-6% in
  crypto. So a delay filters more false flips in stocks.
- **The cost of a late signal** is about the same in volatility units for both.
- **Crypto:** entries are followed by right-skewed continuation, so delaying *entries* is the damaging leg. An exit-only
  delay is roughly neutral for crypto.
- **ETFs:** the entry delay is the leg that helps.
- **S&P stocks:** delaying both legs together is best.
- **D3 confirmed:** delays cut whipsaws and deepen the average loss (crypto −11.3% → −14.9%).

**Versus buy & hold:**
- **Stocks:** the delay raises the indicator's risk-adjusted return to about buy & hold's. On returns above T-bills the
  S&P basket reads 0.515 vs 0.515.
- **CAGR stays well below:** S&P basket 6.6% vs 10.9%; ETFs median 3.9% vs 7.0%. On ETFs N=5 beats buy & hold's
  Sharpe on only 4 of 13 using returns above T-bills (9 of 13 on total-return Sharpe).
- **Crypto:** the indicator beats buy & hold at any N; N=1 or 3 is best at the 00:00 UTC close, N=1 or 2 on
  average over closing hours.

### 3.2 Execution modes on single assets, 21 coins and the crypto basket [EXPLORATORY]

- **Files:** `analysis_2026/results_agentic_modes/` (`summary.txt`, `split_crypto.txt`, `modes.csv`); FINDINGS 2026-10-19.
- **Purpose:** these set the live defaults; they decide no study verdict.
- **Conventions:** old MoneyLine; decided at the close, traded at the next open; after-tax model (a); Sharpe_xs.
  Crypto rows assume fills 7 days a week, not the spot-ETF route, which waits for NYSE sessions.

**Single assets, full history** (after-tax CAGR % / max drawdown %):

| asset | cost/side | immediate | split | confirm5 | buy & hold |
|---|---|---|---|---|---|
| ETH | 0.15% | 30.0 / −64 | 35.5 / −52 | 37.1 / −59 | 14.8 / −94 |
| ETH | 0.95% | 18.6 / −71 | 26.9 / −57 | 31.3 / −62 | 14.8 / −94 |
| SOL | 0.15% | 129.2 / −67 | 131.2 / −66 | 117.3 / −73 | 100.5 / −96 |
| SOL | 0.95% | 105.5 / −74 | 113.5 / −69 | 104.7 / −75 | 100.5 / −96 |
| BTC | 0.15% | 22.1 / −54 | 21.7 / −54 | 19.3 / −58 | 18.0 / −83 |
| BTC | 0.95% | 11.5 / −64 | 13.8 / −61 | 13.5 / −64 | 18.0 / −83 |
| SPY | 0.02% | 3.5 / −36 | 4.2 / −33 | 4.8 / −39 | 10.0 / −55 |
| QQQ | 0.02% | 5.3 / −48 | 5.7 / −40 | 5.9 / −49 | 9.6 / −83 |
| IWM | 0.02% | 2.1 / −40 | 3.6 / −32 | 4.6 / −30 | 7.6 / −59 |

**21 surviving coins, medians, 120-bar warm-up:**

| cost/side | after-tax CAGR: immediate / split / confirm5 / B&H | Sharpe_xs | max DD | split vs immediate |
|---|---|---|---|---|
| 0.15% | 22.7 / 25.7 / 21.1 / 10.8 | 0.74 / 0.77 / 0.67 / 0.58 | −74 / −71 / −79 / −94 | better after tax on 14/21 (median +2.1 pts); shallower DD on 17/21 |
| 0.95% | 12.0 / 18.4 / 15.7 / 10.8 | 0.54 / 0.63 / 0.58 / 0.58 | −80 / −78 / −84 / −94 | better on 16/21 (median +4.5 pts) |

A 200-bar warm-up gives the same paired picture (14/21 and 16/21). Its medians are 24.2 / 22.6 / 16.6 after tax at
0.15%, so immediate's median is higher there.

**Crypto top-20 basket incl. dead coins, 2019-2026 (survivorship-free):**

| construction, cost | after-tax: immediate / split / confirm5 / B&H | Sharpe_xs | max DD |
|---|---|---|---|
| held, study costs | 37.3 / 34.9 / 29.9 / 18.1 | 1.14 / 1.08 / 0.93 / 0.61 | −51.0 / −49.1 / −51.1 / −87.7 |
| daily, study costs | 33.5 / 29.6 / 23.9 / 13.1 | 1.07 / 0.98 / 0.81 / 0.56 | −50.3 / −48.6 / −59.6 / −90.8 |
| held, 0.95% | 26.5 / 26.8 / 24.7 / 18.1 | 0.91 / 0.89 / 0.81 / 0.61 | −56.9 / −53.6 / −56.6 / −87.7 |
| daily, 0.95% | 22.2 / 21.4 / 18.5 / 13.1 | 0.82 / 0.78 / 0.68 / 0.56 | −57.3 / −54.2 / −63.7 / −90.8 |

**Paired tests** (one-sided p that the first mode is better; held basket at study costs):
- split vs immediate: ΔSharpe −0.059, p 0.79. Not significant either way.
- split vs confirm5: +0.146, p 0.027.
- confirm5 vs immediate: −0.205, p 0.90.

**Reading:**
- Split is never the worst mode for crypto and usually has the shallowest drawdown.
- At Robinhood-like costs it ties or wins: turnover is what costs, and split's orders are half-size.
- Immediate leads by 2-4 points a year in the strictest test, within noise.
- That is why split became the crypto default.
- Among the three single-coin runs, ETH is the exception: confirm5 led at both costs. After tax at 0.15% it was 7.1
  points ahead of immediate and 1.6 ahead of split.
  - In the 21-coin test confirm5 was the best mode on 6 of 21 coins (8 at 0.95%), yet its median was the lowest at
    0.15%.
  - The top-20 basket incl. dead coins is worse at every delay at the 00:00 UTC close; averaged over closing hours two closes tie and
    longer delays trail at 0.15% (sections 3.1, 3.6). So single coins are not evidence for delaying crypto.
- On SPY, QQQ and IWM the ordering is confirm5 > split > immediate after tax, and every mode trails buy & hold by
  3.0-6.5 points a year.
- The data hold only about two independent crypto bear markets, so mode differences are small relative to their
  uncertainty.

### 3.3 Split mode: how long should the second half wait? [PRE-REG FAIL → keep split(5,5)]

- **Files:** `analysis_2026/SPLIT_DELAY_PREREG.md`, `analysis_2026/split_delay.py`, `analysis_2026/results_split_delay/`;
  FINDINGS 2026-10-19; HANDOFF 5.20.
- **Design:**
  - Tranche 1 is always 50% at N=1. Tranche 2 is 50% at (n_entry, n_exit), with n_entry ∈ {1,2,3,5,8,12} and
    n_exit ∈ {2,3,5,8,12,20}: 36 variants.
  - **Samples:** P1, the S&P 500 point-in-time basket 2001-2026; P2, the high-volatility fifth of it each year; P3, the
    crypto top-20 incl. dead coins 2019-2026.
  - **Procedure:** pick the in-sample best (2001-13; crypto 2019-22) and test it out of sample (2014-26; crypto
    2023-26) against split(5,5).
- **Audit:** two lenses. The rebuild found one real bug: the reality check's benchmark was split(12,20), because a
  duplicated pandas column was expanded. It was fixed and rerun; P3's p moved from 0.08 to 0.34.

| sample | in-sample best | IS Sharpe_xs best / (5,5) | OOS best / (5,5) | OOS p (Holm) | reality-check p |
|---|---|---|---|---|---|
| P1 S&P | split(8,8) | 0.456 / 0.417 | 0.475 / 0.491 | 0.77 (1.0) | 0.80 |
| P2 high-vol | split(12,8) | 0.308 / 0.271 | 0.400 / 0.433 | 0.83 (1.0) | 0.85 |
| P3 crypto | split(1,2) | 1.293 / 1.108 | 0.790 / 0.812 | 0.62 (1.0) | 0.34 |

- **The stock surface is flat around (5,5):** 28 of 36 variants are within 0.03 Sharpe.
  - Averaged across entry rows, selling after 8 closes instead of 5 was slightly better in and out of sample, by about
    0.01-0.03 Sharpe (P1 +0.019 in sample / +0.016 out; P2 +0.032 / +0.011).
  - The exploratory test of split(5,8) against split(5,5) out of sample is far from significant: ΔSharpe +0.004 (P1,
    p 0.37), −0.002 (P2, p 0.55) and +0.033 (P3 crypto, p 0.23).
  - split(5,8)'s full-sample drawdowns were about 2 points deeper.
  - The in-sample picks failed because of their 8-12-close entries, not their exits.
  - Out of sample some variants did beat (5,5) descriptively (9, 14 and 12 of 35; e.g. crypto split(8,8) 0.849 vs
    0.812), but the pick rule and the reality check found nothing reliable.
- **Crypto favours short exits in-sample** (split(1,2)), which lost out of sample.

**Reference rows** (not candidates in the decision rule, but the most useful mode comparison in the repo). Sharpe_xs;
CAGR, after-tax model (a), max drawdown; daily-rebalanced baskets; costs 0.03%/side for stocks and 0.15% for every coin
(section 3.2's basket charges BTC/ETH 0.10%, hence its slightly different P3 numbers); `results_split_delay/metrics.csv`:

| sample, window | metric | immediate | split(5,5) | confirm5 | buy & hold |
|---|---|---|---|---|---|
| P1 S&P, full 2001-26 | Sharpe_xs | 0.352 | 0.444 | 0.515 | 0.515 |
| | CAGR / after tax | 4.99 / 3.27 | 5.83 / 3.82 | 6.62 / 4.33 | **10.90 / 10.01** |
| | max DD | −33.8 | −28.0 | **−22.5** | −58.2 |
| | orders/yr | 13.8 | 20.7 | 7.0 | |
| P1 S&P, OOS 2014-26 | Sharpe_xs | 0.417 | 0.491 | 0.536 | **0.579** |
| P2 high-vol, full | Sharpe_xs | 0.216 | 0.328 | **0.426** | 0.393 |
| | after tax / max DD | 2.67 / −47.7 | 3.83 / −41.1 | 4.91 / −36.7 | 8.90 / −75.8 |
| P2 high-vol, OOS | Sharpe_xs | 0.334 | 0.433 | 0.512 | 0.512 |
| P3 crypto, full 2019-26 | Sharpe_xs | **1.071** | 0.976 | 0.812 | 0.559 |
| | after tax / max DD | **33.4** / −50.3 | 29.5 / −48.6 | 23.9 / −59.6 | 13.1 / −90.8 |
| P3 crypto, OOS 2023-26 | Sharpe_xs | 0.828 | 0.812 | 0.737 | 0.482 |
| P3 at 0.95%/side, full | Sharpe_xs / after tax | **0.820 / 22.2** | 0.779 / 21.4 | 0.680 / 18.5 | 0.559 / 13.1 |
| P3 at 0.95%/side, OOS | Sharpe_xs / after tax | 0.519 / 9.9 | 0.566 / 12.9 | **0.572 / 14.0** | 0.482 / 12.6 |

Held baskets give the same Sharpe_xs orderings of the three modes; for example, P1 held full is 0.324 / 0.422 / 0.493
/ 0.490. After tax they can differ: at 0.95% out of sample, the held crypto basket puts buy & hold first (17.1 vs
confirm5 16.6, split 15.1, immediate 12.1). In the daily basket split and confirm5 edge past it (12.9 and 14.0 vs
12.6), because daily rebalancing depresses buy & hold.

**Reading:**
- On stocks the N=1 first tranche is what holds split back: 100% at N=5 beats every split variant on Sharpe_xs.
  - It does not beat all of them on return. In P1's full sample split(1,20) makes 6.75% CAGR / 4.43% after tax vs
    6.62% / 4.33%, at a −42.4% vs −22.5% drawdown.
- On crypto the order reverses: immediate ≥ split > confirm5.
- Out of sample, crypto immediate and split are about tied. At 0.95% out of sample, the delayed modes edged ahead
  at the 00:00 UTC close; averaged over closing hours immediate and split tie and confirm5 is behind (section 3.6).

**Split surface, tranche 2 (`results_split_delay/surfaces.csv`):** Sharpe_xs, full sample, daily basket. Rows are
n_entry; columns are n_exit 2 / 3 / 5 / 8 / 12 / 20.

| n_entry | P1 S&P | P3 crypto |
|---|---|---|
| 1 | 0.372 / 0.401 / 0.417 / 0.448 / 0.439 / 0.433 | 1.074 / 1.058 / 0.964 / 0.977 / 0.975 / 0.866 |
| 5 | 0.390 / 0.424 / **0.444** / 0.458 / 0.441 / 0.443 | 1.030 / 1.023 / **0.976** / 1.002 / 0.995 / 0.883 |
| 8 | 0.396 / 0.427 / 0.448 / 0.460 / 0.447 / 0.436 | 1.061 / 1.052 / 1.005 / 1.019 / 0.993 / 0.906 |

### 3.4 Asymmetric full-position delays (buy fast / sell slow and the reverse) [CHAT]

These were reported in chat in an earlier session from the flip-delay basket machinery. They are not in a committed
results file. The 5/5 and immediate rows match `results_delay/baskets.csv` exactly, so the construction is the same:
daily-rebalanced equal weight, Sharpe on total returns.

| rule (full position) | Sharpe | CAGR | max DD |
|---|---|---|---|
| S&P basket 2001-2026: buy after 1 close, sell after 8 | 0.63 | 8.2% | −41% |
| S&P basket: buy after 8, sell after 1 | 0.69 | 4.1% | −10% |
| S&P basket: 5 / 5 (confirm5) | 0.70 | 6.6% | −22% |
| crypto top-20 basket: immediate (1 / 1) | 1.14 | 48.7% | −50% |
| crypto top-20 basket: buy after 1, sell after 3 | 1.07 | 51.4% | −63% |

**Reading:**
- Buying fast and selling slow on stocks keeps more upside (CAGR closer to buy & hold) at the price of much deeper
  drawdowns.
- Buying slow and selling fast is nearly all risk reduction.
- 5/5 has the best Sharpe of the three.
- On crypto a short exit delay adds a little CAGR, with a deeper drawdown and lower Sharpe. That is consistent with the
  audited mechanism ("exit-only delay roughly neutral for crypto").
- None of this was pre-registered. A test of an asymmetric rule needs its own pre-registration.

### 3.5 Combined answer and what runs live

| | stocks / ETFs | crypto |
|---|---|---|
| Best mode on the evidence | **confirm5** (wait 5 closes in and out) | **immediate or split** (statistical tie). confirm5 is the worst mode at study costs; at ~0.95% the ranking is mixed |
| Why | Stock flips are false twice as often (10-13% reverse within 4 bars); a delay filters them | Crypto flips are rarely false (5-6%), and the big runs start right after the flip |
| Strength of evidence | Pre-registered pass on the S&P basket (p ≤ 0.009). ETFs pass the sign test (10/13, p 0.046) but are fragile (joint bootstrap p 0.06-0.10). The split study's reference rows reproduce the S&P result and add a 2014-26 out-of-sample window and the high-vol fifth (descriptive, not tested) | Pre-registered fail for delaying (basket worse at every N at study costs at the 00:00 UTC close; on average over closing hours N=2 ties); split vs immediate p 0.79 |
| Versus buy & hold | Still loses on CAGR and after tax: S&P basket 6.6% vs 10.9% pre-tax; after tax 4.3% vs 10.0% (model a) or 4.3% vs 7.2% (model b). S&P basket: about equal Sharpe_xs (0.515 vs 0.515; 0.70 vs 0.60 on total returns) at well under half the drawdown (−22.5% vs −58.2%). ETFs keep a median of about 57% of buy & hold's drawdown (34-96%) and beat its Sharpe_xs on only 4 of 13. A risk reducer. | Full sample at study costs: beats buy & hold before and after tax in the baskets, with drawdowns about 50% vs 88-91%. At ~0.95% in the 2023-26 out-of-sample window, every mode trailed buy & hold after tax in the held basket (12.1 / 15.1 / 16.6 vs 17.1) |
| Live setting | `confirm5` (switched from split on 2026-10-20) | `split` |

**Notes:**
- The public example config (`agentic/config.example.json`) still defaults every class to `split`. `HANDOFF.md`
  section 8 describes that default.
- The user switched the live sleeve's stocks to confirm5 on 2026-10-20, following the evidence in HANDOFF 5.15 and
  5.20. HANDOFF section 8 records this too; the live config itself is private.
- **Why TradingView and the system can disagree on a stock.** TradingView's Supertrend(2,10) is the old line at N=1.
  The system's stocks run at N=5.
  - So TradingView can say "close long" while the system still holds, or even buys on a 5-close confirmation from
    days earlier.
  - The digest's distance column is measured from the N=1 line, so it can show price below the line during a
    confirm5 long.
  - This happened in November 2026.
  - An idea offered but **not** tested: skip confirm5 entries when N=1 has already turned red again.
- **TradingView strategy-tester pitfalls** seen when the user compared results:
  - The built-in tester's default order size (a percentage of equity, e.g. 15%) and long/short setting can make its
    return look very different from a long-only, 100%-invested backtest.
  - With 100% sizing, an opening gap can skip an entry.
  - Compare like with like before concluding the indicator "underperforms".

### 3.6 Shorter bars with more confirmation (`timeframe.py`) [PRE-REG: 18 of 19 tests FAIL, all 16 of the old line among them; 1 LEAD, on a stand-in for the new line]

**Question (user, December 2026).** Was the MoneyLine ever tested on 4-hour or 1-hour bars, and would a shorter bar with more
verification of the move help? Before this study only daily and weekly bars had been tested, plus one 4-hour side test
(section 7.3).

**How to read the figures.** They are Sharpe ratios of an equal-weight basket of the year's members, rebalanced daily, not of a single
coin or stock. Hourly bars, orders at the next hour's open. N closes: the colour changes after N closes in a row beyond the line;
one colour change is one order. Audited twice; all registered tests and the main tables were rebuilt with independent code.
- **Crypto:** the yearly top 20 incl. dead coins, 2019-01 to 2026-11, 0.15% per side.
- **Stocks:** each year's 20 largest US companies, 2016-01 to 2026-11, 0.03%, no dividends. Only 170 of 220 company-years: the data
  connector has a daily limit. The missing companies are the weaker ones, so the levels are too high. On daily bars for all
  220 the live rule (five closes) has 0.66 at the 16:00 close (0.79 here) and buy & hold 0.72 (0.85 here).
- **ETFs:** 13, same window and cost.

| test | candidate | benchmark | Sharpe | gain | p | gain, averaged over closing hours |
|---|---|---|---|---|---|---|
| U1 | best of 41 crypto rules in 2019-22 (6h, 12 closes), tested 2023-26 | daily, 1 close | 0.57 vs 0.74 | −0.17 | 0.87 | −0.26 |
| U2 | 4h, 6 closes | daily, 1 close | 0.72 vs 1.03 | −0.31 | 0.98 | −0.29 |
| U3 | 1h, 24 closes | daily, 1 close | 0.51 vs 1.03 | −0.52 | 1.00 | −0.46 |
| U4 | best of 21 stock rules in 2016-20 (1h, 70 closes), tested 2021-26 | daily, 5 closes | 0.76 vs 0.68 | +0.08 | 0.29 | +0.03 |
| U5 | stocks, 1h, 35 closes | daily, 5 closes | 0.65 vs 0.79 | −0.14 | 0.84 | −0.22 |
| H1 | daily line flipped by 4 hourly closes | daily, 1 close | 1.03 vs 1.03 | −0.00 | 0.50 | +0.03 |
| H2 | 24 daily lines, one per closing hour | daily, 1 close | 0.98 vs 1.03 | −0.05 | 0.86 | +0.01 |
| H3 | a third each 4h, 12h, daily | daily, 1 close | 0.92 vs 1.03 | −0.11 | 0.93 | −0.09 |

- p tests only "better": a p near 1 means the rule did worse.
- The tests use daily bars that close at 00:00 UTC (crypto) and 16:00 New York (stocks). That is a lucky hour for the crypto rule (1.03,
  average over 24 hours 0.97) and an unlucky one for five closes on stocks (0.79, average over seven hours 0.87). The tables below use
  the averages, so the same rule shows two figures.
- The other eight tests of the old line fail too: four rules traded only in New York hours on coins other than BTC, ETH and SOL
  (A1-A4), distance and volume checks (B1, B2; the hourly stock volume covers only 6-7% of the market), and "hold only while a short
  bar agrees with the daily line" on stocks and ETFs (C1, C2).

**By bar size.** Crypto: averaged over closing hours. Stocks: only the daily bars are averaged. A half session is the 4-hour bar on
stocks (09:30-13:30, 13:30-16:00).

| crypto, after 0.15% | 1h | 2h | 4h | 6h | 8h | 12h | 1 day | 2 days | 1 week |
|---|---|---|---|---|---|---|---|---|---|
| 1 close | −0.70 | −0.03 | 0.41 | 0.62 | 0.71 | 0.81 | **0.97** | 0.81 | 0.41 |
| a full day of closes | 0.51 | 0.61 | 0.68 | 0.76 | 0.79 | 0.87 | 0.97 | | |
| best number of closes (hindsight) | 0.59 (72) | 0.68 (36) | 0.80 (18) | 0.85 (12) | 0.88 (9) | 0.91 (4) | 0.98 (2); 0.90 (3), 0.83 (5) | | |

| stocks, after 0.03% | 1h | 2h | half session | 1 day |
|---|---|---|---|---|
| 1 close | 0.70 | 0.66 | 0.66 | 0.70 |
| a full day of closes | 0.30 | 0.45 | 0.55 | 0.70 |
| best number of closes (hindsight) | 0.88 (70) | 0.81 (40) | 0.79 (20) | 0.87 (5) |

- **What can be claimed.** No short bar is ahead by more than luck. On crypto 1h and 2h bars with few closes are clearly worse than daily
  bars; 4h bars with one close very probably too (corrected p 0.07), and with 6 to 18 closes they trail by 0.29 to 0.17, which could be
  chance; 6h to 12h bars with confirmation cannot be told apart from daily bars. On stocks 1h bars with ten sessions of closes tie. On
  ETFs half sessions with 20 closes beat daily bars with five closes (0.46 vs 0.34, adjusted p 0.54), only before 2021, and not daily
  bars with eight (0.46). Only gains of about 0.5 or more would show reliably, so a small edge is not excluded.
- **BTC and ETH alone:** 12h bars with two closes are level with daily bars (New York hours: 1.19 vs 1.06 since 2019, 0.88 vs 0.92 since 2023).
- **Losing trades, crypto, first close** (share that lose after costs; average trade before costs, simple / compounded; a round trip costs
  0.30%): 1h 67%, +0.12% / −0.01%; 4h 65%, +0.80% / +0.21%; 12h 62%, +3.52% / +1.34%; daily 57%, +10.75% / +4.19%. Quick reversals (within 4
  bars, the "false flips" of section 3.1) are 5-6% on every bar size.
- **Hourly stock bars with one close** look best before costs (0.96, against 0.81 for daily bars with five closes at 16:00 and 0.89 on
  average). But they had no lead in 2016-20, trail on ETFs even before costs, and need costs below 0.01-0.02% per side with 92 orders a year.
- **On stocks the daily rule itself trails buy & hold:** 10.0% vs 18.2% a year, drawdown −17% vs −31%. The study compares time frames; it is
  no evidence for trading the rule on stocks.
- **Why: speed, not bar size.** The best crypto rules place about 8 to 20 orders per coin and year; the old line on daily bars places
  13. In one auditor's grid of 567 settings the best one on every bar size from 1 hour to 1 day scored 0.97 to 1.00 at 11 to 14 orders a
  year. Slowing down the old narrow line only with more closes does worse than a wider line at the same speed.
- **Wider search by the auditors** (one auditor each, run once, scripts not in the repo): 7,781 short-bar rules on crypto and 11,828 on
  stocks and ETFs. Two crypto picks from 2019-22 stayed ahead in 2023-26, not by more than luck given the size of the search: daily and 8h
  both green (+0.27, p 0.55 over all rules), and on BTC, ETH and SOL in New York hours 12h bars plus a price above its level 30 days
  earlier (+0.30 on average, p 0.19-0.54). On stocks and ETFs nothing held up.
- **Near miss: hold only while daily AND 4h (6 closes) are both green** (A4; coins other than BTC, ETH and SOL). It fails as registered
  (+0.08, p 0.24). Averaged over closing hours it kept the return and cut the drawdown from −57% to −43%, but p is 0.30-0.51 after allowing
  for its choice among 11 rules. It loses at 0.95% per side, has trailed the daily rule on BTC, ETH and SOL since 2023, and the same idea
  failed on the untouched stocks and ETFs.
- **LEAD (D1): a slow stand-in for the new line** (ATR 50 × 5.0, five closes) scores 0.97 on 4-hour and 0.53 on daily crypto bars (p 0.02-0.06,
  Holm 0.06-0.17). The cause is speed: 15 colour changes a year against 3; at the same speed both bar sizes score about the same. Its
  other two tests fail: on 4h bars it only ties with the old line on daily bars (D2), on daily bars it is far behind it (D3). The lead is
  weaker with a similar setting (+0.26, p 0.11-0.16) and not visible on Bitcoin alone or on stocks. No reason to switch charts.
- **Order timing.** For coins traded directly the one-close rule keeps 0.97 for orders 0 to 12 hours after the daily close; 0.96 at 24 hours,
  0.89 at 48 and 0.80 at 72. At 12 hours split loses 0.01, five closes 0.03, and the average worst drawdown is 3 points deeper.
- **Waiting for more closes on daily crypto bars, averaged over closing hours** (gain over one close, none significant): at 0.15% per side
  2 closes +0.01, 3 closes −0.07, 5 closes −0.14, split −0.03; at 0.95% +0.06, +0.01, −0.02 and +0.02. So `split`, the live setting, holds up.

---

## 4. Joining a green run late

### 4.1 By bars since the flip (crypto; the Aug 2026 study as corrected in the 2026-10-13 audit; `supplementary.py late_entry_geo()`)

Pooled geometric mean of the remaining return, with the exit at the red-flip close:

| coin | at flip | day 1-20 | day 21-50 | day 51+ (runs) |
|---|---|---|---|---|
| BTC | 8.3% | 7.6% | 7.4% | 12.0% (7) |
| ETH | 10.2% | 8.1% | 4.9% | −3.2% (7) |
| SOL | 6.3% | 7.0% | 4.2% | 7.1% (1) |
| BNB | 21.0% | 23.7% | 26.5% | 20.1% (7) |
| ZEC | 4.3% | 2.6% | 14.1% | 18.0% (4) |

Entering within about 3 weeks of the flip earns about the same as entering on it. An earlier claim that late entry is
*better* was wrong [SUPERSEDED]: it measured exits one bar early.

### 4.2 By rise since the flip (2026-10-19) [EXPLORATORY]

- **Files:** `analysis_2026/results_late_entry/`.
- **Universe:** 21 coins, 13 ETFs, 293 sampled S&P stocks.
- **Method:** decide at close d, buy at the next open, sell at the open after the red-flip close.
- **Measure:** pooled geometric mean per trade, with run-clustered 95% CIs. Entries 1-20 bars after the flip are
  bucketed by the rise since the flip close.

| rise since flip | crypto | stocks |
|---|---|---|
| at the flip (bar 0) | 3.58% | 0.40% |
| ≤ 0 | 1.98% | 0.44% |
| 0-5% | 2.18% | 0.38% |
| 5-10% | 2.95% | 0.25% |
| 10-20% | 4.33% | 0.30% |
| 20-35% | 6.78% | 1.02% |
| 35-50% | 8.74% | 2.94% |
| > 50% | 12.11% [−2.22, 28.54] | −3.28% [−5.97, −0.52] |

**Crypto: no penalty for bigger rises, but no reliable premium either.**
- Without each bucket's 10 best runs, the 10-50% buckets earn 1.1 / 0.7 / −0.6%, against 1.6% for flip-day entries
  without their own 10 best runs (3.58% with them).
- Only 11 of 21 coins show the higher means individually.
- Under N=5, and in one half of a split at 2021, some buckets fall below the flip.
  - The sources disagree on which half: FINDINGS says after 2021, while `agentic/README.md` says the 10-20% bucket was
    below the flip before 2021.
  - The re-check tables behind both are not committed.

**Stocks: more than 50% up was worse, but fragile.**
- In an independent re-check split at 2021 (tables not committed), the interval crosses zero in both halves:
  −2.8% [−5.6, 0.2] before and −5.3% [−12.4, 2.3] after.
- It also crosses zero without the 3 worst runs: −2.4% [−5.0, 0.3].
- The committed era table, split at the median flip date (2009-05-26), gives −2.2% [−5.8, 1.4] before and
  −4.7% [−8.8, −0.5] after.
- At N=5 the sign flips (+2.5%).

**More than 20 bars after the flip:**
- Stocks are clearly weaker: −0.39 log points [−0.54, −0.24].
- ETFs are weaker, but not significantly.
- Crypto pooled is not weaker (3.9% vs 3.6%), but it is weaker per coin (14 of 21) and negative without the 3 best runs.

**Live defaults:** `join_recent` with `max_join_bars` 20 and `max_join_rise_frac` 0.50. These are risk controls.
- The rise cap blocks 3% of crypto entries and 0.2% of stock entries.
- A tighter cap (0.10-0.20) would have blocked 14-26% of crypto entries, which averaged 6-8%.
- The crypto entries the cap blocks earned more on average than those it allows (12.1% vs 3.1% per trade).
  - Only 96 crypto runs ever reached the cap, and a few huge ones among them carry that mean.
  - It falls to 6.9% without the single best run and to 1.6% without the best three.
- **The cap applies to every tranche**, including the 5-close tranche of `split` and `confirm5`. At N=5 the evidence
  points the other way:
  - Stocks: entries more than 50% up earned +2.5% per trade [−6.1, 11.9] (104 runs), against 1.3% at the flip.
  - Crypto: +27% [−2.6, 66] (46 runs), against 5.3%.
  - Both intervals include zero.
- Whether the cap should apply only to N=1 tranches is an open decision (`agentic/README.md`). It matters because
  stocks run confirm5 live.

---

## 5. Crypto results in detail

### 5.1 Daily signal vs buy & hold (Aug 2026; `run_full.py`, `supplementary.py`)

Conventions: same-bar close fills at 0.15%/side; TradingView exports for BTC, ETH, SOL, BNB and ZEC (BTC from 2015-07,
ETH 2016-05, BNB 2017-07, ZEC 2019-03, SOL 2021-06).

| coin | signal total | B&H total | signal DD | B&H DD | Sharpe | trades | CAGR edge (pts) |
|---|---|---|---|---|---|---|---|
| BTC | 40,688% | 28,427% | −55.0% | −83.8% | 1.4 | 75 | +5.5 |
| ETH | 128,237% | 18,003% | −58.1% | −94.0% | 1.4 | 72 | +35.1 |
| SOL | 1,133% | 226% | −67.3% | −96.3% | 1.1 | 39 | +37.0 |
| BNB | 805,945% | 596,293% | −59.8% | −80.3% | 1.5 | 47 | +8.8 |
| ZEC | 1,139% | 1,379% | −87.8% | −94.3% | 0.8 | 54 | −3.4 |

- **Next-bar fills** erase BTC's return edge (65.3% vs 66.4% CAGR) and turn ZEC's positive. The drawdown advantage
  remains on all five.
- **BTC's edge is mostly risk reduction:** 1.43× terminal wealth, but 29 points less drawdown. ETH and SOL are the
  real return stories.
- **The edge is mostly bear-market avoidance.** ETH's sits in 2017-19 and SOL's in 2022.
- **Since 2022 at 0.15%:** the signal beats buy & hold on ETH (+26% vs −33%), SOL (+249% vs −46%) and BNB (+38% vs
  +35%), roughly matches BTC (+60% vs +67%), and trails ZEC.
- **Since 2024** (about 20 trades per coin) the answer depends on execution: the same-bar 0.15% version trails buy &
  hold on 4 of 5, while the weekend-aware ETF proxy beats it on BTC, ETH and SOL and trails BNB and ZEC. This window
  cannot separate weakness from noise.
- **Trade profile:**
  - about 7 trades per coin per year; win rate 39-53%
  - median losing trade −6% (BTC) to −12% (ZEC); median of all trades −4% to +1%
  - worst trade −20% (ETH) to −43% (ZEC)
  - returns come from a few large winners
- **Profit factor:** 3.4-16 on crypto daily, against 1.3-2.0 on equity indices.

### 5.2 Daily beats weekly on crypto

Weekly loses to buy & hold on 4 of 5 coins: BTC 8,206% vs 33,628%; ETH 10,873% vs 20,892%; BNB 29,440% vs 89,665%;
ZEC −3%. Only SOL wins, on just 4 weekly trades (the five coins have 4-13 weekly trades each).

### 5.3 Costs, vehicle and tax (`costs.py`, `gate.py`)

CAGR edge vs buy & hold in points, full history; buy & hold pays the cost once.

| coin | 0.15% | 0.95% (Robinhood direct) | spot-ETF proxy, next / 2nd NYSE session, 0.02% | after tax via ETF (35%/20%) |
|---|---|---|---|---|
| BTC | +5.5 | **−12.2** | −3.1 / −0.2 (DD −69% vs −84%) | **−14.3** |
| ETH | +35.1 | +13.5 | +39.0 / +25.0 | +21.7 |
| SOL | +37.0 | +18.4 | +42.4 / +35.7 | +26.6 |
| BNB | +8.8 | **−12.7** | −0.4 / −2.7 | −25.2 |
| ZEC | −3.4 | −18.9 | +2.3 / −28.3 | −8.0 |

- **At 0.95% since 2022,** only SOL clearly survives: ETH is +1.4, and −2.7 since 2024.
- **The ETF proxy** uses each coin's own history, since real spot ETFs exist only from 2024-25. It waits for NYSE
  sessions. An earlier proxy that also traded on weekends is superseded.
- **Gate verdicts** (`gate.py`, `results_gate.csv`):

  | asset | spot-ETF route | direct crypto (~0.95%) |
  |---|---|---|
  | ETH | TRADE | NO-SIGNAL (fails the era test) |
  | SOL | PROBATION (≤ 10%, too little history) | PROBATION |
  | BTC, BNB, ZEC | NO-SIGNAL: hold or skip | NO-SIGNAL |

  The daily signal on SPX, NDX, IWM, COIN, TSLA, HOOD and CRCL is NO-SIGNAL as well.

### 5.4 Why it works on crypto and not on stocks; small coins (`altcoins.py`) [Q1/Q2 PRE-REG: both NO]

- **Data:** 581 Binance USDT coins 2019-2026, delisted ones included, ranked into volume tiers each year.
- **Mechanism:**
  - The signal beats holding in about 97% of asset-years that fall more than 60%.
  - It beats holding in only 22-41% of rising crypto years and 6-23% of rising stock-years.
  - 37% of coin-years fell more than 60%; only 1.8% of S&P stock-years did. 89% of stock-years sit between −30% and
    +100%, where the signal lags.
  - So it is crash insurance plus partial trend capture, and it pays only where crashes are common.
- **Q1, "the edge grows as coins get smaller": NO.**
  - The signal beats holding the same coins in every tier (72/72 variants), but the edge comes from the 2022 and 2025
    crash years.
  - There is no consistent size gradient.
- **Q2, "a small-coin signal basket beats large coins and BTC after tax": NO, in effect.**
  - Small coins lost money even with the signal over 2022-25 (−7.6%/yr after tax).
  - The positive 2019-25 small-coin figure rests on one coin (DENT 2021) and January starts.
- **BTC held vs signal baskets of altcoins depends on the window.**
  - BTC wins after tax for 2022-25: 14.3 vs 5.5 (top-10 basket) and 11.0 (coins ranked 11-30).
  - January-start windows ending 2022-24 had the large-coin signal baskets 20-60 pts/yr ahead of BTC.

### 5.5 Sizing (`portfolio.py`)

ETF route, pre-tax, total crypto capped at 60% (CAGR / max DD):

| basket | buy & hold | signal, full size | fixed 25% | 2.5% ÷ (1.5×distance) |
|---|---|---|---|---|
| ETH+SOL 2021+ | 17.7 / −91 | 49.6 / −60 | 31.7 / −37 | 15.7 / −19 |
| BTC+ETH 2016+ | 64.8 / −91 | 89.4 / −60 | 48.9 / −36 | 30.8 / −22 |

- Sizing changes how much risk you take, not how good the trade is.
- Prefer a fixed fraction; distance-based sizing is no better.
- When a personal stop and the line disagree, change the size, not the stop.

---

## 6. Stocks, ETFs and indices

### 6.1 Indices and single stocks (Aug 2026; `run_stocks.py`, `gate.py`)

| | daily signal (raw) | B&H (raw) | weekly signal (dividends + cash yield) | B&H (adj.) |
|---|---|---|---|---|
| SPX | 3.3% | 12.8% | 8.3% (DD −38.9%) | 10.0% (DD −55.0%) |
| NDX | 8.7% | 18.7% | 13.1% (DD −52.2%) | 15.2% (DD −82.3%) |
| IWM | 3.4% | 10.0% | 5.3% (DD −36.2%) | 8.6% (DD −57.7%) |
| TSLA | 21.1% | 42.3% | 21.4% | 41.4% |

- **Daily on indices:** 32-45% of trades end within ±2% and the profit factor is 1.3-2.0. Never trade it.
- **Weekly as crash insurance** (`gate.py`, same-week and next-week fills):

  | index | CAGR given up / yr | drawdown saved | qualifies? |
  |---|---|---|---|
  | SPX | 1.7-1.9 pts | 16-21 pts | yes |
  | NDX | 2.1-2.9 pts | 30-36 pts | yes |
  | IWM | 3.3-4.1 pts | 16-21 pts | no |

  It helped in the dot-com crash and the GFC, was too slow for Covid, and cost 10-20 points in the 2025-26 rally.
- **TSLA:** bad on both timeframes. Half the compounding is surrendered for 6-10 points of drawdown (10 daily, 6-8
  weekly), because its returns come in short bursts.
- **COIN weekly:** 15.1% vs −4.0% CAGR, but on 6 trades; next-bar fills cut it to 4.7%.
- **HOOD daily:** 18.2% vs 16.7%, but 5.6% with next-bar fills.
  - The daily edge is 2 trades out of 28: the total return falls from 196% to −23.4% without the top 2.
  - The "daily AND weekly" variant's 28.4% CAGR (15 trades) leans on two trades as well: 244.5% total return, 21.3%
    without its top 2.
  - Same-bar vs +1-bar fills differ by about 100 points of total return.
- **CRCL:** only 4 closed daily trades.
- **All of COIN, HOOD and CRCL fail the history test.**
- **Survivorship caveat:** every single asset tested was chosen after the fact and still exists.

### 6.2 Stock baskets picked by past indicator fit (`screener/strictness.py`, `screener/selection.py`) [PRE-REG FAIL]

- **Method:**
  - S&P 500 members are scored on 5 years of past indicator "skill" (drift-neutral timing value).
  - Baskets from the top 5 to all stocks are traded for the next 3 years, walk-forward.
  - Fills at the next open, 0.03% cost, cash or SPY while red, tax 35%/20%.
- **Development 2005-2022:**
  - SPY held made 7.45%/yr after tax.
  - Skill top 5 made 7.63 and skill > 10 made 7.41, each beating SPY in only 3 of 6 windows.
  - Top 20 made 4.6, all stocks 3.2, "decent fit" (skill > 0 / > 5) 3.7, strict-gate style 1.6, random 2.2-3.6.
- **Pre-registered rule: no level qualifies.**
- **Follow-up H2** (SPY while red, skill > 10):
  - It passed development (+1.8) and the holdout 2023-01 to 2024-04 (+0.5).
  - It then **failed forward**, 2025-01 to 2026-10 (−4.6).
  - On the point-in-time data with dead companies, every park=SPY level lost in the full 2023-2025 holdout (H2 made
    12.1 vs SPY's 18.8).
- **Selection is real but small and fragile:**
  - p ≈ 0.001-0.002 vs all stocks, but 0.005-0.009 against a volatility-matched null.
  - About one big winner per window carries the top-5 lead.
  - **Only about 7% of past skill persists.** That is the slope on the qlib data (0.074). On the point-in-time data it
    is 0.143, but only the top bin kept positive future skill.
  - High-volatility and deep-drawdown selectors with no backtest did as well.
- **The average S&P 500 stock** loses about 2.2%/yr of timing skill to the indicator.
- **Scanner** (`screener/scan.py`): it matches TradingView on every IWM date 2012-2025. It is for information only.

---

## 7. Add-ons to the indicator that were tested and rejected

### 7.1 Confirmation filters (Aug 2026; `confirmation.py`)

Pooled over 287 crypto entries (BTC, ETH, SOL, BNB, ZEC):

| confirmation | entries | P(gain > 0) | mean return | geometric gain per trade |
|---|---|---|---|---|
| none (flip) | 287 | 46.7% | 24.7% | 9.73% |
| breakout_20 | 247 | 48.2% | 24.7% | 11.41% |
| breakout_50 | 170 | 51.8% | 28.2% | 12.70% |
| weekly green | 153 | 53.6% | 30.4% | 12.89% |
| squeeze | 171 | 44.4% | 22.8% | 8.62% |
| retest_5pct | 184 | 34.8% | 11.8% | 4.16% |

- **Good filters raise the hit rate and the per-trade gain, but they cut the trade count, so total return falls.**
- Requiring daily AND weekly green gives up 86% (BTC), 83% (ETH), 98% (BNB), 45% (SOL) and 30% (ZEC) of terminal wealth.
- **Squeeze filters skip the monster runs** (the biggest missed run was +1,216%). Retest is the worst filter.
- **Under leverage, breakout confirmation buys headroom:** survivable leverage rises from 2.34x to 3.88x.
  - But at 20% sizing per trade, so that a wipeout is survivable, the baseline wins at every leverage.
  - The agentic account has no leverage anyway.

### 7.2 ATR stop-losses on top of the indicator (Oct 2026; `stops.py`, `run_stops.py`)

Median CAGR edge vs the indicator alone across 5 coins (coins improved / 5):

| variant | stop on daily close | resting order (w=0.4) | close, 2022+ |
|---|---|---|---|
| fixed 1.5×daily ATR, no re-entry (Ivan's rule) | +2.1 (3/5) | −2.7 (2/5) | +4.1 (5/5) |
| fixed 1.5×daily + buy back above entry | +1.8 (4/5) | +1.8 (4/5) | +2.7 (5/5) |
| trailing 1.5×daily ATR | **−37.5** | **−39.0** | −3.3 |
| fixed 1.5×weekly ATR | 0.0 | 0.0 | 0.0 |
| trailing 1.5×weekly ATR | −20.7 | −12.8 | 0.0 |

- A resting order with a wider wick allowance (w=0.6) does worse still: trailing 1.5×daily ATR −53.8, the fixed daily
  variants −4.9 and −4.5.
- The line already sits about 2.4 daily ATR below the close at a flip, so a 1.5×ATR stop is a tighter copy of it.
- 1.5×weekly ATR is wider than the line, so it almost never fires.
- Ivan's fixed stop discarded BNB's Nov-2020 run (+885% → −17%).
- **Recommendation: use the indicator alone.**

### 7.3 Leverage, tight stops, 4-hour bars, breakouts (`leverage_breakout.py`) [H1-H4 PRE-REG: H3, H4 confirmed; H1 partly; H2 failed]

- **H1, leverage on the indicator: wealth destroyed.**

  | | 1x spot | 1x perp | 3x perp | 5x perp |
  |---|---|---|---|---|
  | BTC final multiple | 12.4 | 7.0 | 1.9 (DD −97%) | liquidated |
  | ETH final multiple | 20.1 | 9.4 | 1.9 (DD −98%) | liquidated |

  - Across 20 coins, 3x blows up 85% of sub-accounts and 5x 100%.
  - H1's Sharpe clause is not met for ETH at 3x: Sharpe barely moves with leverage, and the damage shows in wealth and
    blow-ups.
  - Kelly-optimal leverage is ≤ 1.85 on every coin (median 0.77). The mechanism is volatility drag.
  - Perpetual funding makes even 1x perps lag spot by about 8-12 pts/yr.
- **H2, breakout expectancy: positive raw, but it fails the pre-registered bar.**
  - BTC+ETH misses t ≥ 2 (BO20 t 1.96, BO55 t 1.58); the other coins pass only on a naive t.
  - Excluding the top 5% of trades makes every crypto system negative; 2020-21 carries everything.
  - Turtle/Donchian breakouts are not better than the indicator: BO20 minus the indicator on BTC+ETH has a paired
    monthly t of 0.07, with 82-85% overlap in days held.
- **H3, tight stops lower expectancy (confirmed).**
  - On BO20 breakout entries pooled over 20 coins: 2.5% per trade at a 0.5 ATR stop vs 9.3% at 2 ATR, with 88% stopped
    out (`results_leverage/summary.txt`).
  - FINDINGS and HANDOFF quote 2.7% / 10.3% / 89%, which the committed results do not reproduce. The conclusion is the
    same.
- **H4, 4-hour bars are worse than daily (confirmed)** for every system. The full study of bar sizes is in section 3.6.
- **The user's literal idea** (BTC breakout, tight stop, 5x):
  - 430x in-sample, from 1-3 trades.
  - 16-19 of 20 coins lost money at 5x.
  - Random entries with the same rules lost 64% of the time.
  - A lottery, not an edge.
- **ETFs:** breakouts and the indicator made 2.3-2.9% CAGR vs buy & hold 7.3% (2005-2026).

### 7.4 Other overlays

- **MoneyLine-timed 2x S&P** (P5 of the SSO study) [PRE-REG FAIL]:
  - P5 (2x with the 5-bar delay, 1963-2026): −2.05%/yr vs the S&P.
  - The 1972-2026 grid: daily N=1 at 2x made 5.1% and N=5 9.0%; weekly at 2x made 11.5% vs the S&P's 11.1%, with a
    −65% drawdown.
  - The fast ATR stop whipsaws a 2x position to death; with leverage only slow filters (150-300 days) work.
- **Volatility targeting on the crypto indicator** (S8) [PRE-REG FAIL]: ΔSharpe +0.007. The overlay barely moves the
  position.
- **Regime switching** [FAIL]. This was another Claude instance's study, on branch `claude/youthful-goldberg-31vs8h`, not
  merged; see HANDOFF 5.17.
  - **About 81% of the indicator's bull-phase losses on stocks are false breakdowns.**
    - It re-enters 2.2-2.6 ATR above the low, while price falls only a median 0.9-1.7 ATR after an exit.
    - Bull phases are 84% of S&P time.
  - **The switching rule** (hold while the regime is good, use the indicator while it is bad) fails H-B1 to H-B5:
    S&P 1963-2026 made 7.9% after tax vs 9.8% for buy & hold.
  - Hindsight regimes would add about 4 pts/yr, so the failure is in identifying the regime.
  - **Use** (HANDOFF 5.17):
    - Hold index money.
    - For drawdown control, a plain 200-day or 50-200 rule, or the switch, is cheaper insurance than the weekly
      signal, at about 1-3 pts/yr after tax.
    - Crypto: no regime filter on top of the indicator.
  - **The 200-day average beat the old MoneyLine at N=5 on the S&P, 1963-2026** (Larsson study, section 8.3):

    | | 200-day | old MoneyLine N=5 |
    |---|---|---|
    | CAGR | 10.45% | 7.70% |
    | realised after tax | 7.87% | 5.37% |
    | Sharpe_xs | 0.56 | 0.33 |
    | max drawdown | −21.5% | −26.6% |

---

## 8. Alternative strategies (not the MoneyLine)

### 8.1 Ten theory-driven strategies, S1-S10 (`theory_strategies.py`) [PRE-REG: 9 FAIL, 1 PASS that has decayed]

The test is the gain in Sharpe on returns above T-bills (Sharpe_xs) over a stated benchmark:
- stationary block bootstrap (mean block 250 days, one-sided)
- Holm-adjusted across the ten
- the gain must also be positive in the later or post-publication sub-period, after costs

| | strategy (benchmark) | Sharpe gain | p | Holm | later sub-period | verdict |
|---|---|---|---|---|---|---|
| S1 | volatility-managed US market 1927-2026 (B&H) | +0.059 | 0.040 | 0.32 | +0.049 (1976+) | FAIL |
| S2 | 10-month SMA filter 1927-2026 (B&H) | +0.082 | 0.19 | 1 | +0.014 / +0.063 (2008+) | FAIL |
| S3 | dual momentum SPY/EFA/IEF 2003-2026 (SPY) | −0.061 | 0.66 | 1 | −0.33 (2015+) | FAIL |
| S4 | low-vol fifth of the PIT S&P 500 (equal weight) | +0.054 | 0.24 | 1 | +0.022 (2014+) | FAIL |
| S5 | 12-1 momentum fifth of the S&P 500 (equal weight) | −0.001 | 0.55 | 1 | +0.052 | FAIL |
| S6 | turn of the month 1927-2026 (B&H) | +0.31 | 0.0035 | 0.032 | −0.09 (1989+), −0.42 (2009+) | FAIL (decayed) |
| S7 | Halloween Nov-Apr 1927-2026 (B&H) | +0.020 | 0.41 | 1 | −0.13 (2003+) | FAIL |
| S8 | crypto indicator × vol target (plain indicator) | +0.007 | 0.38 | 1 | −0.004 (2022+) | FAIL |
| S9 | BTC/ETH cash-and-carry 2019-10..2026-09 (T-bills) | excess +6.5%/yr, NW t 4.59 | 2e-6 | 2e-5 | +0.79%/yr (2023+) | PASS, but decayed |
| S10 | crypto 4-week momentum, top 6 of 30 (equal weight) | +0.167 | 0.11 | 0.78 | −0.11 (2023+) | FAIL |

- **Risk reducers (S1, S2, S4):**
  - They cut drawdowns: S1 −70% vs −84%, S2 −48% vs −84%, S4 −41% vs −58%.
  - They cost 0.5-1.3 pts of pre-tax CAGR. Under the conservative yearly-tax model S1 and S2 trail by about 3.5 pts
    after tax; that model is a bound for the strategies, not an estimate.
- **Turn of the month is the textbook decay case.** The TOM-day minus other-day return, in %/day:
  - +0.156 (t 7.7) in 1927-88
  - +0.087 in 1989-2008
  - +0.015 (t 0.35) in 2009-26
- **Halloween** sits in the sample it was published on.
- **S9 cash-and-carry** (long spot, short perpetual, 1.25× capital):
  - 9.8% CAGR at 1% vol.
  - 96% of the cumulative excess came in 2020-21.
  - Since 2023: +0.79%/yr, not significant. Since 2025: −1.40%/yr, significantly negative.
  - It needs daily margin checks and carries exchange-failure risk. **Do not trade it at current funding.**

### 8.2 2x S&P + gold (50% SSO / 50% GLD, "C4") and 2x S&P with a 200-day filter (`sso_gold.py`) [PRE-REG: P3 PASS, others FAIL]

| | rule | period | edge vs S&P %/yr | p | Holm | verdict |
|---|---|---|---|---|---|---|
| P1 | C4 synthetic, out of sample | 1972-2006 | +0.44 | 0.42 | 0.86 | FAIL |
| P2 | C4 synthetic | 1972-2026 | +1.35 | 0.24 | 0.86 | FAIL |
| P3 | 2x S&P while above its 200-day average, else T-bills | 1929-2026 | +3.90 | 0.003 | 0.014 | **PASS** |
| P4 | C4 with trend filters on both sleeves | 1972-2026 | +1.75 | 0.22 | 0.86 | FAIL |
| P5 | MoneyLine with a 5-bar delay, 2x | 1963-2026 | −2.05 | 0.93 | 0.93 | FAIL |

**C4 is a gold bet, not an edge.**
- It regresses as 0.99 × S&P + 0.51 × gold (R² 0.995), with alpha −0.7 to −0.8%/yr (the fund's fee and financing).
- Its edge by decade follows gold: +13.6, −6.7, −4.7, +3.8, +0.8 and +5.0 %/yr (1970s to 2020-26).
- **Break-even:** gold must beat T-bills by about 0.8-1.5%/yr. Real gold is at the 98.7th percentile of 1968-2026.
- **Actual funds 2006-2026:**

  | | CAGR | max DD |
  |---|---|---|
  | C4 | 14.5% | −48% |
  | SPY | 11.3% | −51% |
  | SSO alone | 15.5% | −81% |

- **WisdomTree GDE (90/90)** is the same gold bet. Its futures gains are taxed as ordinary income each year.

**P3 passes, but read the caveats:**
- **Headline:** 14.27% vs 9.89% CAGR over 1929-2026, with Sharpe 0.55 vs 0.42. The pre-1928 Dow gives +3.54%/yr. Real
  SSO 2006-2026 made 13.70% vs 11.26%.
- **Tradable eras are weaker.** Fresh starts give +1.78 (1975), +2.73 (1982), +2.29 (1993), +2.19 (2006) and +3.07
  (2016) %/yr, with p 0.03-0.13. **None survives the five-test Holm correction.**
- **Risk-adjusted:** the Sharpe gain since 1975 is about zero. It earns more return for more risk.
- **Costs:** before 1975 it could not be traded at these costs (no index funds or futures; commissions about 1%
  one-way). Charging 0.50% per side on the pre-1975 switches cuts the 1929-2026 edge to +1.45 (p 0.17); 1.00% makes it
  −1.02.
- **Tax, 1972-2026:**

  | tax treatment | after-tax edge |
  |---|---|
  | federal 35%/20% | +0.56 |
  | with NIIT | +0.29 |
  | with NIIT and 5% state | +0.01 |
  | with NIIT and 9.3% state | −0.23 |

- **Other sensitivities:**
  - About 6 switches a year.
  - It trailed the S&P by more than 10 points in 18 of 97 years (2022: −30% vs −18%).
  - Post-1972, every average length ≤ 130 days has a negative edge.
  - Execution timing: from 1972 only a one-day lag has p < 0.05, and 70% of the gap between lags 1 and 2 is a single
    day (1987-10-19).
- **If used at all:** in a tax-advantaged account, at a modest allocation.

### 8.3 The Larsson Line, EMA 32/58 (`larsson.py`) [PRE-REG: all 5 FAIL]

Sharpe_xs gain, Holm across five:

| test | ΔSharpe | p |
|---|---|---|
| P1 S&P 1929-2026 vs buy & hold | +0.058 | 0.24 |
| P2 S&P point-in-time basket vs EW buy & hold | +0.009 | 0.40 |
| P3 crypto top-20 basket vs EW buy & hold | +0.154 | 0.18 |
| P4 S&P basket vs old MoneyLine N=5 | +0.009 | 0.45 |
| P5 crypto basket vs old MoneyLine N=1 | −0.360 | 0.95 |

- **On stocks it is an ordinary slow trend filter.**
  - Index 1929-2026: drawdown −35% vs −84% (−41% to −53% if the fill day shifts by one or two days); CAGR 8.7% vs
    9.9%; realised after tax 6.6% vs 9.0%.
  - Since 1972 it adds nothing.
  - 32/58 sits at the 31st percentile of 4,567 EMA pairs.
- **On crypto it trails the old MoneyLine N=1.** Held baskets give −0.46, with the CI excluding 0.
- **The colour rule changes a verdict only on crypto.** On stocks the price rule mostly did worse.
  - The price-vs-both-lines variant would pass the crypto test post hoc (+0.41, Holm 0.005).
  - That pass fails with held baskets (Holm ≈ 0.08), is borderline at retail costs, and fails at 0.95%.
  - The colour rule the user's TradingView chart uses is still unconfirmed.
- **The 200-day average:**
  - It had the best Sharpe_xs and pre-tax CAGR on the 1929-2026 index (p 0.049 unadjusted).
  - It is not best after tax, nor in 4 of 5 eras.
  - It is the worst of the five headline rules on crypto.
- **Basket context** (CAGR / Sharpe_xs, both constructions):

  | basket | buy & hold | old ML N=1 | old ML N=5 | LARSSON |
  |---|---|---|---|---|
  | S&P, daily-rebalanced | 10.90 / 0.51 | 4.99 / 0.35 | 6.62 / 0.51 | 6.51 / 0.52 |
  | S&P, held | 9.95 / 0.49 | 4.68 / 0.32 | 6.43 / 0.49 | 6.46 / 0.50 |
  | crypto, daily-rebalanced | 15.25 / 0.56 | 48.72 / 1.07 | 34.59 / 0.81 | 29.60 / 0.71 |
  | crypto, held | 20.63 / 0.61 | 53.67 / 1.14 | 42.83 / 0.93 | 27.49 / 0.68 |

  Quote the crypto buy & hold with its construction: the daily-rebalanced 15.25% on its own is on HANDOFF's
  do-not-cite list.

### 8.4 Professional trend-following sleeve (`trend_portfolio.py`) [H1-H3 PRE-REG: H1/H2 pass only against a too-lenient bar; H3 answered no]

The test is 12-month time-series momentum on 12 ETFs, volatility-sized, held as a 20% sleeve beside 80% SPY.

- **Against T-bills:** long/short beats them by about +0.5 pt/yr (+0.4 to +0.9), with Sharpe +0.03 to +0.05.
  - The Sharpe gain comes entirely from 2008 and 2022, years in which the sleeve returned +15.8% and +11.7%.
  - The return gain came mostly from 2010-14, when it held leveraged trending bonds and T-bills paid about 0%.
  - It has made about 3%/yr since 2015, and rolling 5-year windows starting 2013-16 lost to T-bills.
  - Real funds track the proxy only loosely (correlation 0.3-0.55). WTMF returned −1.1%/yr over 2011-21 vs the proxy's
    +2.9%, while DBMF beat it over 2019-21 (10.8% vs 4.8%).
- **Against an equal bond allocation:** a coin flip.
- **H1 and H2 passed as written,** but the bar was too lenient: any 80/20 mix "passes" against 100% SPY by holding
  less stock.
- **H3: over 2005-2026 no 80/20 mix beats 100% SPY's return.** In 2005-14 alone, 80/20 with the long/short sleeve
  did (8.43% vs 7.62%).
- **The user's indicator, diversified and volatility-sized, adds nothing.**
- **Use:** crash and inflation insurance via a managed-futures ETF (DBMF, KMLM), ideally in a tax-advantaged account.

### 8.5 Style and sector mean reversion (`style_rotation.py`) [R1-R3, E1-E3 PRE-REG: no edge]

| test | result |
|---|---|
| R1 (style boxes) | −1.2%/yr; FAIL |
| R3 (small value vs large growth) | −0.4 to −1.7%/yr; FAIL |
| R2 (industries) | +1.0%/yr, t 1.5, just value/size exposure; not significant |
| E3 (valuation-spread timing) | −0.9%/yr; FAIL |

- 12-1 industry momentum was strong over 1932-2026 but not confirmed in the unseen slices.
- A static value/small tilt beats any timing rule, and it lagged for about 20 years.

### 8.6 Buying mega-caps after a 25% drop (`megacap_dip.py`) [PRE-REG: all 3 FAIL]

**The rule:**
- Buy the next open after a close 25% below the 252-day high, and sell at the first close 366+ days later.
- Each decline triggers once; the stock re-arms only at a new 52-week high.
- Compared against SPY. The universes are the top 10 / top 20 S&P 500 members by market cap at the prior year-end
  (point-in-time lists compiled for 1995-2025), and every member. Data 1996-01 to 2026-10, dead companies included.

| test | dip book − SPY, arithmetic %/yr | compounded | p | 10-slot after tax (SPY 9.70%) |
|---|---|---|---|---|
| T1 top 10 | +0.98 | −1.38 | 0.37 | 8.06% |
| T2 top 20 | −4.07 | −6.43 | 0.89 | 6.57% |
| T3 all members | −0.20 | −0.98 | 0.54 | 4.56% |

- **The top-10 sign is not determined.** Across 512 resolutions of near-tie list calls it runs −2.86 to +2.78.
- **The timing adds nothing measurable:** random-day entries into the same stocks did as well.
- **Concentration:** max drawdown −68% to −75% vs SPY's −55%.
- **Today's Mag 7 (hindsight):** the dip book beat SPY by +25.3%/yr. But holding the seven all the time beat it by
  +20.9%/yr, and random-day entries did as well, so this is survivorship.
- **What the rule actually bought:**
  - Losers such as Lucent, AOL, Cisco and Intel in 2000, and Citigroup, AIG, BofA and GE in 2007-08.
  - Winners such as MSFT in 1996 (+109%), INTC in 1999 (+141%), the March 2020 crash and the 2025 dips (GOOGL +95%,
    AVGO +86%, NVDA +64%).
  - The median top-10 buy fell another 11.5% after entry.
- **Index dips:** after a 25% S&P drawdown (13 events since 1928), the next 12 months are not reliably better: median
  +10.4% vs +13.1% for all 12-month windows, mean +13.5% vs +12.1%, up 69% vs 75% of the time.
- **Lead, not result** [EXPLORATORY]: holding the top-10 dips for 2.5-5 years gave +5 to +6%/yr (nominal p about
  0.01).
  - At 3 years it is positive in all 512 list resolutions.
  - But it was found after the fact, the grid reality check gives p 0.095, and one 1996 MSFT trade carries the first
    half.
  - It needs a new pre-registration and unseen data, or a forward test.

---

## 9. The live system (`agentic/`) and operational lessons

**Architecture:**
- A separate Robinhood Agentic account (taxable, no margin), reached by Claude Code through Robinhood's MCP server.
- Python decides; Claude only copies the plan's calls.
- The daily procedure is `/moneyline` (`.claude/commands/moneyline.md`): fetch, plan, preview, place verbatim, report.
- The runbook is `agentic/README.md` and the contract is `agentic/SPEC.md`.

**Signal and trading rules:**
- **Signal:** the old MoneyLine computed from daily OHLC with the exact replica, by the user's choice. Modes per asset
  as in section 1.4.
- **Allocation:** slots, e.g. 10 × 10%, crypto first, crypto capped at 60%.
- **Entry policy:** `join_recent`, which joins only within 20 bars of a green flip and at most 50% above the flip close.
- **The sleeve sells only shares it bought itself.**
- **Wash sales:** the rule spans all of the user's accounts for stocks and ETFs (spot crypto ETFs included), and
  Robinhood does not check it.
  - List conflicts in `wash_sale_block_symbols` (`agentic/README.md` section 11).
  - A robo-advisor in another account harvests tax losses (HANDOFF section 10).

**Universes:**
- **Crypto:** every coin Robinhood lists, minus stablecoins and wrapped tokens. It keeps coins with a Coinbase pair,
  ≥ 300 bars and median volume ≥ $5M/day, the 30 most liquid.
  - Each coin trades its spot ETF where one is mapped and confirmed tradable (IBIT, ETHA, BSOL, XRPC, LTCC, NRR). A
    mapped coin whose ETF is not confirmed is only watched, never switched to direct crypto.
  - A coin with no mapped ETF trades directly at about 0.95%/side when `direct_crypto` is true. That direct route is a
    judgment, not evidence (section 5.3).
  - The scan does not apply the gate verdicts itself; a disabled explicit entry keeps a coin out. The example config
    disables BTC (no signal) and SOL (probation). The live config is private.
- **Stocks:** the user's own private ticker list, filtered by tradability, history (≥ 150 bars) and liquidity. This is
  not evidence-based, since no stock timing rule beat holding after tax.

**Safety:**
- A PreToolUse hook fails closed and allows an order only if it exactly matches a plan order within the caps.
- A PostToolUse hook saves each result, keeps the journal and ledger, and writes STOP if an order goes live without
  approval.
- STOP is sticky. It is also recorded in the append-only `hook.log`, so deleting the STOP file does not clear it; only
  `resume` in the user's terminal does. Deleting, trimming or rotating `hook.log` would lift it, so never touch
  `hook.log` while STOP may be set.
- A plan holds at most 4 orders (`limits.max_orders_per_plan`), sells first. The hook blocks a place call while 4
  proposals may still be pending (`limits.max_pending_proposals`).
- The pending count comes from Robinhood's own approval list plus this system's places since; the journal is the
  fallback when no fresh list was read.

**Incidents and fixes:**
- **2026-10-19:** a sixth order executed without approval while five proposals were pending. This led to the 4-order
  cap, the pending-proposal guard and the sticky STOP.
- **2026-10-20:** stocks switched from `split` to `confirm5`.
- **Large results:** one 2-year SPY history call (about 85k characters) exceeded Claude Code's 50k-character MCP result
  limit. Bars are now fetched in small windows or from yfinance.
- **2026-12-05 night run:**
  - The pending count now uses Robinhood's live approval list (`get_trade_approvals`); the local journal became the
    fallback.
  - Outside regular hours a stale stock or ETF quote now defers that trade (ETF-routed crypto included) instead of
    erroring the whole plan, so direct-crypto orders still go.
  - Robinhood can serve an interpolated "gap-fill" daily bar for hours after a close. So the example config's SPY
    entry now uses the yfinance feed, which the README recommends for every stock.
- **Status:** live since 2026-10-19 on the user's Windows PC (Git Bash). The test suite has about 720 tests.

---

## 10. Corrections and superseded claims (do not repeat these)

- **The Ichimoku/HMA/EMA model** (README's indicator section, `src/`, `run_backtest.py`, `scanner.py`, `reports/`,
  `analysis_2026/{run_all,common,strategies_ext,robustness}.py`) modelled the wrong indicator. Do not cite it.
- **"Late entry is better"** was wrong: it measured exits one bar early. Entering within about 20 bars is about the same.
- **"Median losing trade −1% to −4.5%"** was computed over all trades. Losing trades have a median of −6% to −12%.
- **The spot-ETF proxy that traded on weekends** (BTC +1.8, ETH +42.9) and the calendar-lag spot-ETF numbers are
  superseded.
- **"BTC: trade the signal for drawdown control"** is superseded: BTC is hold or skip.
- **"Indices get weekly insurance"** is only partly true: SPX and NDX yes, IWM fails.
- **"6-12% typical distance → 20-40% positions"** is superseded by fixed-fraction sizing.
- **"Don't chase a daily flip while weekly is red"** is superseded.
- **"Unadjusted prices"** for matching TradingView was wrong. Use split-adjusted, not dividend-adjusted.
- **"A 3-day delay helps crypto at 0.95%"** was an N=3 quirk of the per-coin medians. In the basket, averaged over closing hours at
  0.95%, N=2 is ahead by 0.06, split by 0.02, N=3 by 0.01, and N=5 is behind by 0.02; none of it is significant.
- **"Crypto is worse at every N of 2 or more on daily bars"** was measured on bars that close at 00:00 UTC, a lucky hour for N=1. At 0.15%
  per side, averaged over all hours, N=2 ties with N=1; N=3 and N=5 trail by 0.07 and 0.14 Sharpe, not significantly (section 3.6).
  The practical advice, act at once or split, does not change.
- **ETH via the ETF route:** +39.0 / +25.0, not +38.7 / +25.8. The New York calendar had three wrong days; no gate verdict changed.
- **"12-hour bars beat daily bars on BTC and ETH in New York hours"** (1.35 vs 0.98) was luck in the start hour: 1.16 vs 1.06 on
  average, and behind since 2023.
- **Larsson pre-audit readings** (crypto B&H 15.25% daily-rebalanced vs 20.6% held; "LARSSON 18.4 vs 10.8 per coin";
  "B&H best on 12/13 ETFs" vs about 9-10/13 with coupons taxed yearly) depend on basket construction, start date or
  the tax treatment of bond and REIT distributions.
- **Early FINDINGS claims about the indicator and assets:**
  - "multiplier ~3" is wrong: it is 2.0.
  - "the indicator is a Wilder ATR(14) trailing stop" is wrong: it is ATR(10) × 2.0, and ATR(14) is only the exported
    column.
  - "COIN as the reference class" is wrong: it rests on 6 trades and is fragile with next-bar fills.
- **FINDINGS' dated "Current state" snapshots** (2026-08-24/27) are stale and partly wrong; recompute from fresh data.
- **The 300-bar weekly results and the "green = close > kijun" proxy** are superseded.
- **LARSSON's −35% index drawdown** may only be quoted with its fill-day range (−41% to −53%).
- **Split-delay P3 at p 0.08** came from a reality-check bug; the corrected p is 0.34.
- **Mega-cap first-run numbers** (T1 +1.52, 56% coin-toss share) are superseded by the corrected run (+0.98; 63% at
  3 years).
- **pandas 3.0 trap:** `.shift()` on a bool Series yields object dtype, and `~` then means integer negation. It broke two
  ad-hoc studies before it was caught.

---

## 11. Open questions and next steps

1. **Replicate the new Bullmania MoneyLine**, or test it from TradingView exports (`Direction`). Nothing here applies
   to it yet. The most useful exports are the 4-hour and daily charts of BTC, ETH, SOL and a few more coins: section 3.6
   suggests, but does not show, that its daily chart is too slow for crypto.
1b. **The last 50 company-years of the stock half of section 3.6** (23 connector calls, about 50 a day are allowed; HANDOFF 9, 4d).
   They would lower the stock levels; no verdict is expected to change.
2. **A pre-registered test of "skip confirm5 entries when N=1 is already red again"** (offered in November, not run).
2b. **Whether the 50% rise cap should apply only to N=1 tranches** (section 4.2). It currently also gates confirm5's
   5-close entries, where the N=5 evidence points the other way, and stocks run confirm5 live.
3. **Asymmetric full-position delays** (section 3.4): save and re-run them under a pre-registration if the idea is
   pursued.
4. **A forward or out-of-sample test of the 3-year mega-cap dip hold** (section 8.6).
5. **The Larsson Line's colour rule** (crossover vs price-vs-both-lines): ask the user.
6. **Candle-mode TradingView exports** to verify `moneyline_ref.py` on crypto bars.
7. **Live monitoring:** compare the system's line with TradingView daily, and record proposal and approval behaviour.
8. **Tax-advantaged placement** if anything with high turnover (P3, a trend sleeve) is ever used.
9. **Housekeeping:** add a `__main__` to `confirmation.py`, and commit scripts for the remaining interactive numbers
   (the crash-window table, HOOD concentration, 20%-sizing leverage, wick calibration).

---

## 12. Methodology notes

- **Process:**
  1. Write the pre-registration (hypotheses, primary tests, pass rules) and commit it before any run on the data it
     covers: a `*_PREREG.md` file in later studies, the script docstring or `screener/README.md` in earlier ones.
  2. Run the study.
  3. Run an adversarial multi-lens audit: independent rebuild, look-ahead truncation tests, statistics, realism, tax.
  4. Run a confirm stage on every serious claim.
  5. Fix, rerun, and report failures as plainly as successes.
- **Multiple testing:**
  - The SSO study counted about 44 pre-registered primary tests in the repo by 2026-10-15. Larsson (5), split-delay (3)
    and mega-cap (3) added 11 more, all failing.
  - P3 passed false-discovery control in October (q about 0.03 with 44 tests). With about 74 tests it is borderline (about 0.05), and
    it does not meet a strict project-wide Bonferroni bound.
  - The time-frame study (section 3.6) added 19 more in five families: 18 fail, one is a lead. Holm over all 19 gives that lead 0.36.
- **Closing hours.** A daily crypto bar can close at any of 24 hours. The Sharpe of the same rule ranges from 0.87 to 1.03 by that choice
  alone. 00:00 UTC came out second by luck: with seven other ATR settings it ranks 14th to 24th. Do not choose a closing hour by these
  results; compare rules by their average over all hours (`timeframe.at_cut`). For stocks (`timeframe.at_mark`) 16:00 is the least
  lucky of seven hours for confirm5, on ETFs the luckiest.
- **Data limits can bring hindsight back.** Fetching the largest and longest-serving companies first left out the weak ones: +4% against
  +20% a year. Check what is missing before trusting levels.
- **Bootstrap blocks.** For paired daily gains, mean blocks of 180-250 days give "95%" intervals that cover only 86-91%. Use 20
  to 60 days.
- **Power:**
  - In the Larsson study the crypto basket tests could detect only very large gains: at 80% power, about 0.6-0.7
    Sharpe at Holm's first-step 0.01 level (about 0.5 at 0.05).
  - Paired tests of near-identical variants are more sensitive: the split-delay crypto test's MDE80 is 0.11.
  - There are only about two independent crypto bear markets in the data.
- **Survivorship:**
  - Single-asset studies use survivors chosen after the fact.
  - Most later basket studies use point-in-time S&P members with dead companies, and crypto top-20 lists with dead
    coins.
  - Exceptions: the strictness study's development figures (section 6.2) used survivorship-biased qlib data, which
    flatters the baskets by an estimated 0.3-1 pt/yr; it was re-checked on the point-in-time data. The mega-cap
    all-members universe lacks most companies that died before 2002.
  - About a third of early (2001) S&P member-days are close-only approximations. The flip-delay study checked that its
    result holds on clean members.
- **Fill timing** often changes conclusions on small samples. Always check next-bar or next-session fills.

---

## 13. File map

| path | what |
|---|---|
| `HANDOFF.md` | Authoritative running summary; data rebuild recipes (section 3); conventions (section 4) |
| `analysis_2026/FINDINGS.md` | Dated log with every table and audit correction |
| `AGENTIC_TRADING_PLAN.md`, `agentic/README.md`, `agentic/SPEC.md` | Live system design, runbook and contract |
| `analysis_2026/moneyline_ref.py`, `replicate.py` | Exact indicator and replication evidence |
| `analysis_2026/flip_delay.py`, `results_delay/` | Flip-delay N=1..10 (section 3.1) |
| `analysis_2026/results_agentic_modes/` | immediate / split / confirm5 comparisons (section 3.2) |
| `analysis_2026/timeframe.py`, `timeframe_data.py`, `TIMEFRAME_PREREG.md`, `results_timeframe/` | Bar sizes from 15 minutes to a week with more confirmation (section 3.6); two charts |
| `analysis_2026/split_delay.py`, `SPLIT_DELAY_PREREG.md`, `results_split_delay/` | Split second-tranche sweep and mode reference rows (section 3.3) |
| `analysis_2026/results_late_entry/` | Late entry by rise since the flip (section 4.2) |
| `analysis_2026/run_full.py`, `supplementary.py`, `costs.py`, `gate.py`, `portfolio.py`, `results_*.csv` (full, costs, etf_proxy, gate, insurance, portfolio, stocks, stops) | Crypto vs B&H, costs, gate, sizing (section 5); index and stop tables (sections 6.1, 7.2) |
| `analysis_2026/altcoins.py`, `results_altcoins/` | Small coins and the crypto vs stocks payoff (section 5.4) |
| `analysis_2026/run_stocks.py`, `analysis_2026/results_strictness/`, `screener/` (repo root) | Indices, single stocks, stock baskets, scanner (section 6) |
| `analysis_2026/confirmation.py`, `stops.py`, `run_stops.py`, `leverage_breakout.py`, `results_leverage/` | Add-ons (section 7) |
| `analysis_2026/theory_strategies.py`, `THEORY_PREREG.md`, `results_theory/` | S1-S10 (section 8.1) |
| `analysis_2026/sso_gold.py`, `SSO_GOLD_PREREG.md`, `results_sso_gold/` | 2x S&P + gold, 200-day 2x (section 8.2) |
| `analysis_2026/larsson.py`, `LARSSON_PREREG.md`, `results_larsson/` | Larsson Line (section 8.3) |
| `analysis_2026/trend_portfolio.py`, `results_trend/`, `style_rotation.py`, `results_style/` | Trend sleeve, style rotation (sections 8.4-8.5) |
| `analysis_2026/megacap_dip.py`, `megacap_lists.py`, `MEGACAP_DIP_PREREG.md`, `results_megacap_dip/` | Mega-cap dips (section 8.6) |

**Data.**
- **Committed:**
  - the TradingView exports behind the early crypto and index work (`data/tv_full/`, `data/tv_stocks/`)
  - the repo-root yfinance OHLC files (`IWM/QQQ/SPY_historical_data.csv`; `replicate.py` uses the IWM one)
  - some superseded early uploads (`data/tv_export/`, `data/crypto2026/`, root `btc-usd.csv` and others)
- **Not committed:** the large research data sets are gitignored downloads. The rebuild recipes are in `HANDOFF.md`
  section 3 and in the file-map rows of its section 11.

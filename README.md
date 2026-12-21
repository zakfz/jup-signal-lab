# JUP Signal Lab

When Jupiter (JUP) moves further or less than expected given moves in Solana and Bitcoin, does the gap narrow over the next 5, 15 or 60 minutes? This project tests that question on historical prices and shows how fees change the result.

## Open the dashboard

[Download the project ZIP](https://github.com/zakfz/jup-signal-lab/archive/refs/heads/main.zip), extract it and open `JUP_Dashboard.html` in your browser. The dashboard runs offline without Python, an exchange account or API keys. All trades are simulated.

**Data coverage.** The four six-month files in `data/prices/` contain 210,240 five-minute observations. Python reads them in order automatically. The order book and open interest samples cover the first UTC day of each month. The smaller sample matters when comparing filters.

## First experiment

Start on Home. Switch between Narrows and Widens to see how JUP moved compared with the model estimate. The two examples show changes from the start of each chart. The backtest measures the gap for a single interval at a time.

Change the cost to enter or exit from 0.010% to 0.020%. Choose “See these settings in Backtest” to explore the 112 simulated trades with the 15-minute Book imbalance filter. Turn off Book imbalance to see the full sample, including trades without an order book reading. Open Guide for definitions.

The slider shows percentages. The same change is 1 to 2 basis points per side. A basis point is 0.01%. At fixed $10,000 gross exposure one bp is $1. The dollar chart sums gains and losses at that fixed exposure even if cumulative losses exceed $10,000. It does not model an account balance or margin requirements.

The 24 months span December 2024 through November 2026. A monthly regression trained on the previous three months leaves 21 evaluation months. The original June 2025 pilot and this exploratory analysis have already used the sample. Set rules before evaluating fresh data.

## Running Python on macOS

Open the extracted project folder in VS Code. In the integrated terminal, run the following using Python 3.10 to 3.13.

    python3 -m venv .venv
    source .venv/bin/activate
    python3 -m pip install -r requirements.txt
    python3 lab.py
    python3 verify.py

lab.py recalculates the model, comparison.csv and the local HTML dashboard. Use --no-open for a headless run or --cost 2 to set another cost per side. verify.py checks the supplied counts, reproduces the earlier price baseline and writes sensitivity.csv. Its last two columns report the range of means when each UTC signal day is omitted in turn. These checks assume the original frozen datasets.

## Five indicators

1. Book imbalance uses visible JUP size at the best five bids versus asks at signal close. Ignore quotes over ten seconds old or crossed. Positive values support a long JUP leg.
2. Rolling one-hour CVD is the total buyer-initiated minus seller-initiated JUP trading value in USDT. Positive flow supports long JUP.
3. Refill candidates use matched trade and depth changes by receipt time, price and side. See detect.py. Count only seconds starting and ending with visible liquidity. Estimate additions as ending size minus starting size plus traded quantity. A qualifying 30-second window requires at least three active seconds, at least two half-refills, at least 500 USDT executed, twice the largest sampled visible quantity, at least half the quantity replaced overall and a surviving quote. Candidate totals use counted seconds. Signed notional is positive for resting bids and negative for asks. Multiple traders can cause this pattern. There are no order IDs, hidden-size labels or calibrated exhaustion probabilities. A missing bar differs from a zero. Level 2 snapshots cannot rule out coverage gaps within a bar.
4. Activity uses the mean of two relative volumes, one for Solana DEXs and one for Jupiter aggregation. Each is divided by its own prior seven-day mean. These series overlap. We use a two-day lag at the last five-minute bar open. Historical revisions and reporting delays remain possible.
5. The latest published JUP perpetual funding rate at the last five-minute bar open must oppose the JUP position. Optionally require positive one-hour change in open interest. This is a contrarian hypothesis. Funding is not earned by the simulated spot legs.

The backtest measures one-bar price moves and assumes simultaneous execution at closing prices. Simulated shorting may be unavailable in practice. The user-selected cost applies to each traded leg on entry and exit, scaled by gross starting exposure. It is an assumption covering trading frictions. Real spreads, fees, latency, market impact, borrowing and financing are not individually modelled. No liquidation data is included.

## Rebuilding the inputs (optional)

All derived files required to run are included. A fresh download creates `data/prices.csv.gz`, which takes priority over the bundled files until you move it out of the folder. The raw L2 snapshots and individual trades are large and can be re-downloaded with the following commands. Use a copy of the folder to preserve the original frozen inputs.

    python3 download.py
    python3 download.py --books
    python3 detect.py cache
    python3 context.py
    python3 lab.py

The sample files cover the first UTC day of each month. Raw compressed trade and depth downloads total about 362 MB. Archive availability and revisions may affect reruns. context.py downloads funding, first-day open interest and ecosystem activity. The original archive inventory is in data/sample_coverage.csv. For the book panel, the top-five chart is a five-minute closing observation, which can occur after the displayed 30-second event. It is not a snapshot of that event itself.

## Sources

- [Binance public archives](https://data.binance.vision/) for spot JUPUSDT, SOLUSDT, BTCUSDT and USD-M JUPUSDT funding and open interest.
- [Tardis Binance spot](https://docs.tardis.dev/historical-data-details/binance) for first-day incremental_book_L2 and trades.
- [DefiLlama Solana DEX](https://defillama.com/dexs/chain/solana) and [Jupiter](https://defillama.com/protocol/jupiter) for daily volume. Exact API paths are in context.py.

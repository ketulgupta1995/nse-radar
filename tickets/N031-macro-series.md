# N031: Macro series: Nifty 50, India VIX, crude, USD/INR
Feature · Depends on: — · Model: sonnet

## Goal
Fetch four extra daily series into `index_bars` (NIFTY 50, INDIA VIX, BRENT, USDINR) so the research note (N032) can talk about the economy around a stock, and add an India VIX alert to the market-regime scanner.

## Read first
SPEC §18, §3 (sources), §13.2 (alerts). market-lab (reference only): `lab/research.py` (`macro`), `lab/regime.py`. nse-radar: `backend/app/sources/adapters/yfinance.py` (`INDEX_TICKERS`, `index_bars`), `backend/app/sources/jobs.py` (`INDEX_NAME`, the `index` capability dispatch), `backend/app/analytics/frames.py` (`INDEX_NAME`, `load_benchmark`), `backend/app/alerts/scanners/regime.py`, `backend/app/api/sources.py` (coverage).

## Files and requirements
1. `yfinance.py`: `INDEX_TICKERS` gains `"NIFTY 50": "^NSEI"`, `"INDIA VIX": "^INDIAVIX"`, `"BRENT": "BZ=F"`, `"USDINR": "INR=X"`.
2. `sources/jobs.py`: the `index` capability fetches `INDEX_NAMES = ("NIFTY 500", "NIFTY 50", "INDIA VIX", "BRENT", "USDINR")`. The Nifty 500 stays first and a failure there fails the item as today; a failure on an extra series is logged and skipped (the job doesn't fail). Each series is saved with the existing `save_index`. Keep `INDEX_NAME` ("NIFTY 500") as the benchmark everywhere. Check that `/api/sources/coverage?capability=index` still works and counts only NIFTY 500 (or document the change).
3. **`frames.load_index(name: str, days: int = 400) -> pd.Series`**: one query on `index_bars`, cached like the benchmark. N032 uses it.
4. `alerts/scanners/regime.py`: add an alert when India VIX closes above 20 after being below it within `REGIME_LOOKBACK` days ("Market fear is rising: India VIX crossed 20"), and the reverse below 15 ("Market has calmed: India VIX fell below 15"). Use the same draft/dedupe pattern as the existing regime alerts. No alert when there's no VIX data.

## Tests
- Fake source returning the five series → all stored; an extra series failing doesn't fail the job; `load_index`; VIX cross up/down alerts and no alert without data. No network.
- All checks pass.

## Notes for the planner

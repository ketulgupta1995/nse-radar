# N066: Screenshots on a database copy, then deploy

SPEC §23.7. Depends on: N061–N065. Who: Opus + owner.

On a copy of `data/stock.db` (`jobs_paused`, `STOCK_NO_THREADS=1`), headless screenshots at 390 px and 1440 px of: a stock in the buy zone, an extended one, a held one (paper position), one with no idea, and Max on monthly candles with Layers open; compare with the mockups (https://claude.ai/artifact/BrnMbcYu9sf8k7ps9Thxu3) and fix any overlap. Full CI green, push to main, the next drain applies migration 030 and the first evening build fills `sector_lines`. Owner checks phone and laptop; then mark done.

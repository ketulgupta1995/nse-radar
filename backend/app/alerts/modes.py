"""Alert modes (SPEC §19.3): which flagged stocks get a discovery alert.

`select(mode, candidates)` is pure, so the nightly scanner and the 14-day comparison share it.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass

MODES = ("backtest", "agreement", "top5", "walkforward", "watchlist", "combined")
DEFAULT_MODE = "combined"
TOP_N = 5
CAPPED = ("top5", "combined")  # modes that send at most TOP_N discovery alerts a day


@dataclass(frozen=True)
class Candidate:
    """One stock flagged by one or more enabled strategies on one day."""

    symbol: str
    strategies: tuple[str, ...]  # names of the strategies that flag it
    backtest_ok: bool  # some flagging strategy beat the market in its 12-month backtest, or is pinned
    walkforward_ok: bool  # some flagging strategy passes the walk-forward gate, or is pinned
    top_sector: bool  # its sector ranks in the top third
    sector_score: float = 0.0  # 0..1, 1 = best sector
    win_rate: float = 0.0  # 0..1, mean live win rate of the flagging strategies

    @property
    def agree(self) -> int:
        return len(self.strategies)

    @property
    def score(self) -> float:
        return self.agree * 2 + self.sector_score + self.win_rate


def _top(cands: list[Candidate]) -> list[Candidate]:
    return sorted(cands, key=lambda c: (-c.score, c.symbol))[:TOP_N]


def select(mode: str, candidates: list[Candidate]) -> list[str]:
    """Symbols that get an alert under `mode`, best first for the ranked modes."""
    if mode == "backtest":
        picked = [c for c in candidates if c.backtest_ok]
    elif mode == "agreement":
        picked = [c for c in candidates if c.agree >= 2 or (c.agree >= 1 and c.top_sector)]
    elif mode == "top5":
        return [c.symbol for c in _top(candidates)]
    elif mode == "walkforward":
        picked = [c for c in candidates if c.walkforward_ok]
    elif mode == "watchlist":
        picked = []
    elif mode == "combined":
        return [c.symbol for c in _top([c for c in candidates if c.walkforward_ok])]
    else:
        raise ValueError(f"unknown alert mode: {mode}")
    return [c.symbol for c in sorted(picked, key=lambda c: (-c.score, c.symbol))]


def sector_scores(summary: dict | None) -> tuple[bool, float, str | None]:
    """(in top third, 0..1 score, sector name) from a symbol_summary `data` dict."""
    sec = (summary or {}).get("sector") or {}
    rank, of = sec.get("rank"), sec.get("of")
    if not rank or not of:
        return False, 0.0, sec.get("name")
    return rank <= math.ceil(of / 3), (of - rank + 1) / of, sec.get("name")


def build(symbol: str, flagging: list[dict], records: dict, summary: dict | None) -> Candidate:
    """`flagging` = strategy rows {id, name, pinned}; `records` = the `strategy_records` map."""
    bt = wf = False
    rates = []
    for s in flagging:
        rec = records.get(str(s["id"])) or {}
        excess = (rec.get("bt12") or {}).get("excess")
        bt = bt or bool(s["pinned"]) or (excess is not None and excess > 0)
        wf = wf or bool(s["pinned"]) or bool((rec.get("wf") or {}).get("passes"))
        live = rec.get("live") or {}
        if live.get("n"):
            rates.append((live.get("win_rate") or 0) / 100)
    top, score, _ = sector_scores(summary)
    return Candidate(
        symbol, tuple(s["name"] for s in flagging), bt, wf, top, score,
        sum(rates) / len(rates) if rates else 0.0,
    )  # fmt: skip


def listed_symbols(conn: sqlite3.Connection) -> dict[str, str]:
    """{symbol: IST day it was first listed} for stocks the owner follows: on the watchlist (starred or
    not) or held in an open position, real or paper. Discovery alerts are only for these (SPEC §22.6),
    and only for flags that appear on a later day than that: starring an idea from the plan or
    paper-buying it must not echo back as an alert about the idea just acted on."""
    rows = conn.execute(
        "SELECT symbol, MIN(day) FROM (SELECT symbol, substr(added_at, 1, 10) AS day FROM watchlist "
        "UNION ALL SELECT symbol, substr(created_at, 1, 10) FROM positions WHERE status='open') "
        "GROUP BY symbol"
    )
    return {r[0]: r[1] for r in rows}


def load_mode(conn: sqlite3.Connection) -> str:
    from app import db

    try:
        mode = db.get_setting("alert_mode", conn)
    except KeyError:
        return DEFAULT_MODE
    return mode if mode in MODES else DEFAULT_MODE

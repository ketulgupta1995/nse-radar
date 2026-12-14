"""Report card per strategy (SPEC §22.4, N055; the ticket's planner notes override the spec).

`{verdict, test, live}`: what the strategy did in its latest weekly backtest, and what its live ideas have
done since it went live. Built once per nightly summaries run (not per stock) and for the strategy routes.
`verdict` stays null until N054 lands; `test` is the weekly backtest (`kind: "weekly"`, years that were
not kept apart from tuning). Only logged signals count as live: `source='replay'` rows never do.

Both lines follow the strategy's current entry rule (`rule_hash`, as `signals/log.py` writes it): a
backtest of an older rule is not shown, and live ideas logged under an older rule do not count; the
live line then says "New settings since DATE" (`live.new_rules`, SPEC §22.3).
"""

from __future__ import annotations

import hashlib
import json

from app import db, timeutil
from app.analytics import score

CARDS_KEY = "strategy_cards"  # internal setting {at, cards}, written by track.save_records
START_INR = 100_000
ENOUGH = 30  # closed live ideas before the live line stops saying "too early"
_WINDOWS = ("4y", "12m")  # the longest weekly backtest wins
BUILD_MISSING_MAX = 3  # `load` builds at most this many missing cards on a request; more read as null


def _marks(ids: list[int]) -> str:
    return ",".join("?" * len(ids))


def rule_hash(rule: dict) -> str:
    """The `signals.rule_hash` of an entry rule (the same sha1 `signals/log.py` writes)."""
    return hashlib.sha1(score.canonical(rule).encode()).hexdigest()


def _hashes(conn, ids: list[int]) -> dict[int, str]:
    rows = conn.execute(f"SELECT id, entry_rule FROM strategies WHERE id IN ({_marks(ids)})", ids)
    return {r["id"]: rule_hash(json.loads(r["entry_rule"] or "{}")) for r in rows}


def _test(row: dict) -> dict | None:
    """The weekly backtest as a card line; the ₹1 lakh figures come from the backtest's own equity curve,
    so they agree with its CAGR over its dates. A weekly row keeps the whole window in `is` (its `all` is
    null because its test period starts tomorrow), so `all` falls back to `is`, as in `track._backtest`."""
    m = json.loads(row["metrics"] or "{}")
    whole = m.get("all") or m.get("is") or {}
    if not row["t0"] or not row["t1"] or not row["v0"] or row["v1"] is None or row["t0"] >= row["t1"]:
        return None
    ratio = row["v1"] / row["v0"]
    # the market (§22.1): an equal share of every stock the strategy could pick, same dates ("ew"); the
    # Nifty 500 index only for a curve saved without it
    same = bool(row["e0"]) and row["e1"] is not None
    m0, m1 = (row["e0"], row["e1"]) if same else (row["b0"], row["b1"])
    market = m1 / m0 if m0 and m1 is not None else None
    return {
        "kind": "weekly", "from": row["t0"], "to": row["t1"], "start_inr": START_INR,
        "end_inr": round(START_INR * ratio),
        "market_end_inr": None if market is None else round(START_INR * market),
        "market": None if market is None else ("same_stocks" if same else "index"),
        "max_drawdown": whole.get("max_drawdown"), "trades": whole.get("trades") or 0,
        "win_rate": whole.get("win_rate"), "profit_factor": whole.get("profit_factor"),
        # "current" = today's 500 stocks: past failures are missing, so it looks better than it was (§22.1)
        "universe": row["universe"],
    }  # fmt: skip


def _tests(conn, ids: list[int], hashes: dict[int, str]) -> dict[int, dict | None]:
    """Newest finished weekly row per strategy and window (ids only, no blobs), then the first and last
    equity points of just those rows."""
    newest = conn.execute(
        "SELECT MAX(id) AS id FROM backtests WHERE kind='explore' AND status='done' "
        f"AND strategy_id IN ({_marks(ids)}) AND (name LIKE 'Weekly 4y: %' OR name LIKE 'Weekly 12m: %') "
        "GROUP BY strategy_id, substr(name, 1, 10)",
        ids,
    ).fetchall()
    keep = [r["id"] for r in newest]
    if not keep:
        return {sid: None for sid in ids}
    rows = conn.execute(
        "SELECT strategy_id AS sid, name, metrics, json_extract(equity, '$[0].t') AS t0, "
        "json_extract(equity, '$[#-1].t') AS t1, json_extract(equity, '$[0].v') AS v0, "
        "json_extract(equity, '$[#-1].v') AS v1, json_extract(equity, '$[0].bench') AS b0, "
        "json_extract(equity, '$[#-1].bench') AS b1, json_extract(equity, '$[0].ew') AS e0, "
        "json_extract(equity, '$[#-1].ew') AS e1, json_extract(config, '$.universe') AS universe, "
        f"json_extract(config, '$.entry_rule') AS rule FROM backtests WHERE id IN ({_marks(keep)})",
        keep,
    ).fetchall()
    by: dict[tuple[int, str], dict] = {}
    for r in rows:
        if r["rule"] is not None and rule_hash(json.loads(r["rule"])) != hashes.get(r["sid"]):
            continue  # a backtest of an older entry rule says nothing about the current one
        by[(r["sid"], (r["name"] or "")[7:].split(":")[0])] = dict(r)
    out: dict[int, dict | None] = {}
    for sid in ids:
        out[sid] = next((t for w in _WINDOWS if (row := by.get((sid, w))) and (t := _test(row))), None)
    return out


def _lives(conn, ids: list[int], hashes: dict[int, str]) -> dict[int, dict]:
    """Logged ideas of each strategy, grouped by the rule they were logged under; only the current rule's
    count. A null `rule_hash` (none logged by a strategy today) is taken as the current rule."""
    rows = conn.execute(
        "SELECT g.strategy_id AS sid, g.rule_hash AS h, MIN(g.as_of) AS since, "
        "SUM(CASE WHEN o.status='closed' THEN 1 ELSE 0 END) AS closed, "
        "SUM(CASE WHEN o.status='closed' AND o.return_pct > 0 THEN 1 ELSE 0 END) AS up, "
        "SUM(CASE WHEN o.status='closed' THEN o.excess_pct END) AS ex_sum, "
        "SUM(CASE WHEN o.status='closed' AND o.excess_pct IS NOT NULL THEN 1 ELSE 0 END) AS ex_n "
        "FROM signals g LEFT JOIN signal_outcomes o ON o.signal_id = g.id "
        f"WHERE g.source IN ('screen','strategy') AND g.strategy_id IN ({_marks(ids)}) "
        "GROUP BY g.strategy_id, g.rule_hash",
        ids,
    ).fetchall()
    out: dict[int, dict] = {}
    for r in rows:
        cur = r["h"] is None or r["h"] == hashes.get(r["sid"])
        live = out.setdefault(r["sid"], _none())
        if not cur:
            live["new_rules"] = True
            continue
        live["since"] = min(filter(None, (live["since"], r["since"])), default=None)
        live["closed"] += int(r["closed"] or 0)
        live["up"] += int(r["up"] or 0)
        live["_sum"] = live.get("_sum", 0.0) + float(r["ex_sum"] or 0.0)
        live["_n"] = live.get("_n", 0) + int(r["ex_n"] or 0)
    for live in out.values():
        s, n = live.pop("_sum", 0.0), live.pop("_n", 0)
        live["avg_excess_pct"] = round(s / n, 2) if n else None
        live["enough"] = live["closed"] >= ENOUGH
    return out


def _none() -> dict:
    return {"since": None, "closed": 0, "up": 0, "avg_excess_pct": None, "enough": False, "new_rules": False}


def build(conn, ids: list[int]) -> dict[int, dict]:
    """A card for every id: four small reads however many strategies there are."""
    ids = sorted(set(ids))
    if not ids:
        return {}
    hashes = _hashes(conn, ids)
    tests, lives = _tests(conn, ids, hashes), _lives(conn, ids, hashes)
    return {sid: {"verdict": None, "test": tests[sid], "live": lives.get(sid) or _none()} for sid in ids}


def save(conn, ids: list[int]) -> int:
    """Store every strategy's card, so the strategy routes read one settings row (SPEC §17.5)."""
    cards = build(conn, ids)
    stored = {str(k): v for k, v in cards.items()}
    db.set_setting(CARDS_KEY, {"at": timeutil.now_iso(), "cards": stored}, conn)
    return len(cards)


def load(conn, ids: list[int]) -> dict[int, dict | None]:
    """Cards for `ids` from the stored setting. A few missing ids (strategies made since the last run) are
    built on the spot; when many are missing (before the first run) they read as null, so a request never
    builds every card (the next `save_records` fills them in)."""
    row = db.fetchone_if_table(conn, "SELECT value FROM settings WHERE key=?", (CARDS_KEY,))
    stored = json.loads(row["value"]).get("cards", {}) if row else {}
    out: dict[int, dict | None] = {i: stored[str(i)] for i in ids if str(i) in stored}
    missing = [i for i in ids if i not in out]
    if len(missing) <= BUILD_MISSING_MAX:
        out.update(build(conn, missing))
    return out

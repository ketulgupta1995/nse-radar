"""Report card per strategy (SPEC §22.4, N055; the ticket's planner notes override the spec).

`{verdict, test, live}`: what the strategy did in its latest weekly backtest, and what its live ideas have
done since it went live. Built once per nightly summaries run (not per stock) and for the strategy routes.
`verdict` stays null until N054 lands; `test` is the weekly backtest (`kind: "weekly"`, years that were
not kept apart from tuning). Only logged signals count as live: `source='replay'` rows never do.
"""

from __future__ import annotations

import json

from app import db, timeutil

CARDS_KEY = "strategy_cards"  # internal setting {at, cards}, written by track.save_records
START_INR = 100_000
ENOUGH = 30  # closed live ideas before the live line stops saying "too early"
_WINDOWS = ("4y", "12m")  # the longest weekly backtest wins


def _marks(ids: list[int]) -> str:
    return ",".join("?" * len(ids))


def _test(row: dict) -> dict | None:
    """The weekly backtest as a card line; the ₹1 lakh figures come from the backtest's own equity curve,
    so they agree with its CAGR over its dates."""
    whole = (json.loads(row["metrics"] or "{}").get("all")) or {}
    if not row["t0"] or not row["t1"] or not row["v0"] or row["v1"] is None or row["t0"] >= row["t1"]:
        return None
    ratio = row["v1"] / row["v0"]
    market = row["b1"] / row["b0"] if row["b0"] and row["b1"] is not None else None
    return {
        "kind": "weekly", "from": row["t0"], "to": row["t1"], "start_inr": START_INR,
        "end_inr": round(START_INR * ratio),
        "market_end_inr": None if market is None else round(START_INR * market),
        "max_drawdown": whole.get("max_drawdown"), "trades": whole.get("trades") or 0,
        "win_rate": whole.get("win_rate"), "profit_factor": whole.get("profit_factor"),
    }  # fmt: skip


def _tests(conn, ids: list[int]) -> dict[int, dict | None]:
    rows = conn.execute(
        "SELECT strategy_id AS sid, name, metrics, json_extract(equity, '$[0].t') AS t0, "
        "json_extract(equity, '$[#-1].t') AS t1, json_extract(equity, '$[0].v') AS v0, "
        "json_extract(equity, '$[#-1].v') AS v1, json_extract(equity, '$[0].bench') AS b0, "
        "json_extract(equity, '$[#-1].bench') AS b1 FROM backtests "
        "WHERE kind='explore' AND status='done' AND name LIKE 'Weekly %' "
        f"AND strategy_id IN ({_marks(ids)}) ORDER BY id",
        ids,
    ).fetchall()
    newest: dict[tuple[int, str], dict] = {}
    for r in rows:  # ascending id: the last one wins
        window = (r["name"] or "")[7:].split(":")[0]
        newest[(r["sid"], window)] = dict(r)
    out: dict[int, dict | None] = {}
    for sid in ids:
        out[sid] = next((t for w in _WINDOWS if (row := newest.get((sid, w))) and (t := _test(row))), None)
    return out


def _lives(conn, ids: list[int]) -> dict[int, dict]:
    rows = conn.execute(
        "SELECT g.strategy_id AS sid, MIN(g.as_of) AS since, "
        "SUM(CASE WHEN o.status='closed' THEN 1 ELSE 0 END) AS closed, "
        "SUM(CASE WHEN o.status='closed' AND o.return_pct > 0 THEN 1 ELSE 0 END) AS up, "
        "AVG(CASE WHEN o.status='closed' THEN o.excess_pct END) AS excess "
        "FROM signals g LEFT JOIN signal_outcomes o ON o.signal_id = g.id "
        f"WHERE g.source IN ('screen','strategy') AND g.strategy_id IN ({_marks(ids)}) "
        "GROUP BY g.strategy_id",
        ids,
    ).fetchall()
    out = {}
    for r in rows:
        closed = int(r["closed"] or 0)
        out[r["sid"]] = {
            "since": r["since"], "closed": closed, "up": int(r["up"] or 0),
            "avg_excess_pct": None if r["excess"] is None else round(float(r["excess"]), 2),
            "enough": closed >= ENOUGH,
        }  # fmt: skip
    return out


def build(conn, ids: list[int]) -> dict[int, dict]:
    """A card for every id: four grouped reads however many strategies there are."""
    ids = sorted(set(ids))
    if not ids:
        return {}
    tests, lives = _tests(conn, ids), _lives(conn, ids)
    none = {"since": None, "closed": 0, "up": 0, "avg_excess_pct": None, "enough": False}
    return {sid: {"verdict": None, "test": tests[sid], "live": lives.get(sid, none)} for sid in ids}


def save(conn, ids: list[int]) -> int:
    """Store every strategy's card, so the strategy routes read one settings row (SPEC §17.5)."""
    cards = build(conn, ids)
    stored = {str(k): v for k, v in cards.items()}
    db.set_setting(CARDS_KEY, {"at": timeutil.now_iso(), "cards": stored}, conn)
    return len(cards)


def load(conn, ids: list[int]) -> dict[int, dict]:
    """Cards for `ids` from the stored setting; any id missing from it (before the first nightly run, or a
    strategy made since) is built on the spot, which for a few strategies is three small reads."""
    row = db.fetchone_if_table(conn, "SELECT value FROM settings WHERE key=?", (CARDS_KEY,))
    stored = json.loads(row["value"]).get("cards", {}) if row else {}
    out = {i: stored[str(i)] for i in ids if str(i) in stored}
    out.update(build(conn, [i for i in ids if i not in out]))
    return out

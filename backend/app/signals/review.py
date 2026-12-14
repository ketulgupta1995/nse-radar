"""Weekly review (SPEC §20.2): per-strategy verdicts, what the alerts led to, skipped ideas, own trades.

`build` only reads; the `weekly_review` job stores its result in a setting and raises one alert.
Verdicts are advice: nothing here switches a strategy off.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from app.signals import skipped, track

KEY = "weekly_review"  # internal setting: the build() dict
WEEK_DAYS = 7
ALERT_DAYS = 28
MIN_N = 20  # closed live ideas before a strategy is judged at all
MIN_WIN = 40.0  # live win rate (%) below which a strategy is a "turn off"
BT_GAP = 15.0  # live win rate this many points under its 12-month backtest is a "turn off"
_ORDER = {"turn_off": 0, "early": 1, "keep": 2}


def verdict(pinned: bool, live: dict | None, bt12_win_rate: float | None) -> tuple[str, str]:
    """(verdict, why) for one strategy, by the SPEC §20.2 rules, in that order."""
    live = live or {}
    n, wr, avg_r = live.get("n") or 0, live.get("win_rate"), live.get("avg_r")
    if pinned:
        return "keep", "Pinned by you, so it always counts."
    if n < MIN_N or wr is None:
        return "early", f"Only {n} closed {'idea' if n == 1 else 'ideas'} so far; judged after {MIN_N}."
    if wr < MIN_WIN or (avg_r is not None and avg_r < 0):
        r = f", average R {avg_r:.2f}" if avg_r is not None else ""
        return "turn_off", f"Won {wr:.0f}% of {n} closed ideas{r}."
    if bt12_win_rate is not None and wr < bt12_win_rate - BT_GAP:
        return "turn_off", f"Won {wr:.0f}% live against {bt12_win_rate:.0f}% in its 12-month backtest."
    return "keep", f"Won {wr:.0f}% of {n} closed ideas."


def _week_stats(conn: sqlite3.Connection, start: str, end: str) -> tuple[dict, dict]:
    sig = conn.execute(
        "SELECT strategy_id, COUNT(*) FROM signals WHERE source IN ('screen','strategy') "
        "AND as_of BETWEEN ? AND ? GROUP BY strategy_id",
        (start, end),
    ).fetchall()
    closed = conn.execute(
        "SELECT g.strategy_id, COUNT(*) AS n, SUM(CASE WHEN o.return_pct > 0 THEN 1 ELSE 0 END) AS wins, "
        "AVG(o.return_pct) AS avg FROM signals g JOIN signal_outcomes o ON o.signal_id=g.id "
        "WHERE g.source IN ('screen','strategy') AND o.status='closed' AND o.exit_date BETWEEN ? AND ? "
        "GROUP BY g.strategy_id",
        (start, end),
    ).fetchall()
    return {r[0]: r[1] for r in sig}, {r[0]: dict(r) for r in closed}


def _strategies(conn: sqlite3.Connection, start: str, end: str) -> list[dict]:
    records = track.load_records(conn)
    signals, closed = _week_stats(conn, start, end)
    out = []
    for s in conn.execute("SELECT id, name, style, pinned FROM strategies WHERE enabled=1 ORDER BY name"):
        rec = records.get(str(s["id"])) or {}
        live = rec.get("live") or {}
        bt12 = (rec.get("bt12") or {}).get("win_rate")
        v, why = verdict(bool(s["pinned"]), live, bt12)
        c = closed.get(s["id"]) or {}
        out.append({
            "id": s["id"], "name": s["name"], "style": s["style"], "pinned": bool(s["pinned"]),
            "live": {"n": live.get("n") or 0, "win_rate": live.get("win_rate"), "avg_r": live.get("avg_r")},
            "bt12_win_rate": bt12,
            "week": {"signals": signals.get(s["id"], 0), "closed": c.get("n", 0), "wins": c.get("wins") or 0,
                     "avg_return_pct": round(c["avg"], 2) if c.get("avg") is not None else None},
            "verdict": v, "why": why,
        })  # fmt: skip
    out.sort(key=lambda r: (_ORDER[r["verdict"]], r["name"]))
    return out


def _alert_keys(conn: sqlite3.Connection, since: str) -> list[tuple[str, str, str]]:
    """(symbol, as_of, created day) of each discovery alert created on or after `since`."""
    out = []
    for r in conn.execute(
        "SELECT dedupe_key, created_at FROM alerts WHERE kind='discover' AND created_at >= ? ORDER BY id",
        (since,),
    ):
        body = r["dedupe_key"].removeprefix("discover:")
        sym, _, as_of = body.rpartition(":")
        if sym and as_of:
            out.append((sym, as_of, r["created_at"][:10]))
    return out


def _alerts(conn: sqlite3.Connection, today: date) -> dict:
    """What the last ALERT_DAYS of discovery alerts led to, each judged by its best strategy's signal."""
    since = (today - timedelta(days=ALERT_DAYS - 1)).isoformat()
    week = (today - timedelta(days=WEEK_DAYS - 1)).isoformat()
    keys = _alert_keys(conn, since)
    out = {"days": ALERT_DAYS, "sent": len(keys), "closed": 0, "target": 0, "stop": 0, "other": 0, "open": 0,
           "avg_return_pct": None, "this_week": sum(1 for k in keys if k[2] >= week)}  # fmt: skip
    if not keys:
        return out
    first = min(k[1] for k in keys)
    wins = {int(k): (r.get("live") or {}).get("win_rate") for k, r in track.load_records(conn).items()}
    best: dict[tuple[str, str], tuple] = {}
    for r in conn.execute(
        "SELECT g.symbol, g.as_of, g.strategy_id, o.status, o.exit_reason, o.return_pct FROM signals g "
        "LEFT JOIN signal_outcomes o ON o.signal_id=g.id "
        "WHERE g.source IN ('screen','strategy','replay') AND g.as_of >= ?",
        (first,),
    ):
        rank = (-(wins.get(r["strategy_id"]) or -1), r["strategy_id"])  # best live win rate, then lowest id
        key = (r["symbol"], r["as_of"])
        if key not in best or rank < best[key][0]:
            best[key] = (rank, r["status"], r["exit_reason"], r["return_pct"])
    returns = []
    for sym, as_of, _ in keys:
        _, status, reason, ret = best.get((sym, as_of), (None, None, None, None))
        if status != "closed":
            out["open"] += 1
            continue
        out["closed"] += 1
        out[reason if reason in ("target", "stop") else "other"] += 1
        if ret is not None:
            returns.append(ret)
    out["avg_return_pct"] = round(sum(returns) / len(returns), 2) if returns else None
    return out


def _skipped(conn: sqlite3.Connection, start: str, end: str) -> tuple[dict, dict]:
    found = skipped.load_rows(conn)
    week = [r for r in found if r["outcome"] in skipped.FINISHED and start <= (r["exit_date"] or "") <= end]
    return skipped.summary(found), {
        "finished": len(week),
        "target": sum(1 for r in week if r["outcome"] == "target"),
        "stop": sum(1 for r in week if r["outcome"] == "stop"),
    }


def _trades(conn: sqlite3.Connection, start: str, end: str, paper: bool) -> dict:
    """Own buys and sells in the week: real trades, or paper ones (SPEC §21), never both."""
    row = conn.execute(
        "SELECT SUM(CASE WHEN entry_date BETWEEN ? AND ? THEN 1 ELSE 0 END) AS bought, "
        "SUM(CASE WHEN exit_date BETWEEN ? AND ? THEN 1 ELSE 0 END) AS sold, "
        "SUM(CASE WHEN exit_date BETWEEN ? AND ? AND exit_price > entry_price THEN 1 ELSE 0 END) AS wins "
        "FROM positions WHERE paper=?",
        (*(start, end) * 3, int(paper)),
    ).fetchone()
    return {"bought": row["bought"] or 0, "sold": row["sold"] or 0, "wins": row["wins"] or 0}


def _ladder(conn: sqlite3.Connection, today: date) -> dict:
    """Where the owner stands on the trust ladder (SPEC §22.8) this week."""
    from app.api import ladder  # lazy: the API layer imports this package

    return ladder.evaluate(conn, today)


def build(conn: sqlite3.Connection, today: date, at: str) -> dict:
    """The SPEC §20.2 review of the WEEK_DAYS days ending `today`."""
    start, end = (today - timedelta(days=WEEK_DAYS - 1)).isoformat(), today.isoformat()
    summary, week = _skipped(conn, start, end)
    return {
        "at": at, "from": start, "to": end,
        "strategies": _strategies(conn, start, end),
        "alerts": _alerts(conn, today),
        "skipped": summary, "skipped_week": week,
        "trades": _trades(conn, start, end, False),
        "paper_trades": _trades(conn, start, end, True),
        "ladder": _ladder(conn, today),
    }  # fmt: skip


def message(review: dict) -> str:
    """The alert text, e.g. `Weekly review: 2 strategies to turn off · last 4 weeks' alerts: 3 hit target,
    2 hit stop · 4 skipped ideas`."""
    off = sum(1 for s in review["strategies"] if s["verdict"] == "turn_off")
    parts = [
        f"{off} {'strategy' if off == 1 else 'strategies'} to turn off" if off else "no strategy to turn off"
    ]
    a = review["alerts"]
    if a["sent"]:
        parts.append(f"last 4 weeks' alerts: {a['target']} hit target, {a['stop']} hit stop")
    n = review["skipped"]["skipped"]
    if n:
        parts.append(f"{n} skipped {'idea' if n == 1 else 'ideas'}")
    return "Weekly review: " + " · ".join(parts)

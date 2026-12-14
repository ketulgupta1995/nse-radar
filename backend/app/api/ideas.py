"""Ideas: every stock flagged today by an enabled strategy, one row per stock (SPEC §19.8, N043).

Light by design: one `settings` row (the swing radar's "forming" setups) and one join of
`symbol_summary` with `symbols`, both written by nightly jobs. No frames are loaded.
"""

import json
import sqlite3

from fastapi import APIRouter, Query

from app import db
from app.analytics import frames, summaries
from app.api import positions

router = APIRouter()

FORMING_STYLE = "breakout"  # a tight base near its highs, waiting for the breakout


def _rate(s: dict) -> tuple[float, int]:
    live = s.get("live") or {}
    wr = live.get("win_rate")
    return (-1.0 if wr is None else float(wr), int(live.get("n") or 0))


def _combined(strats: list[dict]) -> dict:
    """Trades-weighted win rate over every flagging strategy: {n, win_rate} (win_rate null with no trades)."""
    n = sum(int((s.get("live") or {}).get("n") or 0) for s in strats)
    if not n:
        return {"n": 0, "win_rate": None}
    won = sum(
        int((s.get("live") or {}).get("n") or 0) * float((s.get("live") or {}).get("win_rate") or 0)
        for s in strats
    )
    return {"n": n, "win_rate": round(won / n, 1)}


def _flagged(sym: str, name: str | None, d: dict) -> dict:
    strats = d.get("strategies") or []
    best = max(strats, key=_rate) if strats else None
    return {
        "symbol": sym, "name": name or sym, "state": "flagged", "agree_count": len(strats),
        "strategies": [{"id": s["id"], "name": s["name"], "style": s["style"], "card": s.get("card")}
                      for s in strats],
        "plan": best.get("plan") if best else None,
        "best_strategy_id": best["id"] if best else None, "card": best.get("card") if best else None,
        "sector": d.get("sector"), "regime_fit": bool(d.get("regime_fit")),
        "leaders_rank": d.get("leaders_rank"), "live": _combined(strats),
        "last_close": d.get("last_close"), "change_pct": d.get("change_pct"),
        "trigger": None, "dist_pct": None,
    }  # fmt: skip


def _forming(r: dict, d: dict | None, fits: bool) -> dict:
    d = d or {}
    stop, target, entry = r.get("stop"), r.get("target"), r.get("trigger")
    risk = (entry - stop) if entry is not None and stop is not None else None
    rr = round((target - entry) / risk, 2) if risk and target is not None else None
    plan = None if entry is None or stop is None or target is None else {
        "entry": entry, "stop": stop, "target": target, "rr": rr}  # fmt: skip
    return {
        "symbol": r["symbol"], "name": r.get("name") or r["symbol"], "state": "forming",
        "agree_count": 0, "strategies": [], "plan": plan, "best_strategy_id": None, "card": None,
        "sector": d.get("sector"), "regime_fit": fits,
        "leaders_rank": d.get("leaders_rank"), "live": {"n": 0, "win_rate": None},
        "last_close": r.get("close"), "change_pct": d.get("change_pct"),
        "trigger": entry, "dist_pct": r.get("dist_pct"),
    }  # fmt: skip


def _keep(row: dict, style: str | None, min_agree: int, strategy: int | None) -> bool:
    if row["state"] == "forming":  # no strategy fired yet; it only suits the breakout style
        return strategy is None and min_agree <= 1 and style in (None, FORMING_STYLE)
    if style and not any(s["style"] == style for s in row["strategies"]):
        return False
    if strategy is not None and not any(s["id"] == strategy for s in row["strategies"]):
        return False
    return row["agree_count"] >= min_agree


def _order(row: dict) -> tuple:
    if row["state"] == "forming":
        dist = row["dist_pct"]
        return (1, 0, 0.0, 9e9 if dist is None else dist, row["symbol"])
    wr, n = _rate({"live": row["live"]})
    return (0, -row["agree_count"], -wr, row["leaders_rank"] or 9e9, row["symbol"])


@router.get("/ideas")
def ideas(
    style: str | None = None,
    min_agree: int = Query(1, ge=0, le=50),
    strategy: int | None = None,
) -> dict:
    """`{as_of, rows}`: flagged stocks (most agreeing strategies first), then forming setups."""
    radar = frames.setting("swing_radar") or {}
    forming = {r["symbol"]: r for r in radar.get("rows", []) if r.get("state") == "forming"}
    # A forming row has no strategy, so the summary's regime_fit is always false: judge its own style
    # against today's regime instead (one more settings row, only when there are forming rows).
    regime = ((frames.setting(summaries.HOME_KEY) or {}).get("regime") or {}) if forming else {}
    fits = FORMING_STYLE in (regime.get("suits") or [])
    marks = ",".join("?" for _ in forming)
    sql = (
        "SELECT m.symbol, m.as_of, m.data, s.name FROM symbol_summary m "
        "LEFT JOIN symbols s ON s.symbol = m.symbol WHERE json_extract(m.data, '$.agree_count') > 0"
        + (f" OR m.symbol IN ({marks})" if forming else "")
    )
    with db.tx() as c:
        try:
            got = c.execute(sql, tuple(forming)).fetchall()
            holding = positions.held_kinds(c)
        except (sqlite3.OperationalError, ValueError) as e:  # new code before the drain's migration
            if "no such table" not in str(e).lower():
                raise
            got, holding = [], {}
    out: dict[str, dict] = {}
    as_of: str | None = None
    for r in got:
        d = json.loads(r["data"])
        as_of = max(filter(None, (as_of, r["as_of"])), default=None)
        if d.get("agree_count"):
            out[r["symbol"]] = _flagged(r["symbol"], r["name"], d)
        elif r["symbol"] in forming:
            out[r["symbol"]] = _forming(forming[r["symbol"]], d, fits)
    seen = set(out)
    for sym, r in forming.items():  # forming stocks with no summary row yet
        if sym not in seen:
            out[sym] = _forming(r, None, fits)
    rows = sorted((r for r in out.values() if _keep(r, style, min_agree, strategy)), key=_order)
    rows = [{**r, "held": holding.get(r["symbol"])} for r in rows]
    return {"as_of": as_of or radar.get("as_of"), "rows": rows}

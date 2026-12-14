"""Home page extras: data freshness and the "since you were away" lists, folded into `/api/home` (N042)."""

from datetime import date

from fastapi import APIRouter

from app import db, timeutil
from app.analytics import frames
from app.api import positions as positions_api
from app.jobs import runner
from app.sources import store

router = APIRouter()

STALE_DAYS = 4  # a weekend plus one holiday; older than this and prices look out of date
LIST_LIMIT = 20


def _plan_built(c) -> dict | None:
    """When the evening build (SPEC §22.9) last finished: {day, at, minutes}, or None before the first."""
    try:
        built = db.get_setting("evening_build", c)
    except KeyError:
        return None
    if not built or "day" not in built:
        return None
    return {"day": built["day"], "at": built["at"], "minutes": built.get("minutes")}


def _data_facts() -> dict:
    """The two `/data/health` numbers the dashboard shows, without the rest of its counts, and when
    tonight's plan was built."""
    with db.read() as c:
        return {
            "last_trading_date": frames.last_trading_date(c),
            "checks_open": c.execute("SELECT COUNT(*) FROM price_checks WHERE status='open'").fetchone()[0],
            "plan_built": _plan_built(c),
        }


def _data_status() -> dict:
    last = frames.memo("dashboard.data", _data_facts)
    last_date = last["last_trading_date"]
    stale = True
    if last_date:
        stale = (timeutil.today() - date.fromisoformat(last_date)).days > STALE_DAYS
    status = runner.status()
    return {
        "last_trading_date": last_date,
        "stale": stale,
        "updating": status["updating"],
        "checks_open": last["checks_open"],
        "plan_built": last.get("plan_built"),
    }


def _moves(c, open_positions: list[dict], visit_day: str) -> list[dict]:
    """% change of each open position since the visit day's close: batched key seeks, no frames (§17.5)."""
    held = [p for p in open_positions if p["entry_date"] <= visit_day]
    before = frames.closes_on({p["symbol"]: visit_day for p in held}, c)
    moves = []
    for p in held:
        then, now = before.get(p["symbol"].upper()), p.get("last_close")
        if now is not None:
            now *= p.get("price_scale", 1.0)  # back to today's adjusted prices, like `then`
        if then and now is not None:
            change = round((now / then - 1) * 100, 2)
            moves.append({"symbol": p["symbol"], "change_pct_since_visit": change, "paper": bool(p["paper"])})
    return moves


def _since(c, last_visit: str, open_positions: list[dict]) -> dict:
    day, stamp = last_visit[:10], last_visit[:19]
    # `col > after` matches `substr(col,1,19) > stamp` for ISO strings, but can use an index: U+FFFF sorts
    # after anything that follows the seconds (".", "+", "Z"), so the visit's own second stays excluded.
    after = stamp + "\uffff" if len(stamp) == 19 else stamp
    alert_cats = [cat["category"] for cat in store._categories() if cat.get("alert")]
    new_alerts = [
        dict(r)
        for r in c.execute(
            "SELECT * FROM alerts WHERE created_at > ? ORDER BY created_at DESC LIMIT ?",
            (after, LIST_LIMIT),
        )
    ]
    screens: dict[str, list[str]] = {}
    for r in c.execute(
        "SELECT s.name, r.symbol FROM strategy_results r JOIN strategies s ON s.id=r.strategy_id "
        "WHERE r.first_seen > ? AND s.enabled=1 ORDER BY s.name, r.symbol",
        (day,),
    ):
        screens.setdefault(r["name"], []).append(r["symbol"])
    symbols = sorted(
        {r["symbol"] for r in c.execute("SELECT symbol FROM watchlist")}
        | {p["symbol"] for p in open_positions}
    )
    news: list[dict] = []
    if symbols and alert_cats:
        sm = ",".join("?" * len(symbols))
        cm = ",".join("?" * len(alert_cats))
        news = [
            dict(r)
            for r in c.execute(
                "SELECT id, symbol, ts, category, headline, url FROM announcements "
                f"WHERE ts > ? AND symbol IN ({sm}) AND category IN ({cm}) "
                "ORDER BY ts DESC LIMIT ?",
                (after, *symbols, *alert_cats, LIST_LIMIT),
            )
        ]
    return {
        "last_visit_at": last_visit,
        "alerts": new_alerts,
        "new_in_screens": [{"screen": k, "symbols": v} for k, v in screens.items()],
        "positions": _moves(c, open_positions, day),
        "announcements": news,
    }


def extras(open_positions: list[dict] | None = None) -> dict:
    """{data, since}: the freshness line and, once there is a last visit, what changed since it."""
    if open_positions is None:
        open_positions = positions_api.list_positions("open")
    with db.read() as c:  # one connection for the small reads: each one is a round trip on Vercel (§17.5)
        last_visit = db.get_setting("last_visit_at", c)
        since = _since(c, last_visit, open_positions) if last_visit else None
    return {"data": _data_status(), "since": since}


@router.post("/home/visit")
def visit() -> dict:
    now = timeutil.now_iso()
    db.set_setting("last_visit_at", now)
    return {"last_visit_at": now}

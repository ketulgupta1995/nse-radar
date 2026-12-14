"""N043: GET /api/ideas groups flagged stocks per symbol and adds forming radar setups."""

import json

from app import db

PLAN = {"entry": 100.0, "stop": 95.0, "target": 110.0, "rr": 2.0}


def _strat(i: int, style: str, n: int, wr: float | None, plan: dict | None = None) -> dict:
    return {"id": i, "name": f"S{i}", "style": style, "plan": plan or {**PLAN, "entry": 100.0 + i},
            "live": {"n": n, "win_rate": wr}}  # fmt: skip


def _row(strats: list[dict], rank: int | None = 5, fit: bool = True) -> dict:
    return {"last_close": 101.0, "change_pct": 1.5, "strategies": strats, "agree_count": len(strats),
            "sector": {"name": "Alpha", "rs_1m": 2.0, "rank": 1, "of": 5}, "broker": None,
            "next_results": None, "leaders_rank": rank, "regime_fit": fit}  # fmt: skip


def _seed(rows: dict[str, dict]) -> None:
    with db.tx() as c:
        for sym, d in rows.items():
            c.execute("INSERT OR IGNORE INTO symbols(symbol, name, in_universe) VALUES (?,?,1)",
                      (sym, f"N {sym}"))  # fmt: skip
            c.execute("INSERT OR REPLACE INTO symbol_summary(symbol, as_of, data) VALUES (?,?,?)",
                      (sym, "2026-11-06", json.dumps(d)))  # fmt: skip


def _forming(sym: str) -> dict:
    return {"symbol": sym, "name": f"N {sym}", "state": "forming", "strategies": [], "close": 98.0,
            "trigger": 100.0, "stop": 94.0, "target": 118.0, "risk_pct": 6.0, "dist_pct": 2.0,
            "rs63": 3.0, "industry": None}  # fmt: skip


def test_empty(client):
    assert client.get("/api/ideas").json() == {"as_of": None, "rows": []}


def test_groups_per_symbol_best_record_plan(client):
    a, b = _strat(1, "breakout", 30, 40.0), _strat(2, "quality", 25, 70.0)
    _seed({"AAA": _row([a, b]), "BBB": _row([_strat(3, "dip", 3, None)], rank=2), "CCC": _row([])})
    r = client.get("/api/ideas").json()
    assert r["as_of"] == "2026-11-06"
    assert [x["symbol"] for x in r["rows"]] == ["AAA", "BBB"]  # most strategies first; CCC isn't flagged
    top = r["rows"][0]
    assert top["agree_count"] == 2 and top["state"] == "flagged" and top["name"] == "N AAA"
    assert [s["id"] for s in top["strategies"]] == [1, 2]
    assert set(top["strategies"][0]) == {"id", "name", "style", "card"}
    assert top["plan"]["entry"] == 102.0  # the plan of the best-record strategy (id 2, 70%)
    assert top["live"] == {"n": 55, "win_rate": 53.6}
    assert top["sector"]["name"] == "Alpha" and top["regime_fit"] is True and top["leaders_rank"] == 5


def test_filters(client):
    _seed({
        "AAA": _row([_strat(1, "breakout", 1, None), _strat(2, "quality", 1, None)]),
        "BBB": _row([_strat(2, "quality", 1, None)]),
        "DDD": _row([_strat(3, "dip", 1, None)]),
    })  # fmt: skip
    syms = lambda q: [x["symbol"] for x in client.get(f"/api/ideas{q}").json()["rows"]]  # noqa: E731
    assert syms("?style=quality") == ["AAA", "BBB"]
    assert syms("?style=dip") == ["DDD"]
    assert syms("?min_agree=2") == ["AAA"]
    assert syms("?strategy=2") == ["AAA", "BBB"]
    assert syms("?strategy=2&style=dip") == []


def test_forming_rows(client):
    _seed({"AAA": _row([_strat(1, "breakout", 1, None)]), "FFF": _row([], rank=9), "GGG": _row([])})
    db.set_setting("swing_radar", {"at": "x", "as_of": "2026-11-06", "rows": [
        _forming("FFF"), _forming("HHH"), _forming("AAA"),
        {**_forming("GGG"), "state": "triggered"}]})  # fmt: skip
    rows = client.get("/api/ideas").json()["rows"]
    got = [(x["symbol"], x["state"]) for x in rows]
    assert got == [("AAA", "flagged"), ("FFF", "forming"), ("HHH", "forming")]
    f = rows[1]
    assert f["agree_count"] == 0 and f["strategies"] == [] and f["leaders_rank"] == 9
    assert f["plan"] == {"entry": 100.0, "stop": 94.0, "target": 118.0, "rr": 3.0}
    assert f["trigger"] == 100.0 and f["dist_pct"] == 2.0 and f["sector"]["name"] == "Alpha"
    assert rows[2]["sector"] is None  # no summary row for HHH yet
    assert f["regime_fit"] is False  # no regime stored yet
    only = client.get("/api/ideas?style=quality").json()["rows"]
    assert [x["symbol"] for x in only] == []  # forming setups only suit breakout
    assert [x["symbol"] for x in client.get("/api/ideas?min_agree=2").json()["rows"]] == []
    assert "FFF" in [x["symbol"] for x in client.get("/api/ideas?style=breakout").json()["rows"]]


def test_forming_rows_fit_the_regime_by_their_own_style(client):
    _seed({"FFF": _row([], fit=False)})
    db.set_setting("swing_radar", {"at": "x", "as_of": "2026-11-06", "rows": [_forming("FFF")]})
    db.set_setting("home_snapshot", {"regime": {"label": "trending up", "suits": ["breakout", "trend"]}})
    assert client.get("/api/ideas").json()["rows"][0]["regime_fit"] is True

"""N039: precomputed stock summaries, regime and the Home snapshot (SPEC §19.4, §19.5)."""

import json

import numpy as np
import pandas as pd
import pytest
from test_signals_outcome import world  # noqa: F401

from app import db, timeutil
from app.analytics import frames, indicators, sectors, summaries
from app.jobs import registry, runner
from app.jobs.defs import summaries_build  # noqa: F401
from app.sources.base import Bar, IndexBar
from app.sources.store import save_bars, save_index

N = 300
DAYS = [d.date().isoformat() for d in pd.bdate_range(end="2026-11-06", periods=N)]
RATES = {"A1": 0.010, "A2": 0.006, "A3": 0.002, "B1": -0.001, "B2": -0.003, "B3": 0.004}
SECTOR = {"A1": "Alpha", "A2": "Alpha", "A3": "Alpha", "B1": "Beta", "B2": "Beta", "B3": "Beta"}


def _prices(rate: float) -> np.ndarray:
    return 100 * (1 + rate) ** np.arange(N)


def _index(name: str, values) -> None:
    with db.tx() as c:
        save_index("px", [IndexBar(name, d, float(v)) for d, v in zip(DAYS, values, strict=True)], c)
    frames.invalidate()


@pytest.fixture
def uni(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(timeutil, "today", lambda: pd.Timestamp("2026-11-09").date())
    with db.tx() as c:
        c.execute("UPDATE symbols SET in_universe=0 WHERE symbol='S00'")
        for s, r in RATES.items():
            c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES (?,?,1)", (s, f"Name {s}"))
            save_bars("px", [Bar(s, d, p, p + 1, p - 1, p, 1000.0)
                             for d, p in zip(DAYS, _prices(r), strict=True)], c)  # fmt: skip
        c.executemany(
            "INSERT INTO classification(symbol, macro, sector, industry, basic_industry, pe, source, "
            "fetched_at) VALUES (?,?,?,?,?,?,'t','x')",
            [(s, "M", sec, "I", None, 20.0) for s, sec in SECTOR.items()],
        )
    frames.forget_classification()
    frames.invalidate()
    db.set_setting("sector_snapshot", sectors.snapshot(list(RATES)))
    return list(RATES)


def _strategy(style: str) -> dict:
    with db.tx() as c:
        return dict(
            c.execute("SELECT id, name, exits FROM strategies WHERE style=? ORDER BY id", (style,)).fetchone()
        )


def _fire(sid: int, *symbols: str) -> None:
    with db.tx() as c:
        c.executemany(
            "INSERT INTO strategy_results(strategy_id, symbol, as_of, values_json, first_seen) "
            "VALUES (?,?,?,'{}',?)", [(sid, s, DAYS[-1], DAYS[-1]) for s in symbols])  # fmt: skip


def _build(uni_syms):
    return summaries.build(uni_syms, frames.symbol_names())


def test_summary_fields(uni):
    brk, qual = _strategy("breakout"), _strategy("quality")
    exits = [{"type": "stop_atr", "params": {"k": 2}}, {"type": "target_atr", "params": {"k": 4}}]
    with db.tx() as c:
        c.execute("UPDATE strategies SET exits=? WHERE id=?", (json.dumps(exits), brk["id"]))
        c.executemany(
            "INSERT INTO research_reports(source, report_id, date, symbol, stock, author, type, target, "
            "first_seen_at, fetched_at) VALUES ('t',?,?,'A1','A1','x','Buy',?,'x','x')",
            [("1", "2026-10-20", 300.0), ("2", "2026-10-30", 500.0), ("3", "2025-01-02", 9999.0)],
        )
        c.execute("INSERT INTO events(source, symbol, date, purpose, fetched_at) "
                  "VALUES ('t','A1','2026-11-12','Financial Results','x')")  # fmt: skip
    _fire(brk["id"], "A1", "A2")
    _fire(qual["id"], "A1")
    db.set_setting("strategy_records", {"at": "x", "records": {
        str(brk["id"]): {"live": {"n": 12, "win_rate": 55.0}}}})  # fmt: skip
    res = _build(uni)
    a1 = res["rows"]["A1"]
    assert set(a1) == {"last_close", "change_pct", "strategies", "agree_count", "sector", "broker",
                       "next_results", "leaders_rank", "regime_fit"}  # fmt: skip
    assert a1["agree_count"] == 2 and a1["last_close"] == pytest.approx(_prices(RATES["A1"])[-1], abs=0.01)
    assert a1["change_pct"] == pytest.approx(1.0, abs=0.01)
    s = next(x for x in a1["strategies"] if x["id"] == brk["id"])
    assert s["live"] == {"n": 12, "win_rate": 55.0} and s["style"] == "breakout"
    frame = frames.load_frame("A1")
    atr = float(indicators.compute("atr", frame, None, n=14).iloc[-1])
    close = float(frame["close"].iloc[-1])
    assert s["plan"]["entry"] == pytest.approx(close, abs=0.01)
    assert s["plan"]["stop"] == pytest.approx(close - 2 * atr, abs=0.01)
    assert s["plan"]["target"] == pytest.approx(close + 4 * atr, abs=0.01)
    assert s["plan"]["rr"] == pytest.approx(2.0, abs=0.01)
    other = next(x for x in a1["strategies"] if x["id"] == qual["id"])
    assert other["live"] == {"n": 0, "win_rate": None} and other["plan"] is not None
    assert a1["sector"] == {"name": "Alpha", "rs_1m": a1["sector"]["rs_1m"], "rank": 1, "of": 2}
    assert a1["sector"]["rs_1m"] > 0
    assert a1["broker"]["n"] == 2 and a1["broker"]["avg_target"] == 400.0  # the 2025 report is too old
    assert a1["broker"]["latest_date"] == "2026-10-30"
    assert a1["broker"]["upside_pct"] == pytest.approx((400 / close - 1) * 100, abs=0.01)
    assert a1["next_results"] == {"date": "2026-11-12", "days": 3}
    assert res["rows"]["A3"]["strategies"] == [] and res["rows"]["A3"]["broker"] is None
    assert res["rows"]["A3"]["next_results"] is None


def test_leaders_and_laggards_order(uni):
    res = _build(uni)
    assert [b["symbol"] for b in res["board"]] == ["A1", "A2", "B3", "A3", "B1", "B2"]
    assert [res["rows"][s]["leaders_rank"] for s in ("A1", "B2")] == [1, 6]
    home = summaries.home_snapshot(res, set())
    assert [x["symbol"] for x in home["leaders"]] == ["A1", "A2", "B3", "A3", "B1", "B2"]
    assert [x["symbol"] for x in home["laggards"]] == ["B2", "B1", "A3", "B3", "A2", "A1"]
    top = home["leaders"][0]
    assert top["sector"] == "Alpha" and top["rs_63"] > top["rs_21"]
    assert set(top) == {"symbol", "name", "sector", "rs_5", "rs_21", "rs_63", "change_pct"}
    assert [s["name"] for s in home["sectors"]] == ["Alpha", "Beta"]


@pytest.mark.parametrize(
    ("vs200", "trend", "vix", "label", "suits", "fear"),
    [
        (5.0, 0.6, 13.0, "trending up", ["breakout", "trend"], False),
        (5.0, 0.1, 13.0, "choppy", ["pullback", "dip", "quality"], False),
        (-4.0, 0.7, 14.0, "falling", ["quality"], False),
        (3.0, 0.5, 24.0, "trending up", ["breakout", "trend"], True),
        (-2.0, 0.1, 21.0, "falling", ["quality"], True),
        (None, None, None, None, [], False),
    ],
)
def test_regime_labels(vs200, trend, vix, label, suits, fear):
    assert summaries.classify(vs200, trend, vix) == {"label": label, "suits": suits, "high_fear": fear}


def test_regime_from_stored_series(uni):
    _index("NIFTY 50", 1000 * 1.004 ** np.arange(N))  # steady climb: above its 200-day, trendy
    _index("INDIA VIX", [13.0] * N)
    reg = summaries.regime()
    assert reg["label"] == "trending up" and reg["trendiness"] == pytest.approx(1.0)
    assert reg["nifty_vs_200dma_pct"] > 0 and reg["vix"] == 13.0 and reg["high_fear"] is False
    assert reg["breadth_pct"] is None or 0 <= reg["breadth_pct"] <= 100  # too few stocks for breadth

    _index("NIFTY 50", 1000 * 0.996 ** np.arange(N))
    _index("INDIA VIX", [13.0] * (N - 1) + [26.0])
    reg = summaries.regime()
    assert reg["label"] == "falling" and reg["high_fear"] is True and reg["suits"] == ["quality"]

    flat = 1000 + 5 * np.sin(np.arange(N) * 1.5)  # zig-zags around its average
    _index("NIFTY 50", np.append(flat[:-1], 1002.0))
    assert summaries.regime()["label"] == "choppy"


def test_regime_falls_back_to_nifty_500_when_nifty_50_is_short(uni):
    _index(frames.INDEX_NAME, 1000 * 1.004 ** np.arange(N))
    with db.tx() as c:
        save_index("px", [IndexBar("NIFTY 50", d, 900.0) for d in DAYS[-50:]], c)  # 50 bars only
    frames.invalidate()
    assert summaries.regime()["label"] == "trending up"  # from the Nifty 500, not None


def test_regime_fit_follows_firing_styles(uni):
    brk, dip = _strategy("breakout"), _strategy("dip")
    _fire(brk["id"], "A1")
    _fire(dip["id"], "A2")
    _index("NIFTY 50", 1000 * 1.004 ** np.arange(N))  # trending up suits breakout, trend
    rows = _build(uni)["rows"]
    assert rows["A1"]["regime_fit"] is True and rows["A2"]["regime_fit"] is False
    assert rows["A3"]["regime_fit"] is False


def test_disabled_strategy_is_ignored(uni):
    brk = _strategy("breakout")
    _fire(brk["id"], "A1")
    with db.tx() as c:
        c.execute("UPDATE strategies SET enabled=0 WHERE id=?", (brk["id"],))
    assert _build(uni)["rows"]["A1"]["strategies"] == []


def test_each_strategy_entry_carries_its_report_card(uni):
    """N055: one card per strategy, built once per run and shared by every stock the strategy flags."""
    brk, qual = _strategy("breakout"), _strategy("quality")
    _fire(brk["id"], "A1", "A2")
    _fire(qual["id"], "A1")
    with db.tx() as c:
        c.execute("UPDATE strategies SET enabled=0 WHERE id=?", (qual["id"],))  # switched off: no card shown
    rows = _build(uni)["rows"]
    a1, a2 = rows["A1"]["strategies"], rows["A2"]["strategies"]
    assert [s["id"] for s in a1] == [brk["id"]]
    assert a1[0]["card"] == a2[0]["card"]
    assert a1[0]["card"] == {"verdict": None, "test": None, "live": {
        "since": None, "closed": 0, "up": 0, "avg_excess_pct": None, "enough": False,
        "new_rules": False}}  # fmt: skip


def test_job_writes_rows_home_and_changes(uni):
    assert registry.get("summaries_build").default_schedule["kind"] == "manual"  # evening build (§22.9)
    brk = _strategy("breakout")
    _fire(brk["id"], "A1")
    with db.tx() as c:
        c.execute("INSERT INTO watchlist(symbol, added_at) VALUES ('A1','x')")
        c.execute("INSERT INTO watchlist(symbol, added_at) VALUES ('B2','x')")
    _index("NIFTY 50", 1000 * 1.004 ** np.arange(N))
    runner.enqueue("summaries_build")
    runner.run_one()
    with db.tx() as c:
        run = c.execute("SELECT status, message FROM job_runs").fetchone()
        stored = {r["symbol"] for r in c.execute("SELECT symbol FROM symbol_summary")}
    assert run["status"] == "done" and run["message"] == "6 summaries, market: trending up"
    assert stored == set(RATES)  # the universe (S00 is switched off)
    home = db.get_setting("home_snapshot")
    assert home["regime"]["label"] == "trending up" and home["plan"] == ["A1"]
    assert home["changed_overnight"] == []  # nothing to compare with on the first build
    _fire(_strategy("quality")["id"], "B2")  # a new match appears before the next build
    runner.enqueue("summaries_build")
    runner.run_one()
    home = db.get_setting("home_snapshot")
    assert home["changed_overnight"] == [{"symbol": "B2", "reason": "new strategy match"}]
    assert home["plan"] == ["A1", "B2"]  # watchlisted flagged stocks, most agreement first


def test_routes_null_before_first_build(client):
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('X1','X',1)")
    r = client.get("/api/symbols/X1/summary")
    assert r.status_code == 200
    assert r.json() == {"symbol": "X1", "as_of": None, "data": None, "unseen_alerts": 0,
                        "watch": None, "position": None}  # fmt: skip
    assert client.get("/api/symbols/NOPE/summary").status_code == 404
    home = client.get("/api/home").json()
    assert home["at"] is None and home["plan"] == [] and home["unseen_alerts"] == 0
    assert home["watchlist_stages"] == {"watching": 0, "ready": 0, "bought": 0, "sold": 0}


def test_routes_read_the_row_and_live_parts(client):
    data = {"last_close": 10.0, "strategies": [], "agree_count": 0}
    with db.tx() as c:
        c.executemany("INSERT INTO symbols(symbol, name, in_universe) VALUES (?,?,1)",
                      [("X1", "X"), ("X2", "Y"), ("X3", "Z")])  # fmt: skip
        c.execute("INSERT INTO symbol_summary(symbol, as_of, data) VALUES ('X1','2026-11-06',?)",
                  (json.dumps(data),))  # fmt: skip
        c.executemany("INSERT INTO watchlist(symbol, added_at) VALUES (?, 'x')", [("X1",), ("X2",), ("X3",)])
        c.execute("INSERT INTO positions(symbol, qty, entry_date, entry_price, stop, target, status, "
                  "created_at) VALUES ('X1', 5, '2026-11-02', 9.0, 8.0, 12.0, 'open', 'x')")  # fmt: skip
        c.execute("INSERT INTO positions(symbol, qty, entry_date, entry_price, status, exit_date, exit_price,"
                  " created_at) VALUES ('X2', 5, '2026-10-02', 9.0, 'closed', ?, 10.0, 'x')",
                  (timeutil.today().isoformat(),))  # fmt: skip
        for i, (sym, seen) in enumerate((("X1", None), ("X1", None), ("X1", "t"), ("X2", None))):
            c.execute("INSERT INTO alerts(kind, symbol, message, dedupe_key, created_at, seen_at) "
                      "VALUES ('k',?,'m',?, 'x', ?)", (sym, f"k{i}", seen))  # fmt: skip
    r = client.get("/api/symbols/x1/summary").json()
    assert r["data"] == data and r["as_of"] == "2026-11-06" and r["unseen_alerts"] == 2
    assert r["watch"] == {"stage": "bought", "plan": None, "starred": False}
    assert r["position"]["qty"] == 5 and r["position"]["entry_price"] == 9.0
    r = client.get("/api/symbols/X2/summary").json()
    assert r["data"] is None and r["watch"]["stage"] == "sold" and r["position"] is None
    home = client.get("/api/home").json()
    assert home["watchlist_stages"] == {"watching": 1, "ready": 0, "bought": 1, "sold": 1}
    assert home["unseen_alerts"] == 3
    with db.tx() as c:
        db.set_setting("home_snapshot", {"at": "t", "regime": {"label": "choppy"}, "plan": ["X1"],
                                         "leaders": [], "laggards": [], "sectors": [],
                                         "changed_overnight": []}, c)  # fmt: skip
    frames.invalidate()
    assert client.get("/api/home").json()["plan"] == ["X1"]


def test_macro_tiles_and_route(uni, client):
    empty = client.get("/api/markets/macro").json()  # before the first build: four tiles, no data
    assert [t["key"] for t in empty["tiles"]] == ["NIFTY 50", "INDIA VIX", "BRENT", "USDINR"]
    assert all(t["last"] is None and t["spark"] == [] for t in empty["tiles"])
    _index("NIFTY 50", 1000 * 1.004 ** np.arange(N))
    _index("INDIA VIX", [13.0] * N)  # BRENT and USDINR are left out on purpose
    runner.enqueue("summaries_build")
    runner.run_one()
    tiles = {t["key"]: t for t in client.get("/api/markets/macro").json()["tiles"]}
    nifty = 1000 * 1.004 ** (N - 1)
    assert tiles["NIFTY 50"]["last"] == pytest.approx(nifty, abs=0.01)
    assert tiles["NIFTY 50"]["change_1m_pct"] > 0
    assert len(tiles["NIFTY 50"]["spark"]) == summaries.SPARK_POINTS
    assert tiles["INDIA VIX"]["change_1m_pct"] == 0.0
    assert tiles["BRENT"]["last"] is None and tiles["USDINR"]["change_1m_pct"] is None


def test_reports_filter_by_sector(uni, client):
    with db.tx() as c:
        c.executemany(
            "INSERT INTO research_reports(source, report_id, date, symbol, stock, author, type, "
            "first_seen_at, fetched_at) VALUES ('t',?,'2026-11-06',?,'n','a','Buy','x','x')",
            [("1", "A1"), ("2", "B1")],
        )
    assert {r["symbol"]: r["sector"] for r in client.get("/api/research/reports").json()} == {
        "A1": "Alpha", "B1": "Beta"}  # fmt: skip
    only = client.get("/api/research/reports", params={"sector": "Beta"}).json()
    assert [r["symbol"] for r in only] == ["B1"]

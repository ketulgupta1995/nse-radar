"""My trades (N044, SPEC §19.6): plan columns, stage rule, quick buy, migration 021."""

import importlib.util
import json
import sqlite3
from pathlib import Path

from test_positions import seed

from app import db, timeutil
from app.analytics import summaries


def _strategy(style: str) -> int:
    with db.tx() as c:
        row = c.execute("SELECT id FROM strategies WHERE style=? ORDER BY id LIMIT 1", (style,)).fetchone()
    return row["id"]


def test_reached_direction():
    assert summaries.reached(101, 100, 90, "breakout") and summaries.reached(99.1, 100, 90, "trend")
    assert not summaries.reached(98.9, 100, 90, "breakout")  # a breakout still has 1%+ to climb
    assert summaries.reached(99, 100, 90, "pullback") and summaries.reached(101, 100, 90, "dip")
    assert not summaries.reached(101.5, 100, 90, "pullback")  # a dip buy still has to come down
    assert not summaries.reached(90, 100, 90, "breakout")  # at the stop
    assert not summaries.reached(89, 100, 90, "dip")


def _stage(sym="AAA") -> str:
    with db.tx() as c:
        return summaries.stages(c, [sym])[sym]


def test_stage_rules(client):
    seed()  # AAA closes at 100
    brk, dip = _strategy("breakout"), _strategy("pullback")
    client.post("/api/watchlist", json={"symbol": "AAA"})
    assert _stage() == "watching"  # no plan
    client.patch("/api/watchlist/AAA", json={"plan": {"entry": 99.5, "stop": 90, "target": 120}})
    with db.tx() as c:
        c.execute("UPDATE watchlist SET strategy_id=?", (brk,))
    assert _stage() == "ready"  # 100 is above a breakout entry
    client.patch("/api/watchlist/AAA", json={"plan": {"entry": 105, "stop": 90, "target": 120}})
    assert _stage() == "watching"  # still 5% below the breakout level
    with db.tx() as c:
        c.execute("UPDATE watchlist SET strategy_id=?", (dip,))
    assert _stage() == "ready"  # a dip buy at 105 is already reached from above
    client.patch("/api/watchlist/AAA", json={"plan": {"entry": 80, "stop": 70, "target": 120}})
    assert _stage() == "watching"
    with db.tx() as c:  # below the stop is never ready
        c.execute("UPDATE watchlist SET plan_entry=101, plan_stop=100.5")
    assert _stage() == "watching"
    pid = client.post("/api/positions/quick", json={"symbol": "AAA", "qty": 10}).json()["id"]
    assert _stage() == "bought"
    exit_answers = {"exit_price": 110, "exit_reason": "target", "thesis_right": "yes", "lesson": "ok"}
    client.post(f"/api/positions/{pid}/close", json={"exit_date": timeutil.today().isoformat(),
                                                     "answers": exit_answers})
    assert _stage() == "sold"
    with db.tx() as c:  # closed long ago: back to watching
        c.execute("UPDATE positions SET exit_date='2020-01-01'")
    assert _stage() == "watching"


def test_watchlist_plan_from_strategy_and_patch(client):
    seed()
    sid = _strategy("breakout")
    summary = {"strategies": [{"id": sid, "live": {"n": 0, "win_rate": None},
                               "plan": {"entry": 100, "stop": 92, "target": 116, "rr": 2}}]}
    with db.tx() as c:
        c.execute("INSERT INTO symbol_summary(symbol, as_of, data) VALUES ('AAA','2026-10-28',?)",
                  (json.dumps(summary),))
    added = client.post("/api/watchlist", json={"symbol": "AAA", "strategy_id": sid, "note": "n"})
    assert added.status_code == 200
    row = client.get("/api/watchlist").json()[0]
    assert row["plan"] == {"entry": 100, "stop": 92, "target": 116} and row["strategy_id"] == sid
    assert row["stage"] == "ready" and row["last_close"] == 100 and row["starred"] is False
    r = client.patch("/api/watchlist/AAA", json={"starred": True, "note": "later"}).json()
    assert r["starred"] is True and r["note"] == "later" and r["plan"]["stop"] == 92
    bad = client.patch("/api/watchlist/AAA", json={"plan": {"entry": 100, "stop": 110, "target": 120}})
    assert bad.status_code == 400
    assert client.patch("/api/watchlist/ZZZ", json={"starred": True}).status_code == 404
    client.post("/api/watchlist", json={"symbol": "AAA", "plan": {"entry": 98, "stop": 90, "target": 110}})
    assert client.get("/api/watchlist").json()[0]["plan"]["entry"] == 98  # an explicit plan replaces it
    assert client.get("/api/symbols/AAA/summary").json()["watch"]["plan"]["entry"] == 98


def test_quick_buy_fills_from_plan(client):
    seed()
    client.post("/api/watchlist", json={"symbol": "AAA", "plan": {"entry": 100, "stop": 95, "target": 110}})
    p = client.post("/api/positions/quick", json={"symbol": "aaa"}).json()
    assert p["entry_price"] == 100 and p["stop"] == 95 and p["target"] == 110
    # a real buy at ladder stage 1 risks at most Rs 500 (stage 2's cap), not 1% of Rs 5 lakh: 500 / 5
    assert p["qty"] == 100 and p["entry_date"] == timeutil.today().isoformat()
    assert p["time_stop_date"] is not None
    with db.tx() as c:
        assert c.execute("SELECT entry_checklist_id FROM positions").fetchone()[0] is None
        assert c.execute("SELECT COUNT(*) FROM checklists").fetchone()[0] == 0
    assert client.get("/api/positions").json()[0]["id"] == p["id"]


def test_quick_buy_with_only_a_symbol_and_overrides(client):
    seed()  # not on the watchlist: stop and target come from suggest() (ATR 4, k 2)
    p = client.post("/api/positions/quick", json={"symbol": "AAA"}).json()
    assert p["entry_price"] == 100 and p["stop"] == 92 and p["target"] == 116 and p["qty"] == 62  # 500 / 8
    paper = client.post("/api/positions/quick", json={"symbol": "AAA", "paper": True}).json()
    assert paper["qty"] == 625  # practice at stage 1 sizes with your own setting: 5000 / 8
    q = client.post("/api/positions/quick", json={"symbol": "AAA", "qty": 7, "entry_price": 101.5,
                                                  "entry_date": "2026-10-20"}).json()
    assert (q["qty"], q["entry_price"], q["entry_date"]) == (7, 101.5, "2026-10-20")
    bad = client.post("/api/positions/quick", json={"symbol": "AAA", "entry_date": "nope"})
    assert bad.status_code == 400
    assert client.post("/api/positions/quick", json={"symbol": "NOPE"}).status_code == 400


def test_notes_attach_a_checklist(client):
    seed()
    pid = client.post("/api/positions/quick", json={"symbol": "AAA"}).json()["id"]
    assert client.post(f"/api/positions/{pid}/notes", json={}).status_code == 400
    assert client.post(f"/api/positions/{pid}/notes", json={"thesis": "growth"}).status_code == 200
    client.post(f"/api/positions/{pid}/notes", json={"wrong_if": "below 90"})
    lists = client.get(f"/api/positions/{pid}/checklists").json()
    assert lists[0]["kind"] == "entry" and lists[0]["answers"] == {"thesis": "growth", "wrong_if": "below 90"}


def _migration():
    path = next(Path(db.MIGRATIONS_DIR).glob("021_*.py"))
    spec = importlib.util.spec_from_file_location("m021", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_migration_021_backfills_best_plan():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE watchlist (symbol TEXT PRIMARY KEY, added_at TEXT NOT NULL, note TEXT);"
        "CREATE TABLE symbol_summary (symbol TEXT PRIMARY KEY, as_of TEXT, data TEXT);"
        "INSERT INTO watchlist VALUES ('A','x',NULL),('B','x','keep'),('C','x',NULL);"
    )

    def strat(i, win, entry):
        return {"id": i, "live": {"n": 5, "win_rate": win}, "plan": {"entry": entry, "stop": 1, "target": 9}}

    conn.execute("INSERT INTO symbol_summary VALUES ('A','d',?)",
                 (json.dumps({"strategies": [strat(1, 40, 5), strat(2, 60, 6)]}),))
    conn.execute("INSERT INTO symbol_summary VALUES ('B','d',?)", (json.dumps({"strategies": []}),))
    _migration().migrate(conn)
    _migration().migrate(conn)  # safe to run twice
    rows = {r[0]: r[1:] for r in conn.execute(
        "SELECT symbol, strategy_id, plan_entry, plan_stop, plan_target, starred, note FROM watchlist")}
    assert rows["A"] == (2, 6, 1, 9, 0, None)  # the strategy with the better live win rate
    assert rows["B"] == (None, None, None, None, 0, "keep") and rows["C"][0] is None


def test_quick_buy_ignores_plan_levels_on_the_wrong_side(client):
    seed()  # AAA closes at 100; bought below the plan's stop: fall back to suggest()
    client.post("/api/watchlist", json={"symbol": "AAA", "plan": {"entry": 120, "stop": 110, "target": 140}})
    p = client.post("/api/positions/quick", json={"symbol": "AAA"}).json()
    assert p["entry_price"] == 100 and p["stop"] == 92 and p["target"] == 140


def test_quick_buy_rejects_an_unknown_symbol_even_with_a_price(client):
    seed()
    r = client.post("/api/positions/quick", json={"symbol": "NOPE", "entry_price": 50, "qty": 3})
    assert r.status_code == 400


def test_first_build_backfills_plans_once(client):
    seed()
    sid = _strategy("breakout")
    with db.tx() as c:
        c.execute("INSERT INTO watchlist(symbol, added_at) VALUES ('AAA','2026-10-01T09:00:00+05:30')")
        summary = {"strategies": [{"id": sid, "live": {"n": 3, "win_rate": 50},
                                   "plan": {"entry": 100, "stop": 92, "target": 116, "rr": 2}}]}
        c.execute("INSERT INTO symbol_summary(symbol, as_of, data) VALUES ('AAA','2026-10-28',?)",
                  (json.dumps(summary),))
        assert summaries.backfill_plans_once(c) == 1
        c.execute("UPDATE watchlist SET plan_entry=NULL, plan_stop=NULL, plan_target=NULL")
        assert summaries.backfill_plans_once(c) == 0  # only once: a cleared plan stays cleared
    row = client.get("/api/watchlist").json()[0]
    assert row["plan"] is None

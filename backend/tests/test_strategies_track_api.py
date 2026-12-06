import sqlite3
from datetime import date

from strategy_util import add_strategy

from app import db
from app.jobs import registry as jobs_registry
from app.jobs.defs import backtests_weekly as weekly
from app.signals import track

RULE = {"all": [{"left": {"ind": "rsi", "params": {"n": 14}}, "op": "<", "right": {"value": 60}}]}
M19 = db.MIGRATIONS_DIR / "019_track_record.py"


def add_signal(c, sid, source, symbol, as_of):
    cur = c.execute(
        "INSERT INTO signals(source, strategy_id, strategy_name, symbol, as_of, reasons, planned_entry, "
        "atr14, planned_stop, planned_target, exit_config, score_weights, app_version, bars_as_of, "
        "created_at) "
        "VALUES (?,?,'n',?,?,'[]',100,2,96,108,'{}','{}','x',?,'t')",
        (source, sid, symbol, as_of, as_of),
    )
    c.execute(
        "INSERT INTO signal_outcomes(signal_id, status, updated_at) VALUES (?,'pending','t')",
        (cur.lastrowid,),
    )
    return cur.lastrowid


def test_list_merges_the_precomputed_record(client):
    with db.tx() as c:
        sid = add_strategy(c, "Rec")
    rows = {r["id"]: r for r in client.get("/api/strategies").json()}
    assert rows[sid]["record"] is None  # before the first job run
    track.save_records()
    rec = {r["id"]: r for r in client.get("/api/strategies").json()}[sid]["record"]
    assert set(rec) == {"live", "bt12", "bt4y", "wf"} and rec["live"]["n"] == 0


def test_strategy_signals_are_paged_newest_first_with_replayed_rows(client):
    with db.tx() as c:
        sid = add_strategy(c, "Paged")
        other = add_strategy(c, "Other")
        ids = [add_signal(c, sid, "replay", f"S{i}", f"2026-11-{10 + i}") for i in range(3)]
        ids.append(add_signal(c, sid, "strategy", "S9", "2026-11-20"))
        add_signal(c, other, "strategy", "X", "2026-11-20")
        add_signal(c, sid, "shortlist", "Y", "2026-11-21")  # not a strategy row
    r = client.get(f"/api/strategies/{sid}/signals", params={"limit": 3}).json()
    got = [(s["symbol"], s["source"]) for s in r["rows"]]
    assert got == [("S9", "strategy"), ("S2", "replay"), ("S1", "replay")]
    assert r["rows"][0]["outcome"]["status"] == "pending" and r["next_cursor"]
    r2 = client.get(f"/api/strategies/{sid}/signals", params={"limit": 3, "cursor": r["next_cursor"]}).json()
    assert [s["symbol"] for s in r2["rows"]] == ["S0"] and r2["next_cursor"] is None
    assert client.get(f"/api/strategies/{sid}/signals", params={"cursor": "bad"}).status_code == 400
    assert client.get("/api/strategies/99999/signals").status_code == 404


def test_replay_job_is_registered_and_manual(client):  # the app discovers job modules
    assert jobs_registry.get("signals_replay").default_schedule == {"kind": "manual"}


def test_weekly_rows_carry_the_strategy_id():
    db.init_db()
    with db.tx() as c:
        c.execute("DELETE FROM strategies")
        sid = add_strategy(c, "Dips", RULE)
    weekly.make_rows(date(2026, 11, 29))
    with db.tx() as c:
        got = [r["strategy_id"] for r in c.execute("SELECT strategy_id FROM backtests ORDER BY id")]
    assert got == [sid, sid]


def test_migration_019_matches_old_weekly_rows_and_clears_outcomes():
    mod = __import__("importlib.util").util
    spec = mod.spec_from_file_location("m019", M19)
    m = mod.module_from_spec(spec)
    spec.loader.exec_module(m)
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE strategies(id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE backtests(id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE signals(id INTEGER PRIMARY KEY, strategy_id INTEGER, as_of TEXT);
        CREATE TABLE signal_outcomes(signal_id INTEGER PRIMARY KEY);
        INSERT INTO strategies VALUES (7, 'Dips'), (8, 'Other');
        INSERT INTO backtests VALUES (1, 'Weekly 12m: Dips'), (2, 'Weekly 4y: Dips'), (3, 'Mine'),
                                     (4, 'Weekly 4y: Gone');
        INSERT INTO signals VALUES (1, 7, '2026-11-10');
        INSERT INTO signal_outcomes VALUES (1);
        """
    )
    m.migrate(conn)
    m.migrate(conn)  # a rerun is harmless
    assert [r[0] for r in conn.execute("SELECT strategy_id FROM backtests ORDER BY id")] == [7, 7, None, None]
    assert conn.execute("SELECT COUNT(*) FROM signal_outcomes").fetchone()[0] == 0
    assert any(r[1] == "signals_strategy" for r in conn.execute("PRAGMA index_list(signals)"))


def test_list_and_patch_show_the_newest_signal_day(client):
    with db.tx() as c:
        sid = add_strategy(c, "Seen")
        other = add_strategy(c, "Quiet")
        add_signal(c, sid, "replay", "AAA", "2026-11-10")
        add_signal(c, sid, "strategy", "BBB", "2026-11-12")
        add_signal(c, sid, "shortlist", "CCC", "2026-11-20")  # not this strategy's own signal
    rows = {r["id"]: r for r in client.get("/api/strategies").json()}
    assert rows[sid]["last_signal"] == "2026-11-12" and rows[other]["last_signal"] is None
    assert client.patch(f"/api/strategies/{sid}", json={"pinned": True}).json()["last_signal"] == "2026-11-12"


def test_backtest_list_can_be_limited_to_one_strategy(client):
    with db.tx() as c:
        sid = add_strategy(c, "Weekly one")
        for name, strategy in (
            ("Weekly 12m: Weekly one", sid),
            ("Weekly 4y: Weekly one", sid),
            ("Other", None),
        ):
            c.execute(
                "INSERT INTO backtests(name, config, status, kind, created_at, strategy_id) "
                "VALUES (?,'{}','done','explore','2026-11-01T00:00:00',?)",
                (name, strategy),
            )
    assert len(client.get("/api/backtests").json()) == 3
    names = [b["name"] for b in client.get(f"/api/backtests?strategy_id={sid}").json()]
    assert names == ["Weekly 4y: Weekly one", "Weekly 12m: Weekly one"]

"""Paper trades (N051, SPEC §21): the flag, kept apart from real results, the record against the model."""

import sqlite3
from pathlib import Path

import pytest
from test_positions import exit_answers, seed

from app import db
from app.alerts.base import held

DAY = "2026-10-28"  # the seed's last bar


def buy(client, paper: bool, price: float = 100) -> dict:
    body = {"symbol": "AAA", "qty": 10, "entry_price": price, "entry_date": DAY, "paper": paper}
    r = client.post("/api/positions/quick", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def sell(client, pid: int, price: float) -> None:
    r = client.post(f"/api/positions/{pid}/close", json={"exit_date": DAY, "answers": exit_answers(price)})
    assert r.status_code == 200, r.text


def test_the_flag_is_saved_and_shown(client):
    seed()
    assert buy(client, paper=True)["paper"] is True
    assert buy(client, paper=False)["paper"] is False
    assert [p["paper"] for p in client.get("/api/positions?status=open").json()] == [False, True]


def test_journal_never_mixes_real_and_paper(client):
    seed()
    sell(client, buy(client, paper=True)["id"], 110)
    sell(client, buy(client, paper=False)["id"], 90)
    real = client.get("/api/journal/stats").json()
    paper = client.get("/api/journal/stats?paper=true").json()
    assert (real["closed"], real["win_rate"]) == (1, 0.0)
    assert (paper["closed"], paper["win_rate"]) == (1, 100.0)


def test_record_against_the_model_over_the_same_dates(client):
    assert client.get("/api/paper/summary").json() == {
        "since": None, "model": None,
        "you": {"closed": 0, "win_rate": None, "avg_return_pct": None, "open": 0, "pnl_inr": 0,
                "open_pnl_inr": None},
    }  # fmt: skip
    seed()
    sell(client, buy(client, paper=True)["id"], 110)
    buy(client, paper=True, price=95)  # still open; the latest close is 100
    buy(client, paper=False)  # real: left out
    with db.tx() as c:
        too_early = (100, 200, "2026-10-01")  # before your first paper trade: left out
        for entry, exit_, day in [(100, 120, DAY), (100, 90, DAY), too_early]:
            c.execute(
                "INSERT INTO model_trades(strategy_id, symbol, entry_date, entry_price, qty, exit_date, "
                "exit_price, status) VALUES (1, 'BBB', ?, ?, 10, ?, ?, 'closed')",
                (day, entry, DAY, exit_),
            )
    body = client.get("/api/paper/summary").json()
    assert body["since"] == DAY
    you, model = body["you"], body["model"]
    assert (you["closed"], you["open"], you["win_rate"]) == (1, 1, 100.0)
    assert you["open_pnl_inr"] == 50 and 0 < you["pnl_inr"] < 100  # ₹100 profit less costs
    assert you["avg_return_pct"] == pytest.approx(you["pnl_inr"] / 10, abs=0.1)
    assert (model["closed"], model["win_rate"]) == (2, 50.0)


def test_paper_alerts_say_so():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE p (symbol TEXT, paper INTEGER)")
    conn.execute("INSERT INTO p VALUES ('AAA', 1), ('BBB', 0)")
    assert [held(r) for r in conn.execute("SELECT * FROM p")] == ["AAA (paper)", "BBB"]
    assert held(conn.execute("SELECT 'CCC' AS symbol").fetchone()) == "CCC"  # before migration 026


def test_migration_026_adds_the_column_once():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE positions (id INTEGER PRIMARY KEY, symbol TEXT)")
    conn.execute("INSERT INTO positions(symbol) VALUES ('AAA')")
    sql = (Path(db.__file__).parent / "migrations" / "026_paper_positions.sql").read_text()
    db._run_sql(conn, sql)
    assert db._already_applied(conn, sql)
    assert conn.execute("SELECT paper FROM positions").fetchone() == (0,)


def test_a_paper_buy_before_the_migration_is_refused(client, monkeypatch):
    seed()
    monkeypatch.setattr(db, "has_column", lambda *a: False)
    body = {"symbol": "AAA", "qty": 10, "entry_price": 100, "entry_date": DAY}
    assert client.post("/api/positions/quick", json=body | {"paper": True}).status_code == 409
    r = client.post("/api/positions/quick", json=body)
    assert r.status_code == 200 and r.json()["paper"] is False

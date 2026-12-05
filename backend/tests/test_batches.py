import json

import pytest

from app import db
from app.api.batches import batch_name


def _job(c, job: str) -> int:
    return c.execute(
        "INSERT INTO job_runs(job, trigger, status, queued_at) VALUES (?,'manual','done','x')", (job,)
    ).lastrowid


def _row(c, name, run, status="done", cagr=None, created="2026-11-01T10:00:00", kind="explore", parent=None):
    m = {"is": {"cagr": cagr, "excess": 1.5, "ew_cagr": 4.0, "max_drawdown": -10.0, "volatility": 12.0,
                "trades": 33, "win_rate": 51.0, "avg_days": 7.5}} if cagr is not None else None
    return c.execute(
        "INSERT INTO backtests(name, config, status, kind, run_id, parent_id, metrics, equity, trades, "
        "created_at) "
        "VALUES (?,?,?,?,?,?,?,'[1]','[]',?)",
        (name, "{}", status, kind, run, parent, json.dumps(m) if m else None, created),
    ).lastrowid


@pytest.fixture
def world(client):
    with db.tx() as c:
        b1, b2, single = _job(c, "backtest_batch"), _job(c, "backtest_batch"), _job(c, "backtest")
        ids = [_row(c, f"Swing #{i}", b1, cagr=c_) for i, c_ in ((1, 5.0), (2, 9.0), (3, 7.0))]
        _row(c, "Swing #4", b1, status="failed")
        _row(c, "Swing #5", b1, status="running")
        _row(c, "Breakout 20", b2, cagr=3.0, created="2026-11-05T10:00:00")
        _row(c, "Pullback", b2, status="queued", created="2026-11-05T10:00:00")
        _row(c, "Solo", single, cagr=50.0)
        fin = _row(c, "Swing #2 (final)", None, kind="final", parent=ids[1], cagr=2.0)
    return {"b1": b1, "b2": b2, "single": single, "ids": ids, "final": fin}


def test_groups_batches_newest_first(client, world):
    out = client.get("/api/backtests/batches").json()
    assert [b["run_id"] for b in out] == [world["b2"], world["b1"]]  # the lone backtest is not a batch
    b1 = out[1]
    assert (b1["total"], b1["done"], b1["failed"], b1["running"]) == (5, 3, 1, 1)
    assert b1["name"] == "Swing"
    assert b1["created_at"] == "2026-11-01T10:00:00"


def test_best_is_highest_training_cagr_among_done(client, world):
    b1 = client.get("/api/backtests/batches").json()[1]
    assert b1["best"] == {"id": world["ids"][1], "name": "Swing #2", "cagr": 9.0, "excess": 1.5}
    with db.tx() as c:
        c.execute("UPDATE backtests SET status='queued', metrics=NULL WHERE run_id=?", (world["b2"],))
    assert client.get("/api/backtests/batches").json()[0]["best"] is None


@pytest.mark.parametrize("names,want", [
    (["Swing #1", "Swing #2", "Swing #3"], "Swing"),
    (["Run all #1", "Run all #2"], "Run all"),
    (["Breakout 20", "Breakout 55"], "Breakout"),
    (["Breakout", "Breakdown"], "Batch of 2 backtests"),
    (["Alpha", "Beta"], "Batch of 2 backtests"),
    (["Alpha", None], "Batch of 2 backtests"),
    (["Only one"], "Only one"),
])
def test_name_prefix_rule(names, want):
    assert batch_name(names, len(names)) == want


def test_detail_rows(client, world):
    d = client.get(f"/api/backtests/batch/{world['b1']}").json()
    assert d["name"] == "Swing" and d["run_id"] == world["b1"]
    assert d["status_counts"] == {"done": 3, "failed": 1, "running": 1}
    assert len(d["rows"]) == 5
    r = d["rows"][1]
    assert r == {"id": world["ids"][1], "name": "Swing #2", "status": "done", "cagr": 9.0, "excess": 1.5,
                 "ew_cagr": 4.0, "max_drawdown": -10.0, "volatility": 12.0, "trades": 33, "win_rate": 51.0,
                 "profit_factor": None, "avg_hold_days": 7.5, "final_id": world["final"]}
    assert d["rows"][0]["final_id"] is None
    assert d["rows"][3]["cagr"] is None


def test_detail_404(client, world):
    assert client.get("/api/backtests/batch/9999").status_code == 404
    assert client.get(f"/api/backtests/batch/{world['single']}").status_code == 404  # a single backtest


def test_routes_do_not_clash(client, world):
    assert client.get("/api/backtests/batches").status_code == 200
    assert client.get(f"/api/backtests/{world['ids'][0]}").status_code == 200
    assert client.get(f"/api/backtests/batch/{world['b1']}/walk-forward").status_code in (200, 404)

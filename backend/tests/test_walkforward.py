import json

from app import db
from app.backtest import walkforward


def _trades(rets_by_month: dict[str, float], n: int = 5) -> list[dict]:
    return [{"exit_date": f"{m}-10", "pnl_pct": r} for m, r in rets_by_month.items() for _ in range(n)]


MONTHS = [f"2025-{m:02d}" for m in range(1, 9)]


def _three():
    return {
        "good": _trades({m: 5.0 for m in MONTHS}),
        "flat": _trades({m: 0.0 for m in MONTHS}),
        "bad": _trades({m: -5.0 for m in MONTHS}),
    }


def test_picks_the_right_config_each_month():
    out = walkforward.rotate(_three(), look=2, top=1, min_trades=5)
    assert [m["month"] for m in out["months"]] == MONTHS[2:]
    assert all(m["picked"] == ["good"] and m["ret_pct"] == 5.0 for m in out["months"])
    assert out["win_months_pct"] == 100.0
    assert out["vs_best_single"]["name"] == "good"
    assert out["cagr_pct"] == out["vs_best_single"]["cagr_pct"]
    assert out["vs_average"] < out["cagr_pct"]


def test_never_uses_the_months_own_data():
    r = _three()
    # "bad" is terrible until the last month, when it jumps; the pick for that month must not see it
    r["bad"] = _trades({**{m: -5.0 for m in MONTHS[:-1]}, MONTHS[-1]: 50.0})
    out = walkforward.rotate(r, look=2, top=1, min_trades=5)
    assert out["months"][-1]["picked"] == ["good"]
    assert out["months"][-1]["ret_pct"] == 5.0


def test_too_few_trades_is_skipped():
    r = _three()
    r["thin"] = _trades({m: 99.0 for m in MONTHS}, n=1)  # 2 trades in a 2-month window
    out = walkforward.rotate(r, look=2, top=1, min_trades=5)
    assert all("thin" not in m["picked"] for m in out["months"])


def test_nothing_qualifies_or_too_short():
    out = walkforward.rotate(_three(), look=2, top=1, min_trades=1000)
    assert all(m["picked"] == [] and m["ret_pct"] == 0 for m in out["months"])
    assert walkforward.rotate(_three(), look=20)["months"] == []
    assert walkforward.rotate({})["cagr_pct"] is None


def _insert(name, run_id, trades, status="done", kind="explore"):
    with db.tx() as c:
        c.execute(
            "INSERT INTO backtests(name, config, status, kind, run_id, trades, created_at) "
            "VALUES (?,?,?,?,?,?,'x')",
            (name, "{}", status, kind, run_id, json.dumps(trades)),
        )


def test_route(client):
    for n, t in _three().items():
        _insert(n, 77, t)
    _insert("other", 78, _three()["good"])
    r = client.get("/api/backtests/batch/77/walk-forward?look=2&top=1")
    assert r.status_code == 200
    body = r.json()
    assert body["configs"] == 3 and body["months"][0]["picked"] == ["good"]
    assert client.get("/api/backtests/batch/78/walk-forward").status_code == 404
    assert client.get("/api/backtests/batch/77/walk-forward?look=0").status_code == 422

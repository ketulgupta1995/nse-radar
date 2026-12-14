"""N058 (SPEC §22.7): sizing with the 20% cap and the Rs 500 stage-2 risk cap, paper buy and star log."""

import pytest
from test_positions import seed

from app import db
from app.api.positions import size_position


def test_quantity_follows_the_risk_when_it_is_small():
    s = size_position(50000, 1, 100, 95)  # Rs 500 risk / Rs 5 a share = 100 shares = Rs 10,000
    assert s == {"qty": 100, "money_needed": 10000.0, "money_at_risk": 500.0, "capped": False}


def test_a_trade_never_costs_more_than_20_percent_of_capital():
    s = size_position(50000, 1, 100, 99)  # risk alone says 500 shares (Rs 50,000)
    assert s["qty"] == 100 and s["money_needed"] == 10000 and s["capped"] is True
    assert s["money_at_risk"] == 100  # only Rs 1 a share is at risk


def test_stage_two_risk_is_capped_at_500_rupees():
    big = size_position(500000, 1, 100, 95)  # setting says Rs 5,000 risk
    assert big["qty"] == 1000
    two = size_position(500000, 1, 100, 95, stage=2)
    assert two["qty"] == 100 and two["money_at_risk"] == 500
    small = size_position(50000, 0.5, 100, 95, stage=2)  # setting already below the cap
    assert small["money_at_risk"] == 250


def test_no_stop_below_the_price_means_no_quantity():
    assert size_position(50000, 1, 100, None)["qty"] == 0
    assert size_position(50000, 1, 100, 100)["qty"] == 0


def test_suggest_route_gives_money_and_the_stage(client):
    seed()
    db.set_setting("capital_inr", 50000)
    a = client.get("/api/positions/suggest?symbol=AAA&entry=100&stop=99").json()
    assert (a["qty"], a["money_needed"], a["money_at_risk"], a["capped"]) == (100, 10000, 100, True)
    db.set_setting("capital_inr", 500000)
    b = client.get("/api/positions/suggest?symbol=AAA&entry=100&stop=95&stage=2").json()
    assert (b["qty"], b["money_at_risk"]) == (100, 500)


def test_paper_buy_makes_a_paper_position_and_a_bought_star_log_row(client):
    seed()
    db.set_setting("capital_inr", 50000)
    r = client.post("/api/positions/quick", json={
        "symbol": "AAA", "entry_price": 100, "stop": 95, "target": 110, "paper": True,
    })  # fmt: skip
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["paper"], p["qty"], p["stop"], p["target"], p["entry_price"]) == (True, 100, 95, 110, 100)
    with db.tx() as c:
        rows = c.execute("SELECT * FROM star_log WHERE symbol='AAA'").fetchall()
    assert len(rows) == 1 and rows[0]["outcome"] == "bought"
    assert (rows[0]["plan_entry"], rows[0]["plan_stop"], rows[0]["plan_target"]) == (100, 95, 110)


def test_paper_buy_of_a_starred_stock_updates_its_row_and_a_second_buy_keeps_one_row(client):
    seed()
    client.post("/api/watchlist", json={"symbol": "AAA"})
    client.patch("/api/watchlist/AAA", json={"starred": True})
    for _ in range(2):
        client.post("/api/positions/quick", json={"symbol": "AAA", "entry_price": 100, "paper": True})
    with db.tx() as c:
        rows = c.execute("SELECT outcome FROM star_log WHERE symbol='AAA'").fetchall()
    assert [r["outcome"] for r in rows] == ["bought"]


def test_a_real_buy_leaves_the_star_log_to_the_nightly_job(client):
    seed()
    client.post("/api/positions/quick", json={"symbol": "AAA", "entry_price": 100, "qty": 5})
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM star_log").fetchone()[0] == 0


@pytest.mark.parametrize("path", ["/api/positions/suggest?symbol=AAA&entry=100&stop=95"])
def test_old_callers_still_get_every_old_field(client, path):
    seed()
    s = client.get(path).json()
    assert {"qty", "capital", "risk_pct", "suggested_stop", "suggested_target", "rr"} <= set(s)

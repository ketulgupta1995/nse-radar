
from app import db


def _sig(c, source="screen", strategy_id=1, name="S1", symbol="AAA", as_of="2026-01-05",
         rank=None, score=None):  # fmt: skip
    cur = c.execute(
        "INSERT INTO signals(source, strategy_id, strategy_name, symbol, as_of, rank, score, reasons, "
        "planned_entry, atr14, planned_stop, planned_target, exit_config, score_weights, "
        "app_version, bars_as_of, created_at) VALUES (?,?,?,?,?,?,?,'[\"r\"]',100,2,95,110,'{}','{}',"
        "'v','x','x')",
        (source, strategy_id, name, symbol, as_of, rank, score),
    )  # fmt: skip
    return cur.lastrowid


def _out(c, sid, status="closed", ret=None, r=None, ex=None, days=None, exit_date=None):
    c.execute(
        "INSERT INTO signal_outcomes(signal_id, status, return_pct, r_multiple, excess_pct, "
        "days_held, exit_date, updated_at) VALUES (?,?,?,?,?,?,?,'x')",
        (sid, status, ret, r, ex, days, exit_date),
    )


def test_list_filters_order_paging(client):
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('AAA','Alpha',1)")
        a = _sig(c, as_of="2026-01-05")
        b = _sig(c, as_of="2026-01-07")
        d = _sig(c, source="shortlist", strategy_id=0, name=None, symbol="BBB", as_of="2026-01-06", rank=1)
        _out(c, a, "closed", 5)
        _out(c, d, "open", 1)
    body = client.get("/api/signals").json()
    assert body["total"] == 3
    assert [r["as_of"] for r in body["rows"]] == ["2026-01-07", "2026-01-06", "2026-01-05"]
    top = body["rows"][0]
    assert top["id"] == b and top["outcome"] is None and top["name"] == "Alpha"
    assert top["reasons"] == ["r"]
    assert body["rows"][2]["outcome"]["status"] == "closed"
    assert body["rows"][1]["name"] is None
    assert len(client.get("/api/signals?source=shortlist").json()["rows"]) == 1
    assert client.get("/api/signals?strategy_id=1").json()["total"] == 2
    assert client.get("/api/signals?status=open").json()["total"] == 1
    assert client.get("/api/signals?symbol=aaa").json()["total"] == 2
    page = client.get("/api/signals?limit=1&offset=1").json()
    assert page["total"] == 3 and [r["as_of"] for r in page["rows"]] == ["2026-01-06"]


def test_ideas_group_filter_sort_page(client):
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('AAA','Alpha Ltd',1)")
        a1 = _sig(c, strategy_id=1, name="Momentum", as_of="2026-01-05", score=60)
        _sig(c, strategy_id=2, name="Value", as_of="2026-01-06", score=70)
        _sig(c, source="shortlist", strategy_id=0, name=None, as_of="2026-01-07", rank=2)
        _out(c, a1, "open", 3, 0.5)
        b = _sig(c, symbol="BBB", as_of="2026-01-08")
        _out(c, b, "closed", -4, -1, exit_date="2026-01-20")
        d = _sig(c, symbol="CCC", as_of="2026-01-02")
        _out(c, d, "closed", 6, 2, exit_date="2026-01-25")
        _sig(c, symbol="DDD", as_of="2026-01-09")  # no outcome -> pending
    body = client.get("/api/signals/ideas").json()
    assert body["total"] == 4
    assert body["counts"] == {"open": 1, "pending": 1, "closed": 2, "no_data": 0}
    assert [r["symbol"] for r in body["rows"]] == ["DDD", "BBB", "AAA", "CCC"]
    aaa = body["rows"][2]
    assert aaa["id"] == a1 and aaa["name"] == "Alpha Ltd" and aaa["score"] == 70
    assert (aaa["first_as_of"], aaa["last_as_of"]) == ("2026-01-05", "2026-01-07")
    assert [s["strategy_name"] for s in aaa["seen"]] == ["Momentum", "Value", None]
    assert aaa["outcome"]["status"] == "open" and aaa["reasons"] == ["r"]
    assert "current_price" in aaa

    def syms(qs: str) -> list[str]:
        return [r["symbol"] for r in client.get(f"/api/signals/ideas?{qs}").json()["rows"]]

    assert syms("strategy_id=2") == ["AAA"]  # matched through a non-anchor logging
    assert syms("source=shortlist") == ["AAA"]
    assert syms("q=alpha") == ["AAA"] and syms("q=bb") == ["BBB"]
    assert syms("since=2026-01-07") == ["DDD", "BBB", "AAA"]
    assert syms("status=closed") == ["CCC", "BBB"]  # newest exit first
    assert syms("status=pending") == ["DDD"]
    filtered = client.get("/api/signals/ideas?status=open&q=zzz").json()
    assert filtered["total"] == 0 and sum(filtered["counts"].values()) == 0
    page = client.get("/api/signals/ideas?limit=2&offset=1").json()
    assert page["total"] == 4 and [r["symbol"] for r in page["rows"]] == ["BBB", "AAA"]


def test_ideas_new_idea_after_exit(client):
    with db.tx() as c:
        a = _sig(c, as_of="2026-01-05")
        _out(c, a, "closed", 5, 1, exit_date="2026-01-10")
        _sig(c, strategy_id=2, name="S2", as_of="2026-01-08")  # joins first idea
        _sig(c, as_of="2026-01-12")  # starts a second idea
    rows = client.get("/api/signals/ideas").json()["rows"]
    assert [len(r["seen"]) for r in rows] == [1, 2]


def test_strategy_source_covers_rows_logged_as_screen_before_n036(client):
    with db.tx() as c:
        _sig(c, source="screen", strategy_id=1, name="Old", as_of="2026-01-05")
        _sig(c, source="strategy", strategy_id=1, name="New", symbol="BBB", as_of="2026-01-06")
        _sig(c, source="shortlist", strategy_id=0, name=None, symbol="CCC", as_of="2026-01-07", rank=1)
    assert client.get("/api/signals?source=strategy").json()["total"] == 2
    assert client.get("/api/signals?source=shortlist").json()["total"] == 1
    assert client.get("/api/signals/ideas?source=strategy").json()["total"] == 2


def test_ideas_only_on_keeps_ideas_from_switched_on_strategies(client):
    with db.tx() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM strategies ORDER BY id LIMIT 2")]
        on, off = ids
        c.execute("UPDATE strategies SET enabled = (id = ?)", (on,))
        _sig(c, strategy_id=off, name="Off", symbol="AAA", as_of="2026-01-05")
        _sig(c, strategy_id=on, name="On", symbol="AAA", as_of="2026-01-06")  # joins AAA's idea
        _sig(c, strategy_id=off, name="Off", symbol="BBB", as_of="2026-01-05")
        _sig(c, source="replay", strategy_id=on, name="On", symbol="CCC", as_of="2026-01-05")
        _sig(c, source="shortlist", strategy_id=0, name=None, symbol="DDD", as_of="2026-01-05", rank=1)
    body = client.get("/api/signals/ideas?only_on=true").json()
    assert sorted(r["symbol"] for r in body["rows"]) == ["AAA", "CCC"] and body["total"] == 2
    assert client.get("/api/signals/ideas").json()["total"] == 4

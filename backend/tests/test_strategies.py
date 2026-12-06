import json
from datetime import date

import pandas as pd
import pytest
from strategy_util import add_strategy

from app import db, timeutil
from app.analytics import frames, rules
from app.analytics import strategies as screens
from app.jobs import runner
from app.sources import registry
from app.sources.base import Bar, BaseSource, CapabilitySpec, IndexBar
from app.sources.store import save_bars, save_index

DAYS = [d.date().isoformat() for d in pd.bdate_range(end="2026-11-06", periods=300)]


EXITS = [{"type": "stop_atr", "params": {"k": 2}}, {"type": "time_stop", "params": {"days": 20}}]


def source():
    caps = (CapabilitySpec("bars", "by_symbol", (), adjusted=True), CapabilitySpec("index", "whole", ()))
    return type("px", (BaseSource,), {"name": "px", "label": "px", "description": "d", "homepage": "h",
                                      "capabilities": caps})()  # fmt: skip


def bars(symbol, closer):
    out = []
    for i, d in enumerate(DAYS):
        c = closer(i)
        out.append(Bar(symbol, d, c, c + 1, c - 1, c, 1000.0))
    return out


@pytest.fixture
def world(client, monkeypatch):
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 11, 9))
    registry.clear()
    registry.register(source())
    with db.tx() as c:
        for sym in ("UP", "DOWN", "FLAT"):
            c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES (?,?,1)", (sym, sym.title()))
        save_bars("px", bars("UP", lambda i: 100 + i * 0.5), c)
        save_bars("px", bars("DOWN", lambda i: 300 - i * 0.5), c)
        save_bars("px", bars("FLAT", lambda i: 100.0), c)
        save_index("px", [IndexBar(frames.INDEX_NAME, d, 1000.0) for d in DAYS], c)
        good = {"roce_pct": 20.0, "debt_to_equity": 0.2, "profit_growth_3y_pct": 15.0}
        for sym in ("UP", "DOWN", "FLAT"):
            c.execute(
                "INSERT INTO fundamentals(symbol, updated_at, data, sources) VALUES (?,?,?,?)",
                (sym, "2026-11-09T00:00:00+05:30", json.dumps(good), "{}"),
            )
    frames.invalidate()
    yield
    registry.clear()
    frames.invalidate()


def preset(name):
    with db.tx() as c:
        return dict(c.execute("SELECT * FROM strategies WHERE name=?", (name,)).fetchone())


LEADERS_RULE = {"all": [
    {"left": {"ind": "close"}, "op": ">", "right": {"ind": "sma", "params": {"n": 50}}},
    {"left": {"ind": "sma", "params": {"n": 50}}, "op": ">", "right": {"ind": "sma", "params": {"n": 200}}},
    {"left": {"ind": "rel_strength", "params": {"n": 126}}, "op": ">", "right": {"value": 10}},
    {"left": {"ind": "pct_from_high", "params": {"n": 252}}, "op": ">", "right": {"value": -15}},
]}  # fmt: skip


def leaders():
    """A user strategy with the retired "Uptrend leaders" rule; in the test world it picks only UP."""
    with db.tx() as c:
        add_strategy(c, "Leaders", LEADERS_RULE)
    return preset("Leaders")


def test_presets_seeded_and_valid(client):
    with db.tx() as c:
        rows = c.execute("SELECT * FROM strategies WHERE origin='screen'").fetchall()
    assert len(rows) == 11 and {r["is_preset"] for r in rows} == {1}
    for r in rows:
        rules.validate_rule(json.loads(r["entry_rule"]))
        assert json.loads(r["exits"]) and r["enabled"] == 1 and r["pinned"] == 0


def test_phase13_presets_structure(client):
    sizes = {"52-week high breakout": 3, "Promoters buying, in uptrend": 3, "Breadth trend riders": 5,
             "Results winners": 4, "Leaders in leading industries": 4,
             "Short dip in uptrend": 3}
    for name, n in sizes.items():
        assert len(json.loads(preset(name)["entry_rule"])["all"]) == n
    ind = json.loads(preset("Leaders in leading industries")["entry_rule"])["all"][2]
    assert ind["left"]["rank"] is True and ind["right"] == {"value": 80}
    promo = json.loads(preset("Promoters buying, in uptrend")["entry_rule"])["all"][0]
    assert promo["left"] == {"fund": "promoter_change_1y_pp"}


def test_presets_seed_is_idempotent(client):
    db.init_db()
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM strategies").fetchone()[0] == 34  # 11 screens + 23 swing


def test_preset_selects_expected_symbol(world):
    s = leaders()
    found = screens.run_strategy(s["id"])
    assert [r["symbol"] for r in found] == ["UP"]
    assert found[0]["as_of"] == "2026-11-06" and found[0]["values"]["Close"] == 249.5
    q = preset("Quality in uptrend")
    assert [r["symbol"] for r in screens.run_strategy(q["id"])] == ["UP"]  # DOWN/FLAT fail the trend leg


def test_first_seen_kept_on_rerun(world, monkeypatch):
    s = leaders()
    screens.run_strategy(s["id"])
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 11, 20))
    again = screens.run_strategy(s["id"])
    assert again[0]["first_seen"] == "2026-11-09"
    with db.tx() as c:
        row = c.execute("SELECT first_seen FROM strategy_results WHERE strategy_id=?", (s["id"],)).fetchone()
    assert row["first_seen"] == "2026-11-09"


def test_results_replaced_when_symbol_drops_out(world):
    sid = leaders()["id"]
    with db.tx() as c:
        row = (sid, "FLAT", "2026-11-01", "{}", "2026-11-01")
        c.execute("INSERT INTO strategy_results VALUES (?,?,?,?,?)", row)
    screens.run_strategy(sid)
    with db.tx() as c:
        syms = [r[0] for r in c.execute("SELECT symbol FROM strategy_results")]
    assert syms == ["UP"]


def test_run_with_no_matches_still_counts_as_run(world, client):
    rule = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 99999}}]}
    made = client.post("/api/strategies", json={"name": "Nothing", "style": "custom", "entry_rule": rule,
                                                "exits": EXITS}).json()
    assert made["last_run_as_of"] is None
    assert screens.run_strategy(made["id"]) == []
    listed = {s["name"]: s for s in client.get("/api/strategies").json()}
    assert listed["Nothing"]["count"] == 0 and listed["Nothing"]["last_run_as_of"] == "2026-11-06"
    upd = client.put(f"/api/strategies/{made['id']}", json={"name": "Nothing", "style": "custom",
                                                            "entry_rule": rule, "exits": EXITS}).json()
    assert upd["last_run_as_of"] == "2026-11-06"
    assert "strategy_last_runs" not in client.get("/api/settings").json()


def test_preview_matches_run(world):
    s = leaders()
    pv = screens.preview(json.loads(s["entry_rule"]))
    run = screens.run_strategy(s["id"])
    assert pv["count"] == len(run) == 1
    assert pv["rows"] == [{"symbol": r["symbol"], "values": r["values"]} for r in run]


def test_stale_symbol_is_skipped(world):
    with db.tx() as c:
        c.execute(
            "DELETE FROM bars WHERE sym_id=(SELECT id FROM bar_symbols WHERE symbol='UP') AND day > 20261001"
        )
    frames.invalidate()
    rule = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 0}}]}
    assert [r["symbol"] for r in screens.scan(rule)] == ["DOWN", "FLAT"]


def test_preview_too_slow(world, monkeypatch):
    monkeypatch.setattr(screens, "PREVIEW_LIMIT_S", -1.0)
    rule = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 0}}]}
    with pytest.raises(screens.TooSlow):
        screens.preview(rule)


def test_api_crud_and_errors(world, client):
    bad_rule = {"all": [{"left": {"ind": "smaa"}}]}
    bad = client.post("/api/strategies", json={"name": "x", "style": "custom", "entry_rule": bad_rule,
                                               "exits": EXITS})
    assert bad.status_code == 400
    bad = client.post("/api/strategies/preview", json={"entry_rule": {"all": [
        {"left": {"ind": "smaa"}, "op": ">", "right": {"value": 1}}]}})  # fmt: skip
    assert bad.status_code == 400 and "all[0].left.ind" in bad.json()["detail"]

    rule = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 200}}]}
    body = {"name": "Over 200", "description": "d", "style": "custom", "entry_rule": rule, "exits": EXITS}
    made = client.post("/api/strategies", json=body).json()
    assert made["describe"] == "Close is above 200" and made["origin"] == "user" and not made["is_preset"]
    assert made["exits"] == EXITS and made["enabled"] and not made["pinned"] and made["key"] == "over-200"
    assert client.post("/api/strategies", json=body).status_code == 400
    pv = client.post("/api/strategies/preview", json={"entry_rule": rule}).json()  # a job, not a scan (§17.5)
    assert runner.run_one("interactive") == pv["run_id"]
    run = client.get(f"/api/jobs/runs/{pv['run_id']}").json()
    assert run["status"] == "done" and run["ok"] == 1 and run["message"] == "1 stock matches"
    items = client.get(f"/api/jobs/runs/{pv['run_id']}/items?status=ok").json()
    assert [i["key"] for i in items] == ["UP"]
    assert json.loads(items[0]["detail"]) == screens.preview(rule)["rows"][0]["values"]

    upd = client.put(f"/api/strategies/{made['id']}", json={**body, "name": "Over 100"}).json()
    assert upd["name"] == "Over 100"

    rid = client.post(f"/api/strategies/{made['id']}/run").json()["run_id"]
    assert runner.run_one() == rid
    with db.tx() as c:
        run = dict(c.execute("SELECT * FROM job_runs WHERE id=?", (rid,)).fetchone())
        item = c.execute("SELECT detail FROM job_items WHERE run_id=?", (rid,)).fetchone()
    assert run["status"] == "done" and item["detail"] == "1 matches"

    res = client.get(f"/api/strategies/{made['id']}/results").json()
    assert res[0]["symbol"] == "UP" and res[0]["name"] == "Up" and res[0]["score"] is not None
    assert res[0]["reasons"] and res[0]["first_seen"] == "2026-11-09"

    listed = {s["name"]: s for s in client.get("/api/strategies").json()}
    assert listed["Over 100"]["count"] == 1 and listed["Over 100"]["last_run_as_of"] == "2026-11-06"
    assert listed["Breadth trend riders"]["count"] == 0 and listed["Breadth trend riders"]["is_preset"]

    assert client.delete(f"/api/strategies/{made['id']}").json() == {"ok": True}
    assert client.get(f"/api/strategies/{made['id']}/results").status_code == 404
    assert client.post("/api/strategies/9999/run").status_code == 404


def test_presets_cannot_be_deleted(client):
    pid = preset("Breadth trend riders")["id"]
    r = client.delete(f"/api/strategies/{pid}")
    assert r.status_code == 400
    assert any(s["id"] == pid for s in client.get("/api/strategies").json())


def test_job_runs_enabled_strategies_and_has_followup(world):
    with db.tx() as c:
        c.execute("UPDATE strategies SET enabled=0 WHERE origin='swing'")  # 11 screens stay on
    rid = runner.enqueue("strategies_run")
    assert runner.run_one() == rid
    with db.tx() as c:
        run = dict(c.execute("SELECT * FROM job_runs WHERE id=?", (rid,)).fetchone())
    assert run["status"] == "done" and run["ok"] == 11 and run["failed"] == 0  # swing ones were skipped
    from app.jobs import registry as jobs

    job = jobs.get("strategies_run")
    assert job.stage == 7 and job.followups == ("signals_track",)


def test_quality_presets_seeded(client):
    q = preset("Quality trend riders")
    rule = json.loads(q["entry_rule"])
    rules.validate_rule(rule)
    assert rules.uses_fundamentals(rule) and len(rule["all"]) == 9
    assert rule["all"][0]["left"] == {"fund": "roce_pct"}
    s = preset("Steady quality leaders")
    rule = json.loads(s["entry_rule"])
    rules.validate_rule(rule)
    assert rule["all"][4]["right"] == {"value": 20}  # rel_strength > 20
    assert rule["all"][-1]["left"]["ind"] == "breadth_above_sma"


def test_rank_operand_picks_top_of_25(client, monkeypatch):
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 11, 9))
    registry.clear()
    registry.register(source())
    with db.tx() as c:
        for k in range(25):
            sym = f"S{k:02d}"
            c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES (?,?,1)", (sym, sym))
            save_bars("px", bars(sym, lambda i, k=k: 100 * (1 + 0.0005 * (k + 1)) ** i), c)
        save_index("px", [IndexBar(frames.INDEX_NAME, d, 1000.0) for d in DAYS], c)
    frames.invalidate()
    rule = {"all": [{"left": {"ind": "return_pct", "params": {"n": 63}, "rank": True}, "op": ">",
                     "right": {"value": 80}}]}  # 25 stocks: the 20th is exactly 80, so ">" gives 5
    try:
        assert [r["symbol"] for r in screens.scan(rule)] == [f"S{k:02d}" for k in range(20, 25)]
    finally:
        registry.clear()
        frames.invalidate()


def test_job_skips_disabled_but_runs_an_explicit_request(world):
    with db.tx() as c:
        c.execute("UPDATE strategies SET enabled=0")
        c.execute("UPDATE strategies SET enabled=1 WHERE name='Quality in uptrend'")
    rid = runner.enqueue("strategies_run")
    assert runner.run_one() == rid
    with db.tx() as c:
        assert c.execute("SELECT ok, total FROM job_runs WHERE id=?", (rid,)).fetchone()[:] == (1, 1)
        off = c.execute("SELECT id FROM strategies WHERE name='Breakout on volume'").fetchone()[0]
    runner.run_one()  # the follow-up job of the first run
    rid = runner.enqueue("strategies_run", params={"strategy_ids": [off]})
    assert runner.run_one() == rid
    with db.tx() as c:
        assert c.execute("SELECT ok, total FROM job_runs WHERE id=?", (rid,)).fetchone()[:] == (1, 1)


def test_api_requires_exits_and_protects_presets(world, client):
    rule = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 1}}]}
    base = {"name": "No exits", "style": "custom", "entry_rule": rule}
    assert client.post("/api/strategies", json=base).status_code == 400
    assert client.post("/api/strategies", json={**base, "exits": []}).status_code == 400
    assert client.post("/api/strategies", json={**base, "exits": [{"type": "nope"}]}).status_code == 400
    assert client.post("/api/strategies", json={**base, "exits": EXITS, "style": "weird"}).status_code == 400
    pid = preset("Breakout on volume")["id"]
    assert client.delete(f"/api/strategies/{pid}").status_code == 400


def test_patch_enabled_and_pinned(world, client):
    pid = preset("Breakout on volume")["id"]
    r = client.patch(f"/api/strategies/{pid}", json={"enabled": False}).json()
    assert r["enabled"] is False and r["pinned"] is False
    r = client.patch(f"/api/strategies/{pid}", json={"pinned": True}).json()
    assert r["enabled"] is False and r["pinned"] is True
    listed = {s["id"]: s for s in client.get("/api/strategies").json()}
    assert listed[pid]["enabled"] is False and listed[pid]["pinned"] is True
    assert client.patch("/api/strategies/9999", json={"enabled": True}).status_code == 404
    assert len(listed) == 34
    assert set(listed[pid]) >= {"id", "key", "name", "description", "style", "origin", "enabled", "pinned",
                                "is_preset", "entry_rule", "exits"}  # fmt: skip

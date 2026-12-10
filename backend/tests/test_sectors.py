import numpy as np
import pandas as pd
import pytest
from test_signals_outcome import world  # noqa: F401

from app import db, timeutil
from app.analytics import frames, sectors
from app.jobs import registry, runner
from app.jobs.defs import sector_snapshot  # noqa: F401
from app.sources.base import Bar
from app.sources.store import save_bars

N = 300
DAYS = [d.date().isoformat() for d in pd.bdate_range(end="2026-11-06", periods=N)]
# daily growth per stock; each sector's median decides its rank
RATES = {
    "Alpha": {"A1": 0.010, "A2": 0.011, "A3": 0.012, "A4": 0.013},
    "Beta": {"B1": 0.002, "B2": 0.003, "B3": 0.004, "B4": 0.005},
    "Gamma": {"G1": -0.004, "G2": -0.003, "G3": 0.001, "G4": 0.002},
}
LEGACY = {"L1": 0.0005, "L2": 0.0006, "L3": 0.0007}  # no classification: symbols.industry "Legacy"
SEC = "Oil Gas & Consumable Fuels"


def _closes(rate: float) -> np.ndarray:
    return 100 * (1 + rate) ** np.arange(N)


def _put(rate_by_sym: dict[str, float]) -> None:
    with db.tx() as c:
        for s, r in rate_by_sym.items():
            ind = "Legacy" if s in LEGACY else None
            c.execute(
                "INSERT INTO symbols(symbol, name, industry, in_universe) VALUES (?,?,?,1)",
                (s, f"Name {s}", ind),
            )
            bars = [Bar(s, d, p, p + 1, p - 1, p, 1000.0) for d, p in zip(DAYS, _closes(r), strict=True)]
            save_bars("px", bars, c)
    frames.invalidate()


def _classify(sector: str, syms: list[str], basic: str | None = None) -> None:
    with db.tx() as c:
        c.executemany(
            "INSERT INTO classification(symbol, macro, sector, industry, basic_industry, pe, source, "
            "fetched_at) "
            "VALUES (?,?,?,?,?,?,'t','x')",
            [(s, "M", sector, "I", basic, 20.0) for s in syms],
        )
    frames.forget_classification()


@pytest.fixture
def sector_world(world, monkeypatch):  # noqa: F811
    allr = {s: r for g in RATES.values() for s, r in g.items()} | LEGACY
    _put(allr)
    _classify("Alpha", list(RATES["Alpha"]), "Theme")
    _classify("Beta", list(RATES["Beta"]), "Theme")  # 8 stocks share "Theme"
    _classify("Gamma", list(RATES["Gamma"]))
    monkeypatch.setattr(timeutil, "today", lambda: pd.Timestamp("2026-11-09").date())
    yield list(allr)


def _by_name(snap: dict) -> dict:
    return {s["name"]: s for s in snap["sectors"]}


def test_medians_ranks_breadth_and_fallback(sector_world):
    snap = sectors.snapshot(sector_world)
    assert snap["as_of"] == "2026-11-06"
    sec = _by_name(snap)
    assert set(sec) == {"Alpha", "Beta", "Gamma", "Legacy"}  # fallback sector from symbols.industry
    assert sec["Legacy"]["n"] == 3
    exp = {k: np.median([(1 + r) ** n - 1 for r in RATES["Alpha"].values()]) * 100 for k, n in
           (("d1", 1), ("w1", 5), ("m1", 21), ("m3", 63))}  # fmt: skip
    for k, v in exp.items():
        assert sec["Alpha"]["ret"][k] == pytest.approx(v, abs=0.01)
    allr = [r for g in RATES.values() for r in g.values()] + list(LEGACY.values())
    mkt = np.median([r * 100 for r in allr])
    assert snap["market"]["n"] == 15 and snap["market"]["ret"]["d1"] == pytest.approx(mkt, abs=0.01)
    assert sec["Alpha"]["vs_market"]["d1"] == pytest.approx(exp["d1"] - mkt, abs=0.01)
    assert [sec[n]["rank"]["m3"] for n in ("Alpha", "Beta", "Legacy", "Gamma")] == [1, 2, 3, 4]
    assert sec["Alpha"]["breadth"] == 100.0 and sec["Gamma"]["breadth"] == 50.0
    hist = sec["Alpha"]["rank_history"]
    assert len(hist) == 11 and hist[-1] == {"date": "2026-11-06", "rank": 1}
    assert all(h["rank"] == 1 for h in hist)
    assert [h["rank"] for h in sec["Gamma"]["rank_history"]][-1] == 4


def test_themes_and_members(sector_world):
    snap = sectors.snapshot(sector_world)
    (theme,) = snap["themes"]
    assert theme["name"] == "Theme" and theme["n"] == 8 and theme["sector"] in ("Alpha", "Beta")
    assert theme["beat"] == 7  # market median is 0.2%: A1-A4 and B2-B4 beat it
    rows = snap["members"]["Gamma"]
    assert [r["symbol"] for r in rows][0] in ("G4", "G3") and len(rows) == 4
    g1 = next(r for r in rows if r["symbol"] == "G1")
    assert g1["above50"] is False and g1["pe"] == 20.0 and g1["ret63"] < 0
    assert set(g1) == {"symbol", "name", "ret1", "ret5", "ret21", "ret63", "rs63", "above50", "pe", "traded"}
    assert g1["traded"] > 0  # average close x volume, in rupees crore
    gamma = _by_name(snap)["Gamma"]
    assert gamma["traded"] == pytest.approx(sum(r["traded"] for r in rows), abs=0.01)


def test_small_groups_are_dropped(sector_world):
    with db.tx() as c:
        c.execute("UPDATE symbols SET industry='Tiny' WHERE symbol IN ('L1','L2')")
    frames.invalidate()
    assert "Legacy" not in _by_name(sectors.snapshot(sector_world))


def test_job_stores_setting(sector_world):
    sched = registry.get("sector_snapshot").default_schedule
    assert sched == {"kind": "manual"}  # the evening build runs it (SPEC §22.9)
    with db.tx() as c:
        c.execute("UPDATE symbols SET in_universe=0 WHERE symbol='S00'")
    runner.enqueue("sector_snapshot")
    runner.run_one()
    with db.tx() as c:
        run = c.execute("SELECT status, message FROM job_runs").fetchone()
    assert run["status"] == "done" and run["message"].startswith("4 sectors, 1 themes")
    assert {s["name"] for s in db.get_setting("sector_snapshot")["sectors"]} == set(RATES) | {"Legacy"}


def test_routes(client):
    r = client.get("/api/sectors").json()
    assert r["sectors"] == [] and r["at"] is None
    assert client.get("/api/sectors/Nope").status_code == 404

    def sec(name, d1, m1):
        return {"name": name, "n": 3, "ret": {}, "vs_market": {"d1": d1, "m1": m1}, "rank": {},
                "breadth": 50.0, "rank_history": []}  # fmt: skip

    snap = {"at": "x", "as_of": "2026-11-06", "market": {"n": 9, "ret": {}}, "themes": [{"name": "T"}],
            "sectors": [sec("Alpha", 1.0, -1.0), sec(SEC, -2.0, 3.0)],
            "members": {SEC: [{"symbol": "ONGC"}], "Alpha": []}}  # fmt: skip
    db.set_setting("sector_snapshot", snap)
    assert [s["name"] for s in client.get("/api/sectors").json()["sectors"]] == ["Alpha", SEC]
    got = client.get("/api/sectors?range=m1").json()
    assert [s["name"] for s in got["sectors"]] == [SEC, "Alpha"] and got["themes"] == [{"name": "T"}]
    assert client.get("/api/sectors?range=zz").status_code == 422
    d = client.get("/api/sectors/Oil%20Gas%20%26%20Consumable%20Fuels").json()
    assert d["sector"]["name"] == SEC and d["members"] == [{"symbol": "ONGC"}]
    assert client.get("/api/sectors/Nope").status_code == 404

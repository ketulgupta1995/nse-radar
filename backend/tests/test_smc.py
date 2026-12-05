import numpy as np
import pandas as pd
from test_prices_api import seed

from app import db
from app.analytics import smc


def frame(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    idx = pd.bdate_range("2026-01-01", periods=len(rows))
    return pd.DataFrame(rows, index=idx, columns=["open", "high", "low", "close"])


def zigzag(points: list[float], step: int = 5) -> pd.DataFrame:
    closes = np.concatenate(
        [np.linspace(a, b, step, endpoint=False) for a, b in zip(points, points[1:], strict=False)]
        + [[points[-1]]]
    )
    return frame([(float(p), float(p) + 0.5, float(p) - 0.5, float(p)) for p in closes])


def flat(n: int, p: float = 100.0):
    return [(p, p + 1, p - 1, p)] * n


def test_uptrend_labels_and_bos():
    r = smc.read(zigzag([10, 14, 12, 17, 15, 20, 18, 23, 21, 26]))
    labels = [s["label"] for s in r["swings"]]
    assert "HH" in labels and "HL" in labels and "LH" not in labels and "LL" not in labels
    assert r["swings"][0]["label"] is None
    assert any(e["kind"] == "BOS" and e["dir"] == "up" for e in r["events"])
    assert r["trend"] == "up"


def test_bull_fvg_until_filled():
    rows = flat(10) + [(100, 108, 100, 107), (107, 110, 103, 109)] + [(109, 111, 107, 110)] * 3
    r = smc.read(frame(rows))
    assert any(g["dir"] == "bull" and g["bottom"] == 101 and g["top"] == 103 for g in r["fvgs"])
    filled = smc.read(frame(rows + [(110, 110, 100, 101)]))
    assert not any(g["dir"] == "bull" and g["bottom"] == 101 for g in filled["fvgs"])


def test_high_sweep():
    rows = flat(8) + [(100, 110, 99, 105)] + [(100, 101, 99, 100)] * 5 + [(101, 112, 100, 102)]
    r = smc.read(frame(rows))
    assert [(s["side"], s["level"]) for s in r["sweeps"]] == [("high", 110.0)]


def test_too_few_bars():
    r = smc.read(frame(flat(5)))
    assert r == {"swings": [], "events": [], "order_blocks": [], "fvgs": [], "sweeps": [], "trend": "range"}


def test_route(client):
    days = seed(40)
    r = client.get("/api/prices/aaa/smc")
    assert r.status_code == 200 and set(r.json()) == {
        "swings",
        "events",
        "order_blocks",
        "fvgs",
        "sweeps",
        "trend",
    }
    assert days
    assert client.get("/api/prices/NOPE/smc").status_code == 404
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('EMPTY','e',1)")
    r = client.get("/api/prices/EMPTY/smc")
    assert r.status_code == 200 and r.json()["swings"] == []

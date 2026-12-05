import pandas as pd
import pytest

from app import db
from app.analytics import frames
from app.analytics.news_tags import tag


@pytest.mark.parametrize(
    "title,want",
    [
        ("TCS Q2 results beat estimates", "results"),
        ("Net profit rises 12% in the quarter", "results"),
        ("RBI holds repo rate steady", "policy"),
        ("SEBI tightens F&O rules", "policy"),
        ("Union Budget: tax relief expected", "policy"),
        ("Government bans onion export", "policy"),
        ("Infosys revenue up; RBI watching", "results"),
        ("TCS wins a large cloud deal", "news"),
        ("Stocks to watch today", "news"),
        ("Bandwidth expands", "news"),  # 'ban' inside a word
        ("PROFIT warning issued", "results"),
    ],
)
def test_tag(title, want):
    assert tag(title) == want


def _frame(monkeypatch):
    idx = pd.to_datetime(["2026-11-05", "2026-11-06", "2026-11-09"])  # Thu, Fri, Mon
    df = pd.DataFrame({"close": [100.0, 110.0, 121.0]}, index=idx)
    calls: list[str] = []
    monkeypatch.setattr(frames, "load_frame", lambda s, start=None: calls.append(s) or df)
    return calls


def _add(client, rows):
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('TCS','Tata',1)")
        for i, ts in enumerate(rows):
            nid = c.execute(
                "INSERT INTO news_items(source, feed, ts, title, url) VALUES ('rss','f',?,?,?)",
                (ts, f"t{i}", f"https://x/{i}"),
            ).lastrowid
            c.execute("INSERT INTO news_symbols(news_id, symbol) VALUES (?, 'TCS')", (nid,))


def test_move_pct_uses_last_bar_before_ist_date(client, monkeypatch):
    calls = _frame(monkeypatch)
    _add(
        client,
        [
            "2026-11-07T10:00:00+05:30",  # Saturday: previous bar is Fri 6th (110)
            "2026-11-06T09:00:00+05:30",  # trading day: strictly before -> Thu 5th (100)
            "2026-11-05T22:00:00+00:00",  # 6 Nov 03:30 IST: the IST date is the 6th -> 100
            "2026-11-01T10:00:00+05:30",  # before all bars -> null
        ],
    )
    r = client.get("/api/news/items?symbol=tcs").json()
    got = {n["title"]: n["move_pct"] for n in r}
    assert got["t0"] == pytest.approx(10.0)
    assert got["t1"] == pytest.approx(21.0)
    assert got["t2"] == pytest.approx(21.0)
    assert got["t3"] is None
    assert calls == ["TCS"]  # one frame for the request


def test_move_pct_null_without_bars(client, monkeypatch):
    monkeypatch.setattr(frames, "load_frame", lambda s, start=None: pd.DataFrame({"close": []}))
    _add(client, ["2026-11-07T10:00:00+05:30"])
    assert client.get("/api/news/items?symbol=TCS").json()[0]["move_pct"] is None

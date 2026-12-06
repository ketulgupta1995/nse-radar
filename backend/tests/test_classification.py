import json
from pathlib import Path

import pytest

from app import config, db
from app.analytics import frames
from app.sources import store
from app.sources.adapters.nse_api import NseApi, parse_symbol_data
from app.sources.base import Classification, NotFound, SourceError

FIXTURE = Path(__file__).parent / "fixtures" / "nse_symbol_data.json"


def _data() -> dict:
    return json.loads(FIXTURE.read_text())


def test_parse_fixture():
    c = parse_symbol_data(_data(), "tcs")
    assert c == Classification(
        "TCS", "Information Technology", "Information Technology", "IT - Software",
        "Computers - Software & Consulting", 27.8, 24.35, 4592.25, 2866.6,
    )  # fmt: skip


def test_parse_missing_bits():
    d = _data()
    d["equityResponse"][0]["secInfo"]["pdSymbolPe"] = "-"
    del d["equityResponse"][0]["priceInfo"]["yearHigh"]
    c = parse_symbol_data(d, "TCS")
    assert c.pe is None and c.high52 is None and c.sector == "Information Technology"


def test_parse_no_classification_is_not_found():
    with pytest.raises(NotFound):
        parse_symbol_data({"equityResponse": [{"secInfo": {"macro": "-"}}]}, "X")
    with pytest.raises(NotFound):
        parse_symbol_data({"equityResponse": []}, "X")
    with pytest.raises(SourceError):
        parse_symbol_data([], "X")


def test_registry_lists_capability():
    from app.sources import adapters  # noqa: F401

    assert "classification" in {cs.capability for cs in NseApi.capabilities}
    cs = next(c for c in NseApi.capabilities if c.capability == "classification")
    v = cs.jobs[0]
    assert cs.mode == "by_symbol" and v.min_age_hours == 144 and v.schedule["weekday"] == 6


def test_saver_upserts():
    db.init_db()
    with db.tx() as c:
        one = [parse_symbol_data(_data(), "TCS")]
        assert store.save("classification", "nse_api", one, key="TCS", conn=c) == 1
        d = _data()
        d["equityResponse"][0]["secInfo"]["industryInfo"] = "Software"
        store.save("classification", "nse_api", [parse_symbol_data(d, "TCS")], key="TCS", conn=c)
        rows = c.execute("SELECT * FROM classification").fetchall()
    assert len(rows) == 1 and rows[0]["industry"] == "Software" and rows[0]["source"] == "nse_api"


def test_migration_on_old_db():
    db.init_db()
    conn = db.connect()
    conn.execute("DROP TABLE classification")
    conn.execute("PRAGMA user_version=15")
    conn.close()
    db.init_db()
    with db.tx() as c:
        c.execute("SELECT symbol, macro, sector, industry, basic_industry, pe, sector_pe, high52, low52, "
                  "source, fetched_at FROM classification")
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION == 23


def _seed() -> None:
    db.init_db()
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('TCS','Tata',1)")
        store.save("classification", "nse_api", [parse_symbol_data(_data(), "TCS")], key="TCS", conn=c)


def test_symbols_route_includes_classification(client):
    _seed()
    r = client.get("/api/symbols/TCS").json()
    assert r["classification"]["sector"] == "Information Technology"
    assert r["classification"]["pe"] == 27.8
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('ABC','Abc',1)")
    assert client.get("/api/symbols/ABC").json()["classification"] is None


def test_classification_map_cached_and_invalidated(monkeypatch):
    _seed()
    frames.invalidate()
    m = frames.classification_map()
    assert m["TCS"]["basic_industry"] == "Computers - Software & Consulting"
    with db.tx() as c:
        c.execute("UPDATE classification SET sector='Changed' WHERE symbol='TCS'")
    assert frames.classification_map()["TCS"]["sector"] == "Information Technology"  # cached
    frames.invalidate()
    assert frames.classification_map()["TCS"]["sector"] == "Changed"


def test_classification_map_vercel_ttl(monkeypatch):
    _seed()
    monkeypatch.setattr(config, "RUNTIME", "vercel")
    frames.invalidate()
    assert "TCS" in frames.classification_map()
    with db.tx() as c:
        c.execute("UPDATE classification SET sector='New' WHERE symbol='TCS'")
    assert frames.classification_map()["TCS"]["sector"] != "New"
    monkeypatch.setattr(frames, "_cleared_at", frames._cleared_at - frames.VERCEL_CACHE_TTL_S - 1)
    assert frames.classification_map()["TCS"]["sector"] == "New"


def test_routes_survive_before_the_migration(client):
    """Vercel may serve the new code before the drain creates the table: no 500, just no classification."""
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('ABC','Abc',1)")
        c.execute("DROP TABLE classification")
    assert client.get("/api/symbols/ABC").json()["classification"] is None
    note = client.get("/api/research-note/ABC")
    assert note.status_code == 200


def test_fetchone_if_table_reraises_other_errors():
    with db.tx() as c, pytest.raises(Exception, match="syntax"):
        db.fetchone_if_table(c, "SELEC 1")

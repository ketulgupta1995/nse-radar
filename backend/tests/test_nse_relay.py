"""Laptop relay (N038): fetch once, write only the changes to each target. Two local SQLite files stand in
for Turso and data/stock.db; no network, no Turso."""

import json
import shutil
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app import config, db
from app.sources import http, registry, relay
from app.sources.adapters.nse_api import NseApi
from app.sources.base import (
    Announcement,
    BaseSource,
    CapabilitySpec,
    Classification,
    Event,
    JobVariant,
    NotFound,
    Quarter,
    SourceRefused,
)

SRC = "relay_fake"


class FakeNse(BaseSource):
    name = SRC
    label = "Fake NSE"
    description = "test"
    homepage = "https://example.invalid"
    capabilities = (
        CapabilitySpec("classification", "by_symbol", (JobVariant(min_age_hours=144, max_items=600),)),
        CapabilitySpec("quarters", "by_symbol", (JobVariant(min_age_hours=168, max_items=60),)),
        CapabilitySpec(
            "announcements",
            "by_symbol",
            (
                JobVariant(suffix="watch", scope="watch", min_age_hours=1),
                JobVariant(suffix="all", min_age_hours=20, params={"days": 3}),
            ),
        ),
        CapabilitySpec("events", "whole", (JobVariant(min_age_hours=20),)),
    )

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.pe = {"AAA": 10.0, "BBB": 20.0}
        self.refuse_at: str | None = None

    def classification(self, symbol: str) -> Classification:
        self.calls.append(("classification", symbol))
        if symbol == self.refuse_at:
            raise SourceRefused("HTTP 403")
        if symbol == "CCC":
            raise NotFound("no classification")
        return Classification(symbol, "Macro", "Sector", "Industry", "Basic", self.pe[symbol])

    def quarters(self, symbol: str, known_periods: set[str]) -> list[Quarter]:
        self.calls.append(("quarters", symbol, frozenset(known_periods)))
        periods = ("2026-06-30", "2026-09-30")
        return [Quarter(symbol, p, True, revenue=100.0) for p in periods if p not in known_periods]

    def announcements(self, symbol: str, since: date) -> list[Announcement]:
        self.calls.append(("announcements", symbol, since))
        return [Announcement(symbol, "2026-12-04T10:00:00", f"{symbol} results")]

    def events(self) -> list[Event]:
        self.calls.append(("events",))
        return [Event("AAA", "2026-12-20", "Financial Results")]


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr("app.timeutil.today", lambda: date(2026, 12, 6))
    src = FakeNse()
    registry.register(src)
    yield src
    registry._sources.pop(SRC, None)


def _connect(path: Path):
    def go() -> sqlite3.Connection:
        c = sqlite3.connect(path, isolation_level=None)
        c.row_factory = sqlite3.Row
        return c

    return go


@pytest.fixture
def targets(tmp_path) -> list[relay.Target]:
    db.init_db()
    with db.tx() as c:
        c.executemany(
            "INSERT INTO symbols(symbol, name, in_universe) VALUES (?,?,1)",
            [("AAA", "A"), ("BBB", "B"), ("CCC", "C")],
        )
    other = tmp_path / "turso.db"
    shutil.copy(config.DB_PATH, other)
    return [relay.Target("turso", _connect(other)), relay.Target("local", db.connect)]


def _count(t: relay.Target, sql: str) -> int:
    with db.tx(t.connect) as c:
        return c.execute(sql).fetchone()[0]


def test_first_run_writes_both_and_second_run_writes_nothing(fake, targets):
    caps = ("classification", "quarters", "announcements", "events")
    s = relay.run(SRC, caps, targets)
    assert s["error"] is None
    cls = s["capabilities"]["classification"]
    assert (cls["keys"], cls["ok"], cls["not_found"]) == (3, 2, 1)
    assert cls["written"] == {"turso": 2, "local": 2}
    assert s["capabilities"]["quarters"]["written"] == {"turso": 6, "local": 6}
    assert s["capabilities"]["events"]["written"] == {"turso": 1, "local": 1}
    for t in targets:
        assert _count(t, "SELECT COUNT(*) FROM classification") == 2
        assert _count(t, "SELECT COUNT(*) FROM announcements") == 3
        assert _count(t, f"SELECT COUNT(*) FROM source_fetch WHERE source='{SRC}'") == 3 + 3 + 3 + 1

    fake.calls.clear()
    again = relay.run(SRC, caps, targets)  # nothing is due yet: no fetches, no writes
    assert fake.calls == []
    assert all(c["keys"] == 0 for c in again["capabilities"].values())

    forced = relay.run(SRC, caps, targets, force=True)  # fetched again, but nothing changed
    assert fake.calls
    assert all(c["written"] == {"turso": 0, "local": 0} for c in forced["capabilities"].values())


def test_only_changed_classification_rows_are_written(fake, targets):
    relay.run(SRC, ["classification"], targets)
    fake.pe["BBB"] = 21.5
    s = relay.run(SRC, ["classification"], targets, force=True)
    assert s["capabilities"]["classification"]["written"] == {"turso": 1, "local": 1}
    with db.tx(targets[0].connect) as c:
        assert c.execute("SELECT pe FROM classification WHERE symbol='BBB'").fetchone()[0] == 21.5


def test_quarters_fetch_what_any_target_lacks(fake, targets):
    with db.tx(targets[0].connect) as c:  # "turso" already has both AAA periods, local has none
        c.executemany(
            "INSERT INTO quarters(source, symbol, period_end, consolidated) VALUES (?,?,?,1)",
            [(SRC, "AAA", "2026-06-30"), (SRC, "AAA", "2026-09-30")],
        )
    s = relay.run(SRC, ["quarters"], targets, limit=1)
    assert ("quarters", "AAA", frozenset()) in fake.calls  # local lacks them, so nothing counts as known
    assert s["capabilities"]["quarters"]["written"] == {"turso": 0, "local": 2}


def test_refusal_stops_but_keeps_what_was_fetched(fake, targets):
    fake.refuse_at = "BBB"
    s = relay.run(SRC, ["classification", "events"], targets)
    assert s["error"].startswith("refused")
    assert "events" not in s["capabilities"]
    for t in targets:
        assert _count(t, "SELECT COUNT(*) FROM classification") == 1  # AAA, fetched before the refusal
        with db.tx(t.connect) as c:
            run = relay.last_run(SRC, c)
        assert run is not None and run["error"].startswith("refused")


def test_announcements_since_follows_the_last_ok_fetch(fake, targets):
    with db.tx(targets[0].connect) as c:
        c.execute(
            "INSERT INTO source_fetch(source, capability, key, status, fetched_at, rows) "
            "VALUES (?, 'announcements', 'AAA', 'ok', '2026-12-03T15:00:00+05:30', 1)",
            (SRC,),
        )
    relay.run(SRC, ["announcements"], targets)
    since = {call[1]: call[2] for call in fake.calls if call[0] == "announcements"}
    assert since["AAA"] == date(2026, 12, 2)  # a day before the last good fetch
    assert since["BBB"] == date(2026, 12, 3)  # never fetched: the variant's 3 days


def test_seed_from_market_lab_file(targets, tmp_path):
    f = tmp_path / "classification.json"
    f.write_text(
        json.dumps(
            {
                "AAA": {
                    "macro": "M", "sector": "S", "industry": "I", "basic": "B", "pe": 12.0,
                    "fetched": 1764925200,
                },  # fmt: skip
                "ZZZ": {"macro": "M", "sector": "S", "industry": "I", "basic": "B"},  # not in the universe
                "BAD": {"macro": None, "sector": ""},
            }
        )
    )
    items = relay.load_market_lab(f)
    assert [c.symbol for c, _ in items] == ["AAA", "ZZZ"]
    assert relay.seed_classification("nse_api", items, targets) == {"turso": 1, "local": 1}
    assert relay.seed_classification("nse_api", items, targets) == {"turso": 0, "local": 0}
    with db.tx(targets[1].connect) as c:
        row = c.execute("SELECT basic_industry, source FROM classification WHERE symbol='AAA'").fetchone()
        at = c.execute("SELECT fetched_at FROM source_fetch WHERE key='AAA'").fetchone()[0]
    assert tuple(row) == ("B", "nse_api")
    assert at.startswith("2025-12-05")  # the file's own fetch time, so the weekly refresh isn't due at once


def test_sources_route_shows_the_relay_run(client):
    db.init_db()
    registry.clear()
    registry.register(FakeNse())
    registry.register(type("Other", (FakeNse,), {"name": "relay_other"})())
    caps = {"quarters": {"ok": 5, "failed": 1}, "events": {"ok": 1, "failed": 0}}
    run = {"at": "2026-12-06T20:00", "error": None, "capabilities": caps}
    with db.tx() as c:
        db.set_setting(relay.SETTING, {SRC: run}, c)
    try:
        by_name = {s["name"]: s for s in client.get("/api/sources").json()}
    finally:
        registry.clear()
    assert by_name[SRC]["relay"] == {"at": "2026-12-06T20:00", "ok": 6, "failed": 1, "error": None}
    assert by_name["relay_other"]["relay"] is None
    assert relay.SETTING not in client.get("/api/settings").json()  # internal: never in the settings page


def test_classification_warms_up_the_nse_session(monkeypatch):
    seen: list[tuple[str, dict]] = []
    body = (Path(__file__).parent / "fixtures" / "nse_symbol_data.json").read_bytes()

    def serve(url, params, headers):
        seen.append((url, dict(headers)))
        return (200, b"<html></html>") if url == "https://www.nseindia.com/" else (200, body)

    monkeypatch.setattr(NseApi, "_warmed", False)
    http.set_transport(serve)
    try:
        src = NseApi()
        assert src.classification("tcs").basic_industry == "Computers - Software & Consulting"
        src.classification("TCS")
    finally:
        http.set_transport(None)
    urls = [u for u, _ in seen]
    assert urls[0] == "https://www.nseindia.com/" and urls.count("https://www.nseindia.com/") == 1
    assert seen[1][1]["Referer"] == "https://www.nseindia.com/"

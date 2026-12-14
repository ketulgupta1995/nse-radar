# ruff: noqa: E501
"""N059 (planner notes): paper trades close themselves at the next trading day's open; real ones never."""

import pandas as pd
from test_positions import seed

from app import db
from app.analytics import adjust, frames
from app.jobs.defs import evening_build, paper_close
from app.signals import paper_close as pc
from app.sources import registry
from app.sources.base import Bar, BaseSource, CapabilitySpec
from app.sources.store import save_bars

BUY = "2026-10-28"  # the seed's last bar (AAA closes at 100 every day)


class Ctx:
    def set_total(self, n):
        pass

    def check_stop(self):
        pass

    def item(self, *a):
        pass


def add_bars(rows: list[tuple[float, float, float, float]]) -> None:
    """(open, high, low, close) bars from 29 Oct (the day after the buy)."""
    days = pd.bdate_range("2026-10-29", periods=len(rows))
    with db.tx() as c:
        save_bars("raw", [Bar("AAA", d.strftime("%Y-%m-%d"), *r, 1000) for d, r in zip(days, rows, strict=True)], c)
    frames.invalidate()


def buy(paper: bool, stop=95.0, target=110.0, time_stop="2026-12-31", symbol="AAA") -> int:
    with db.tx() as c:
        return c.execute(
            "INSERT INTO positions(symbol, qty, entry_date, entry_price, stop, target, time_stop_date, paper, "
            "source_strategy_id, created_at) VALUES (?,10,?,100,?,?,?,?,1,'x')",
            (symbol, BUY, stop, target, time_stop, int(paper)),
        ).lastrowid  # fmt: skip


def row(pid: int) -> dict:
    with db.tx() as c:
        return dict(c.execute("SELECT * FROM positions WHERE id=?", (pid,)).fetchone())


FLAT = (100.0, 101.0, 99.0, 100.0)


def test_stop_target_and_time_close_at_the_next_days_open(client):
    seed()
    a, b, t = buy(True, time_stop="2026-11-02"), buy(True), buy(True, time_stop="2026-12-31")
    # 29 Oct: close 94 (stop 95 hit; the next open 92 is the fill); the other two see the same bars
    add_bars([(100, 101, 93, 94), (92, 93, 90, 91)])
    done = pc.close_due()
    assert done == {"stop": 3}
    for pid in (a, b, t):
        r = row(pid)
        assert (r["status"], r["exit_date"], r["exit_price"], r["exit_reason"]) == ("closed", "2026-10-30", 92, "stop")


def test_target_and_time_stop_reasons_and_fills(client):
    seed()
    up = buy(True, stop=90, target=105)
    late = buy(True, stop=90, target=200, time_stop="2026-10-30")  # past its time limit on 30 Oct
    add_bars([(100, 101, 99, 100), (101, 107, 100, 106), (108, 109, 107, 108), (109, 110, 108, 109)])
    assert pc.close_due() == {"target": 1, "time stop": 1}
    r = row(up)  # closed 106 >= 105 on 30 Oct, so it is sold at the next bar's open (2 Nov, 108)
    assert r["exit_reason"] == "target" and r["exit_date"] == "2026-11-02" and r["exit_price"] == 108
    r = row(late)  # 30 Oct's bar is on its time-stop date: sold at 2 Nov's open
    assert (r["exit_reason"], r["exit_date"], r["exit_price"]) == ("time stop", "2026-11-02", 108)


def test_waits_when_the_next_bar_is_not_in_yet_then_closes(client):
    seed()
    pid = buy(True)
    add_bars([(100, 101, 93, 94)])  # the stop is hit on the newest bar: the fill bar does not exist yet
    assert pc.close_due() == {} and row(pid)["status"] == "open"
    add_bars([(100, 101, 93, 94), (92, 93, 90, 91)])
    assert pc.close_due() == {"stop": 1}
    assert row(pid)["exit_price"] == 92


def test_no_trigger_no_close_and_the_buy_day_itself_does_not_count(client):
    seed()
    pid = buy(True, stop=101)  # the seed's closes of 100 on or before the buy day are not "after the buy"
    add_bars([(103, 104, 102, 103), (103, 104, 102, 103)])
    assert pc.close_due() == {} and row(pid)["status"] == "open"


def test_real_positions_are_never_closed_and_it_is_idempotent(client):
    seed()
    real, paper = buy(False), buy(True)
    add_bars([(100, 101, 93, 94), (92, 93, 90, 91)])
    assert pc.close_due() == {"stop": 1}
    assert row(real)["status"] == "open" and row(real)["exit_price"] is None
    before = row(paper)
    assert pc.close_due() == {} and row(paper) == before  # a second run changes nothing


def test_an_owner_close_is_not_overwritten(client):
    seed()
    pid = buy(True)
    with db.tx() as c:
        c.execute("UPDATE positions SET status='closed', exit_date=?, exit_price=99, exit_reason='other' "
                  "WHERE id=?", (BUY, pid))  # fmt: skip
    add_bars([(100, 101, 93, 94), (92, 93, 90, 91)])
    assert pc.close_due() == {} and row(pid)["exit_price"] == 99


def test_job_reports_counts_only_and_is_an_evening_step(client):
    seed()
    buy(True)
    add_bars([(100, 101, 93, 94), (92, 93, 90, 91)])
    assert paper_close.run(Ctx()) == "1 stop"  # type: ignore[arg-type]  # counts only: the log is public
    assert paper_close.run(Ctx()) == "no paper trade to close"  # type: ignore[arg-type]
    assert "paper_close" in evening_build.STEPS
    assert evening_build.STEPS.index("paper_close") < evening_build.STEPS.index("alerts_scan")


def test_home_says_what_was_closed(client):
    seed()
    pid = buy(True)
    add_bars([(100, 101, 93, 94), (92, 93, 90, 91)])
    pc.close_due()
    db.set_setting("home_snapshot", {"at": "t", "as_of": "2026-10-30", "regime": None, "plan": [], "leaders": [],
                                     "laggards": [], "sectors": [], "changed_overnight": []})  # fmt: skip
    note = client.get("/api/home").json()["next_step"]["paper_closed"]
    assert note == "Closed for you at the open: AAA (practice trade) hit its stop, sold at ₹92."
    assert row(pid)["exit_checklist_id"] is None


# ---- review fixes ------------------------------------------------------------------------------------


def unadjusted() -> None:
    """The seed's bars source, but one whose bars the app adjusts itself (like NSE's bhavcopy), so
    `adjustment_factors` shapes the frame as in production."""
    registry.clear()
    registry.register(type(
        "raw", (BaseSource,),
        {"name": "raw", "label": "raw", "description": "d", "homepage": "h",
         "capabilities": (CapabilitySpec("bars", "by_symbol", (), adjusted=False),)},
    )())  # fmt: skip
    frames.invalidate()


def test_a_split_after_the_buy_does_not_fake_a_stop_and_the_fill_is_in_the_buy_days_prices(client, monkeypatch):
    seed()
    unadjusted()
    pid = buy(True, stop=95, target=110)  # bought at 100 on 28 Oct; a 1:2 split goes ex on 30 Oct
    monkeypatch.setattr(adjust, "adjustment_factors", lambda sym, conn: [("2026-10-28", 0.9), ("2026-10-30", 0.5)])
    # raw bars: 29 Oct is pre-split (98, so 49 in today's adjusted frame); from 30 Oct post-split (96 -> 48)
    add_bars([(99, 100, 97, 98), (48.5, 49, 47.8, 48), (48, 49, 47.9, 48.5), (48, 48.2, 46.5, 47), (46, 47, 45, 46)])
    assert pc.close_due() == {"stop": 1}  # 49 <= 95 would have closed it on 29 Oct without the scaling
    r = row(pid)  # 3 Nov closed 47 (94 before the split) <= 95; sold at 4 Nov's open 46, i.e. 92 per old share
    assert (r["exit_reason"], r["exit_date"], r["exit_price"]) == ("stop", "2026-11-04", 92)


def test_entry_scale_counts_only_events_after_the_buy(client, monkeypatch):
    monkeypatch.setattr(adjust, "adjustment_factors",
                        lambda sym, conn: [("2026-01-05", 0.2), ("2026-10-28", 0.9), ("2026-11-02", 0.5)])
    assert pc.entry_scale("AAA", BUY, None) == 0.5


class _NoRowcount:
    """A connection whose write results are unknown, like a COMMIT batch on the Actions replica."""

    def __init__(self, conn):
        self._c = conn

    def execute(self, sql, params=()):
        cur = self._c.execute(sql, params)
        if sql.lstrip().upper().startswith("UPDATE"):
            class Cur:
                @property
                def rowcount(self):
                    raise AssertionError("rowcount of a batched write is unknown on the replica")
            return Cur()
        return cur

    def __getattr__(self, name):
        return getattr(self._c, name)


def test_never_reads_a_write_result_so_the_replica_batch_works(client, monkeypatch):
    import contextlib

    seed()
    pid = buy(True)
    add_bars([(100, 101, 93, 94), (92, 93, 90, 91)])
    real_tx = pc.db.tx

    @contextlib.contextmanager
    def tx():
        with real_tx() as c:
            yield _NoRowcount(c)

    monkeypatch.setattr(pc.db, "tx", tx)
    assert pc.close_due() == {"stop": 1} and row(pid)["status"] == "closed"
    assert pc.close_due() == {}

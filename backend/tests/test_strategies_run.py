from strategy_util import add_strategy

from app import db
from app.jobs.defs import strategies_run

RULE = {"all": [{"left": {"ind": "rsi", "params": {"n": 14}}, "op": "<", "right": {"value": 60}}]}


def _setup() -> tuple[int, int]:
    db.init_db()
    with db.tx() as c:
        c.execute("DELETE FROM strategies")
        on = add_strategy(c, "On", RULE)
        off = add_strategy(c, "Off", RULE, enabled=0)
    return on, off


def test_runs_switched_off_strategies_too():
    on, off = _setup()
    assert strategies_run._selected({}) == [(on, "On"), (off, "Off")]  # §22: every strategy is measured


def test_named_strategies_only():
    _, off = _setup()
    assert strategies_run._selected({"strategy_ids": [off]}) == [(off, "Off")]
    assert strategies_run._selected({"keys": ["On"]})[0][1] == "On"

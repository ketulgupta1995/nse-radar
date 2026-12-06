"""Test helper: insert a strategy row (the table has several required columns, SPEC §19.1)."""

import json

SWING_EXITS = [
    {"type": "stop_atr", "params": {"k": 2}},
    {"type": "target_atr", "params": {"k": 4}},
    {"type": "time_stop", "params": {"days": 40}},
]


def add_strategy(c, name="Mine", rule=None, *, style="custom", exits=None, origin="user", enabled=1,
                 is_preset=0, key=None) -> int:  # fmt: skip
    """Insert a strategy through connection `c`; returns its id."""
    cur = c.execute(
        "INSERT INTO strategies(key, name, style, entry_rule, exits, origin, enabled, is_preset, "
        "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,'x','x')",
        (key or name.lower().replace(" ", "-"), name, style, json.dumps(rule or {}),
         json.dumps(exits or SWING_EXITS), origin, enabled, is_preset),
    )  # fmt: skip
    return cur.lastrowid

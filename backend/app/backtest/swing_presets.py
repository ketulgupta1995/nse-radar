"""Swing strategies as ready-made backtest presets (SPEC §18, N024).

`presets/swing_strategies.json` is checked when this module is imported, so a broken preset fails CI.
"""

import copy
import json
from pathlib import Path

from app.analytics.rules import validate_rule
from app.backtest import exits as exits_mod

PATH = Path(__file__).resolve().parent.parent / "presets" / "swing_strategies.json"
_FIELDS = {"key", "name", "description", "entry_rule", "exits"}


def _check(p: dict) -> None:
    where = p.get("key", "?")
    if set(p) != _FIELDS:
        raise ValueError(f"swing preset {where}: fields must be {sorted(_FIELDS)}")
    validate_rule(p["entry_rule"])
    for e in p["exits"]:
        d = exits_mod.EXITS.get(e.get("type"))
        if d is None:
            raise ValueError(f"swing preset {where}: unknown exit {e.get('type')!r}")
        exits_mod.resolve_params(d, e.get("params", {}))


def _read() -> list[dict]:
    presets = json.loads(PATH.read_text(encoding="utf-8"))
    for p in presets:
        _check(p)
    keys = [p["key"] for p in presets]
    names = [p["name"] for p in presets]
    if len(set(keys)) != len(keys) or len(set(names)) != len(names):
        raise ValueError("swing presets: keys and names must be unique")
    return presets


_PRESETS = _read()


def load() -> list[dict]:
    """The validated presets (a copy, so callers can't change them)."""
    return copy.deepcopy(_PRESETS)

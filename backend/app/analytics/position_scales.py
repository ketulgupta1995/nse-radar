"""Open positions in the buy day's prices (after a split, bonus or demerger).

Price frames are adjusted with today's factors, so every bar is in today's scale, but a position's entry
price, stop and target are in the buy day's scale. `adjust.entry_scale` says how far apart the two are, but
it costs several queries per symbol: too heavy per open position on a request. So the evening build stores
ONE settings row, `position_scales` = {position id: scale}, only for open positions whose scale is not 1
(`position_scales` job), and routes read that row (Home reads it in its one settings query) and divide the
latest close and ATR by the scale. A missing row or id means scale 1.

Freshness: a split that goes ex after the last evening build is not in the row until the next build, so
until then a position can still compare wrongly. The build runs before the next step counts as fresh.
"""

from __future__ import annotations

import logging
import sqlite3

import pandas as pd

from app import db
from app.analytics import adjust

log = logging.getLogger(__name__)
KEY = "position_scales"


def compute(conn: sqlite3.Connection) -> dict[str, float]:
    """{position id (text, as JSON keys are): scale} for open positions with a scale other than 1."""
    rows = conn.execute(
        "SELECT id, symbol, entry_date FROM positions WHERE status='open' ORDER BY id"
    ).fetchall()
    out: dict[str, float] = {}
    for r in rows:
        try:
            scale = adjust.entry_scale(r["symbol"], r["entry_date"], conn)
        except Exception:  # noqa: BLE001 - one stock's bad data must not stop the others
            log.warning("position scales: no factors for position %s", r["id"])
            continue
        if abs(scale - 1.0) > 1e-9:
            out[str(r["id"])] = scale
    return out


def parse(value: object) -> dict[int, float]:
    """The stored row as {id: scale}; anything malformed counts as no scales."""
    if not isinstance(value, dict):
        return {}
    out: dict[int, float] = {}
    for k, v in value.items():
        try:
            if float(v) > 0:
                out[int(k)] = float(v)
        except (TypeError, ValueError):
            continue
    return out


def load(conn: sqlite3.Connection | None = None) -> dict[int, float]:
    """The stored scales: one settings read. {} when the row is missing."""
    try:
        return parse(db.get_setting(KEY, conn))
    except KeyError:
        return {}


def rescale(frame: pd.DataFrame, scale: float) -> pd.DataFrame:
    """The frame's prices in the buy day's scale (volume left alone)."""
    if scale == 1.0:
        return frame
    cols = [c for c in ("open", "high", "low", "close") if c in frame.columns]
    return frame.assign(**{c: frame[c] / scale for c in cols})

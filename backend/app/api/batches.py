"""Batch overview (SPEC §12, N034): backtests started together share one `backtest_batch` run id.

Two light routes. Neither reads the `equity` or `trades` JSON, and neither queries once per batch.
Only `metrics.is` leaves the database (`json_extract`), and every lookup goes through an index
(`job_runs_job`, `backtests_run`, `backtests_parent`), so Turso reads just the batch's rows.
(`backtests_weekly` rows have no run id, so the weekly check never shows up as a batch.)
"""

import json
import os
import re

from fastapi import APIRouter, HTTPException

from app import db

router = APIRouter()

_COLS = "b.id, b.name, b.status, b.created_at, b.run_id, json_extract(b.metrics, '$.is') AS m_is"
MAX_BATCHES = 50  # the list shows the newest batches; older ones stay reachable by URL
_SUFFIX = re.compile(r"\s*#\d*\s*$")
MIN_NAME = 3


def batch_name(names: list[str | None], n: int) -> str:
    """Longest common prefix of the row names (cut at a word, minus " #N" and trailing punctuation)."""
    fallback = f"Batch of {n} backtests"
    if not names or any(not x for x in names):
        return fallback
    full = [str(x) for x in names]
    prefix = os.path.commonprefix(full)
    if any(len(x) > len(prefix) and x[len(prefix)].isalnum() and prefix[-1:].isalnum() for x in full):
        prefix = prefix.rsplit(" ", 1)[0] if " " in prefix else ""  # don't cut a word in half
    prefix = _SUFFIX.sub("", prefix).strip().rstrip(" -–—:,;.#|/(")
    return prefix if len(prefix) >= MIN_NAME else fallback


def _is(m_is: str | None) -> dict:
    return json.loads(m_is) if m_is else {}


@router.get("/backtests/batches")
def list_batches() -> list[dict]:
    with db.tx() as c:
        rows = c.execute(
            f"SELECT {_COLS} FROM backtests b WHERE b.kind='explore' AND b.run_id IN "
            "(SELECT id FROM job_runs WHERE job='backtest_batch' ORDER BY id DESC LIMIT ?) ORDER BY b.id",
            (MAX_BATCHES,),
        ).fetchall()
    groups: dict[int, list] = {}
    for r in rows:
        groups.setdefault(r["run_id"], []).append(r)
    out = []
    for run_id, rs in groups.items():
        best = None
        for r in rs:
            m = _is(r["m_is"])
            if r["status"] == "done" and m.get("cagr") is not None and (best is None or m["cagr"] > best[0]):
                best = (m["cagr"], r, m)
        out.append({
            "run_id": run_id,
            "name": batch_name([r["name"] for r in rs], len(rs)),
            "created_at": min(r["created_at"] for r in rs),
            "total": len(rs),
            "done": sum(r["status"] == "done" for r in rs),
            "failed": sum(r["status"] == "failed" for r in rs),
            "running": sum(r["status"] == "running" for r in rs),
            "best": None if best is None else {
                "id": best[1]["id"], "name": best[1]["name"] or f"Backtest {best[1]['id']}",
                "cagr": best[0], "excess": best[2].get("excess"),
            },
        })  # fmt: skip
    return sorted(out, key=lambda b: b["run_id"], reverse=True)


@router.get("/backtests/batch/{run_id}")
def get_batch(run_id: int) -> dict:
    with db.tx() as c:
        rows = c.execute(
            f"SELECT {_COLS} FROM backtests b JOIN job_runs j ON j.id = b.run_id "
            "WHERE b.run_id=? AND b.kind='explore' AND j.job='backtest_batch' ORDER BY b.id",
            (run_id,),
        ).fetchall()
        if not rows:
            raise HTTPException(404, "No batch of backtests found for this run.")
        marks = ",".join("?" * len(rows))
        finals = c.execute(
            f"SELECT parent_id, MAX(id) AS id FROM backtests WHERE kind='final' AND parent_id IN ({marks}) "
            "GROUP BY parent_id",
            [r["id"] for r in rows],
        ).fetchall()
    final_of = {f["parent_id"]: f["id"] for f in finals}
    counts: dict[str, int] = {}
    out = []
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        m = _is(r["m_is"])
        out.append({
            "id": r["id"], "name": r["name"] or f"Backtest {r['id']}", "status": r["status"],
            "cagr": m.get("cagr"), "excess": m.get("excess"), "ew_cagr": m.get("ew_cagr"),
            "max_drawdown": m.get("max_drawdown"), "volatility": m.get("volatility"),
            "trades": m.get("trades"), "win_rate": m.get("win_rate"),
            "profit_factor": m.get("profit_factor"), "avg_hold_days": m.get("avg_days"),
            "final_id": final_of.get(r["id"]),
        })  # fmt: skip
    return {
        "run_id": run_id,
        "name": batch_name([r["name"] for r in rows], len(rows)),
        "created_at": min(r["created_at"] for r in rows),
        "status_counts": counts,
        "rows": out,
    }

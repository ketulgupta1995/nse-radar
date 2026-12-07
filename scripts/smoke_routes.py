"""Smoke-test every GET route against a real database (N048).

Calls each route in `tests/test_route_weight.LIGHT` in-process (FastAPI TestClient, vercel mode) with ids
taken from the database it points at, and prints status, time and a short shape note per route. Meant for
the pre-deploy check on `turso dev` serving a copy of the owner's data:

    TURSO_DATABASE_URL=http://127.0.0.1:8080 TURSO_AUTH_TOKEN=dev STOCK_RUNTIME=vercel \
        backend/.venv/bin/python scripts/smoke_routes.py

Skips `/api/cloud/tick` (it enqueues due jobs). Exits 1 if any route answers anything but 200.
Prints only status codes, timings and row counts, never row contents (private data, AGENTS.md).
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

from fastapi.testclient import TestClient  # noqa: E402
from test_route_weight import LIGHT  # noqa: E402

from app import db  # noqa: E402
from app.main import app  # noqa: E402

SKIP = {"/api/cloud/tick"}
log = logging.getLogger("smoke")


def _one(c, sql: str, default=None):
    row = c.execute(sql).fetchone()
    return row[0] if row and row[0] is not None else default


def _ids() -> dict:
    """Real ids for the `{name}` parts of LIGHT; None where the database has no such row."""
    with db.read() as c:
        sym = _one(c, "SELECT symbol FROM symbols WHERE in_universe=1 ORDER BY symbol LIMIT 1")
        return {
            "sym": sym,
            "run_id": _one(c, "SELECT max(id) FROM job_runs"),
            "batch_run_id": _one(
                c, "SELECT max(id) FROM job_runs WHERE job='backtest_batch' AND status='done'"
            ),
            "strategy_id": _one(c, "SELECT min(id) FROM strategies"),
            "pid": _one(c, "SELECT min(id) FROM positions"),
            "backtest_id": _one(c, "SELECT max(id) FROM backtests"),
            "name": _one(c, "SELECT sector FROM classification WHERE sector IS NOT NULL LIMIT 1"),
            "request_id": _one(c, "SELECT max(id) FROM ai_requests"),
            "preset": _one(c, "SELECT key FROM strategies ORDER BY id LIMIT 1"),
            "sector": _one(c, "SELECT sector FROM classification WHERE sector IS NOT NULL LIMIT 1"),
        }


def _path(raw: str, ids: dict) -> str | None:
    """Fill a LIGHT template with real ids; None if one is missing in this database."""
    if raw.startswith("/api/backtests/batch/"):  # a batch's run id, not any job run's
        raw = raw.replace("{run_id}", "{batch_run_id}")
    path = raw.replace("preset=breakout20", f"preset={ids['preset']}")
    path = path.replace("q=S0", f"q={(ids['sym'] or 'A')[:2]}").replace("symbol=S01", f"symbol={ids['sym']}")
    path = path.replace("sector=Alpha", f"sector={ids['sector'] or ''}")
    try:
        filled = path.format(**ids)
    except KeyError:
        return None
    return None if "None" in filled else filled


def _shape(body) -> str:
    if isinstance(body, list):
        return f"list[{len(body)}]"
    if isinstance(body, dict):
        return "{" + ",".join(sorted(body)[:6]) + ("…" if len(body) > 6 else "") + "}"
    return type(body).__name__


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    ids = _ids()
    bad: list[str] = []
    with TestClient(app) as client:
        for raw in LIGHT:
            if raw.split("?")[0] in SKIP:
                continue
            path = _path(raw, ids)
            if path is None:
                print(f"skip  {raw}  (no row for it in this database)")
                continue
            t0 = time.perf_counter()
            r = client.get(path)
            ms = (time.perf_counter() - t0) * 1000
            try:
                note = _shape(r.json())
            except ValueError:
                note = r.headers.get("content-type", "")
            print(f"{r.status_code}  {ms:7.0f} ms  {path.split('?')[0]}  {note}")
            if r.status_code != 200:
                bad.append(f"{path}: {r.status_code} {r.text[:200]}")
    if bad:
        print("\nFAILED:\n" + "\n".join(bad))
        return 1
    print("\nall routes 200")
    return 0


if __name__ == "__main__":
    sys.exit(main())

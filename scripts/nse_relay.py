"""Laptop relay for NSE-only data (N038): fetch from home, write only the changes to Turso and data/stock.db.

    backend/.venv/bin/python scripts/nse_relay.py                 # every capability that is due
    backend/.venv/bin/python scripts/nse_relay.py --only quarters --limit 20
    backend/.venv/bin/python scripts/nse_relay.py --local-only    # don't touch Turso
    backend/.venv/bin/python scripts/nse_relay.py --seed-classification ../market-lab/data/classification.json

NSE refuses cloud IPs (HTTP 403 since 2026-12-03), so `nse_api` stays switched off on the cloud and this
script does its work. Turso credentials come from `.env.local` (TURSO_DATABASE_URL, TURSO_AUTH_TOKEN) and
are only used for the Turso connection: the local database stays the SQLite file. Prints counts only,
never row contents or secrets (§17.8). Never migrates Turso: the tables it writes exist since schema 16.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SOURCE = "nse_api"
CAPABILITIES = ("events", "announcements", "quarters", "actions", "classification")
TURSO_KEYS = ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN")

log = logging.getLogger("nse_relay")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--only", action="append", choices=CAPABILITIES, help="just this capability (repeatable)")
    p.add_argument("--limit", type=int, help="at most this many stocks per capability")
    p.add_argument("--force", action="store_true", help="refetch stocks even if fetched recently")
    p.add_argument("--local-only", action="store_true", help="write data/stock.db only")
    p.add_argument("--env", type=Path, default=ROOT / ".env.local", help="file with the Turso URL and token")
    p.add_argument("--seed-classification", type=Path, help="load market-lab's classification.json")
    return p.parse_args(argv)


def read_env(path: Path) -> dict[str, str]:
    """KEY=value lines; only the Turso keys are kept (the file holds other secrets too)."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key in TURSO_KEYS:
            out[key] = value.strip().strip("'\"")
    return out


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)
    if any(os.environ.get(k) for k in TURSO_KEYS):
        log.error("unset TURSO_DATABASE_URL / TURSO_AUTH_TOKEN: the local target must stay the SQLite file")
        return 2

    from app import db, dbdriver, plugins
    from app.sources import relay

    plugins.import_all("app.sources.adapters")
    db.init_db()  # the local file only (config has no Turso URL in this process)
    targets: list[relay.Target] = []
    if not args.local_only:
        env = read_env(args.env)
        if not all(env.get(k) for k in TURSO_KEYS):
            log.error("%s has no Turso URL/token (use --local-only to skip Turso)", args.env)
            return 2
        url, token = env["TURSO_DATABASE_URL"], env["TURSO_AUTH_TOKEN"]
        targets.append(relay.Target("turso", lambda: dbdriver.connect_turso(url, token)))
    targets.append(relay.Target("local", db.connect))

    if args.seed_classification:
        items = relay.load_market_lab(args.seed_classification)
        written = relay.seed_classification(SOURCE, items, targets)
        log.info("classification seed: %d in file, written %s", len(items), written)
        return 0

    summary = relay.run(SOURCE, args.only or CAPABILITIES, targets, force=args.force, limit=args.limit)
    for cap, c in summary["capabilities"].items():
        log.info(
            "%s: %d due, %d ok, %d not found, %d failed, rows written %s",
            cap, c["keys"], c["ok"], c["not_found"], c["failed"], c["written"],
        )  # fmt: skip
    if summary["error"]:
        log.error("stopped: %s", summary["error"])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

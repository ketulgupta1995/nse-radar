"""N047 (SPEC §19.8): stored links to pages that no longer exist now point at their new page.

The six-page menu replaced the old routes, and the owner chose no redirects: an old path shows the
NotFound page. Links stored in the database (`alerts.link`) are rewritten here. Unknown paths are
left alone and logged. Every new form is one `rewrite` keeps as it is, so a rerun (after a failed start
left the schema version behind) changes nothing. A bare `/ideas` stays `/ideas`: no alert scanner ever
linked to the old Logged ideas page, and `/ideas` is a live page today. Nothing else stores a path:
`settings` values and `job_runs.message` were checked on the restored database and hold none.
"""

import logging
import sqlite3
from urllib.parse import quote, unquote

log = logging.getLogger(__name__)

# paths that are already right (or never moved)
KEEP = ("/", "/alerts", "/ideas", "/trades", "/markets", "/strategies", "/settings")


def rewrite(link: str) -> str | None:
    """The new form of a stored link, the same string when it needs no change, None when unknown."""
    path, sep, query = link.partition("?")
    path = path.rstrip("/") or "/"
    tail = f"{sep}{query}" if query else ""
    if path.startswith("/stock/"):
        return link
    if path in KEEP or path.startswith(("/ideas/", "/strategies/", "/settings/")):
        return link
    if path == "/screener" or path.startswith("/screener/") or path == "/swing-radar":
        return "/ideas"
    if path == "/watchlist" or path == "/journal" or path == "/positions" or path.startswith("/positions/"):
        return "/trades"
    if path.startswith("/sectors/"):
        return "/markets?sector=" + quote(unquote(path[len("/sectors/") :]), safe="")
    if path in ("/sectors", "/research"):
        return "/markets"
    if path == "/backtests" or path.startswith("/backtests/"):
        # the old `?screen=ID` of the new-backtest form is `?strategy=ID` now
        return "/strategies" + path + tail.replace("?screen=", "?strategy=").replace("&screen=", "&strategy=")
    if path == "/track-record":
        return "/strategies"
    if path == "/jobs":
        return "/settings?tab=jobs"
    if path == "/sources":
        return "/settings?tab=sources"
    return None


def migrate(conn: sqlite3.Connection) -> None:
    rows = conn.execute("SELECT id, link FROM alerts WHERE link IS NOT NULL").fetchall()
    unknown: set[str] = set()
    for alert_id, link in rows:
        new = rewrite(link)
        if new is None:
            unknown.add(link.partition("?")[0])
        elif new != link:
            conn.execute("UPDATE alerts SET link=? WHERE id=?", (new, alert_id))
    if unknown:
        log.info("023: left %d unknown stored link path(s) alone: %s", len(unknown), sorted(unknown))

"""Weekly review (SPEC §20.2): the stored review, with each strategy's on/off switch as it is now."""

import json

from fastapi import APIRouter

from app import db
from app.signals import review

router = APIRouter()


@router.get("/review")
def get_review() -> dict | None:
    with db.tx() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (review.KEY,)).fetchone()
        if row is None:
            return None
        enabled = {r["id"]: bool(r["enabled"]) for r in c.execute("SELECT id, enabled FROM strategies")}
    data = json.loads(row["value"])
    for s in data.get("strategies", []):
        s["enabled"] = enabled.get(s["id"], False)  # turned off since the review (or deleted)
    return data

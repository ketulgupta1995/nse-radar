"""The shortlist and its score components (SPEC §10)."""

from fastapi import APIRouter

from app import db
from app.analytics import calendar, score

router = APIRouter()


@router.get("/shortlist")
def shortlist(limit: int = 20) -> list[dict]:
    items = score.score_candidates()[: max(1, limit)]
    with db.tx() as c:
        upcoming = calendar.next_results(c, [i["symbol"] for i in items])
    return [{**i, "next_results": upcoming.get(i["symbol"])} for i in items]


@router.get("/score/components")
def score_components() -> list[dict]:
    weights = db.get_setting("score_weights")
    return [
        {"name": c.name, "label": c.label, "explain": c.explain, "weight": weights.get(c.name, 0)}
        for c in score.COMPONENTS.values()
    ]

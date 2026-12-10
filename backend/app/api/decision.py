"""GET /symbols/{sym}/decision: verdict, plan, holding and past ideas for one stock (SPEC §23.2, N062)."""

from fastapi import APIRouter, HTTPException, Query

from app import db
from app.analytics import decision

router = APIRouter()


@router.get("/symbols/{sym}/decision")
def stock_decision(sym: str, strategy: int | None = Query(None)) -> dict:
    sym = sym.upper()
    with db.tx() as c:
        out = decision.build_decision(c, sym, strategy)
    if out is None:
        raise HTTPException(404, f"Unknown symbol {sym}")
    return out

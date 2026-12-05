"""Smart-money layers for the daily chart (SPEC §18)."""

from fastapi import APIRouter, HTTPException

from app import db
from app.analytics import frames, smc

router = APIRouter()


@router.get("/prices/{sym}/smc")
def smc_read(sym: str) -> dict:
    sym = sym.upper()
    frame = frames.load_frame(sym)  # one frame; heavy work stays out of the request (§17.5)
    if frame.empty:
        with db.tx() as c:
            if c.execute("SELECT 1 FROM symbols WHERE symbol=?", (sym,)).fetchone() is None:
                raise HTTPException(404, f"Unknown symbol {sym}")
    return smc.read(frame)

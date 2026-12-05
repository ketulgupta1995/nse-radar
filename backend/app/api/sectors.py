"""Sector map (SPEC §18, N030). One settings row, written by the `sector_snapshot` job."""

from typing import Literal

from fastapi import APIRouter, HTTPException

from app.analytics import frames

router = APIRouter()

Range = Literal["d1", "w1", "m1", "m3"]


def _snapshot() -> dict | None:
    return frames.setting("sector_snapshot")  # one row, reused for the vercel cache TTL


def _order(s: dict, rng: str) -> tuple:
    v = s["vs_market"].get(rng)
    return (v is None, -(v or 0.0), s["name"])


@router.get("/sectors")
def sector_list(range: Range = "d1") -> dict:
    snap = _snapshot()
    if snap is None:
        return {"at": None, "as_of": None, "range": range, "market": None, "sectors": [], "themes": []}
    rows = sorted(snap["sectors"], key=lambda s: _order(s, range))
    return {"at": snap["at"], "as_of": snap["as_of"], "range": range, "market": snap["market"],
            "sectors": rows, "themes": snap["themes"]}  # fmt: skip


@router.get("/sectors/{name:path}")
def sector_detail(name: str) -> dict:
    snap = _snapshot()
    sector = next((s for s in (snap or {}).get("sectors", []) if s["name"] == name), None)
    if snap is None or sector is None:
        raise HTTPException(404, "Unknown sector")
    return {"at": snap["at"], "as_of": snap["as_of"], "market": snap["market"], "sector": sector,
            "members": snap["members"].get(name, [])}  # fmt: skip

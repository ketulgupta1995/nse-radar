"""One-page plain-language research note for a stock (SPEC §18, N032).

Rules-based: every sentence is a template filled with a number from the database. Reads one
`symbols` row, the merged fundamentals, the last quarters, the classification row, the peers (one
query), the `sector_snapshot` setting, one stock frame and three stored index series.
"""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import Any

import pandas as pd

from app import db, timeutil
from app.analytics import frames

PRESET = Path(__file__).resolve().parent.parent / "presets" / "industries.json"
WEIGHTS = {
    "growth": 20,
    "profitability": 20,
    "balance_sheet": 15,
    "valuation": 15,
    "sector": 10,
    "economy": 10,
    "technical": 10,
}
SCORE_LABELS = {
    "growth": "Growth",
    "profitability": "Profitability",
    "balance_sheet": "Balance sheet",
    "valuation": "Valuation",
    "sector": "Sector strength",
    "economy": "Economy",
    "technical": "Share price trend",
}
MAX_PEERS = 8
MIN_PEERS = 3
QUARTERS = 8
SERIES = {"oil": "BRENT", "inr": "USDINR"}  # factor code -> stored macro series
VIX = "INDIA VIX"
CHANGE_DAYS = 91  # about 3 months
YOY_TOLERANCE_DAYS = 20
FALLBACK_NORM = 8.0


@lru_cache(maxsize=1)
def presets() -> dict:
    return json.loads(PRESET.read_text(encoding="utf-8"))


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _lin(v: float | None, a: float, b: float) -> float | None:
    """Map v from [a, b] to [0, 10]."""
    return None if v is None else round(_clip((v - a) / (b - a) * 10, 0, 10), 1)


def _mean(xs: list[float | None]) -> float | None:
    got = [x for x in xs if x is not None]
    return round(sum(got) / len(got), 1) if got else None


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _r(v: float | None, d: int = 1) -> float | None:
    return None if v is None else round(v, d)


# ---- reads ---------------------------------------------------------------------------------


def _fundamentals(sym: str, conn: sqlite3.Connection) -> dict:
    row = conn.execute("SELECT data FROM fundamentals WHERE symbol=?", (sym,)).fetchone()
    return json.loads(row["data"]) if row else {}


def _quarters(sym: str, conn: sqlite3.Connection) -> list[dict]:
    """Last 8 usable periods, oldest first: consolidated preferred, one row per period."""
    rows = conn.execute(
        "SELECT period_end, consolidated, revenue, net_profit, eps FROM quarters "
        "WHERE symbol=? AND parse_error IS NULL ORDER BY period_end DESC, consolidated DESC LIMIT 40",
        (sym,),
    ).fetchall()
    seen: dict[str, dict] = {}
    for r in rows:
        seen.setdefault(r["period_end"], dict(r))
    return sorted(seen.values(), key=lambda q: q["period_end"])[-QUARTERS:]


_PEER_FIELDS = ("market_cap_cr", "pe", "roe_pct", "debt_to_equity", "profit_growth_yoy_pct")


def _peer_rows(sym: str, cls: dict, conn: sqlite3.Connection) -> list[dict]:
    """Up to 8 peers by size, from ONE query: same basic industry if it has 3+, else the same sector."""
    basic, sector = cls.get("basic_industry"), cls.get("sector")
    if not basic and not sector:
        return []
    fields = ", ".join(f"json_extract(f.data, '$.{k}') AS f_{k}" for k in _PEER_FIELDS)
    rows = conn.execute(  # only the fields used leave the DB; the classification indexes find the rows
        f"SELECT c.symbol, c.basic_industry, c.sector, c.pe AS cpe, s.name, {fields} FROM classification c "
        "LEFT JOIN symbols s ON s.symbol=c.symbol LEFT JOIN fundamentals f ON f.symbol=c.symbol "
        "WHERE c.symbol<>? AND (c.basic_industry=? OR c.sector=?)",
        (sym, basic, sector),
    ).fetchall()
    out = []
    for r in rows:
        out.append(
            {
                "symbol": r["symbol"],
                "name": r["name"] or r["symbol"],
                "same_basic": r["basic_industry"] == basic and bool(basic),
                "same_sector": r["sector"] == sector,
                "mcap_cr": _num(r["f_market_cap_cr"]),
                "pe": _num(r["cpe"]) or _num(r["f_pe"]),
                "roe_pct": _num(r["f_roe_pct"]),
                "debt_to_equity": _num(r["f_debt_to_equity"]),
                "profit_growth_yoy_pct": _num(r["f_profit_growth_yoy_pct"]),
            }
        )
    pool = [p for p in out if p["same_basic"]]
    if len(pool) < MIN_PEERS:
        pool = [p for p in out if p["same_sector"]]
    pool.sort(key=lambda p: (-(p["mcap_cr"] or 0), p["symbol"]))
    return [{k: v for k, v in p.items() if not k.startswith("same_")} for p in pool[:MAX_PEERS]]


def _snapshot_sector(sector: str | None) -> tuple[dict | None, int]:
    if not sector:
        return None, 0  # no read at all
    snap = frames.setting("sector_snapshot")  # shared with /sectors: one parse per cache TTL
    if snap is None:
        return None, 0
    secs = snap.get("sectors", [])
    return next((s for s in secs if s.get("name") == sector), None), len(secs)


def _change(series: pd.Series) -> tuple[float | None, float | None]:
    """(latest value, % change over about 3 months) of a stored series."""
    if series.empty:
        return None, None
    last = float(series.iloc[-1])
    before = series[series.index <= series.index[-1] - pd.Timedelta(days=CHANGE_DAYS)]
    if before.empty or float(before.iloc[-1]) == 0:
        return last, None
    return last, (last / float(before.iloc[-1]) - 1) * 100


# ---- sections ------------------------------------------------------------------------------


def _yoy_pairs(qs: list[dict]) -> list[tuple[dict, dict]]:
    by = {q["period_end"]: q for q in qs}
    pairs = []
    for q in qs[-4:]:
        d0 = pd.Timestamp(q["period_end"]) - pd.DateOffset(years=1)
        hit = next(
            (p for p in by.values() if abs((pd.Timestamp(p["period_end"]) - d0).days) <= YOY_TOLERANCE_DAYS),
            None,
        )
        if hit is not None:
            pairs.append((q, hit))
    return pairs


def _growth(pairs: list[tuple[dict, dict]], key: str) -> float | None:
    a = [(q[key], p[key]) for q, p in pairs if q[key] is not None and p[key] is not None]
    if not a:
        return None
    now, then = sum(x for x, _ in a), sum(y for _, y in a)
    return (now / then - 1) * 100 if then > 0 else None


def _yoy(q: dict, prior: dict | None, k: str) -> float | None:
    if prior is None or q[k] is None or prior[k] is None or prior[k] <= 0:
        return None
    return _r((q[k] / prior[k] - 1) * 100)


def _results(qs: list[dict], fund: dict) -> dict:
    rev = [q["revenue"] for q in qs if q["revenue"] is not None]
    pat = [q["net_profit"] for q in qs if q["net_profit"] is not None]
    ttm_rev = sum(rev[-4:]) if len(rev) >= 4 else None
    ttm_pat = sum(pat[-4:]) if len(pat) >= 4 else None
    pairs = _yoy_pairs(qs)
    g_rev, g_pat = _growth(pairs, "revenue"), _growth(pairs, "net_profit")
    if g_rev is None:
        g_rev = _num(fund.get("sales_growth_yoy_pct"))
    if g_pat is None:
        g_pat = _num(fund.get("profit_growth_yoy_pct"))
    margin = ttm_pat / ttm_rev * 100 if ttm_rev and ttm_pat is not None else None
    rows = []
    for q in qs:
        prior = next(
            (
                p
                for p in qs
                if abs((pd.Timestamp(q["period_end"]) - pd.Timestamp(p["period_end"])).days - 365)
                <= YOY_TOLERANCE_DAYS
            ),
            None,
        )

        rows.append(
            {
                "period": q["period_end"],
                "revenue": q["revenue"],
                "profit": q["net_profit"],
                "revenue_yoy": _yoy(q, prior, "revenue"),
                "profit_yoy": _yoy(q, prior, "net_profit"),
            }
        )
    text = None
    if g_rev is not None or g_pat is not None:
        bits = [
            f"sales are {'up' if g >= 0 else 'down'} {abs(g):.0f}%"
            if k == "s"
            else f"profit is {'up' if g >= 0 else 'down'} {abs(g):.0f}%"
            for k, g in (("s", g_rev), ("p", g_pat))
            if g is not None
        ]
        text = "Against the same period a year earlier, " + " and ".join(bits) + "."
    return {
        "rows": rows,
        "ttm_revenue": _r(ttm_rev, 0),
        "ttm_profit": _r(ttm_pat, 0),
        "margin_pct": _r(margin),
        "revenue_growth_pct": _r(g_rev),
        "profit_growth_pct": _r(g_pat),
        "profit_quarters": sum(1 for p in pat if p > 0),
        "quarters": len(pat),
        "text": text,
    }


def _finances(fund: dict, macro: str | None) -> dict:
    keys = ("roe_pct", "roce_pct", "debt_to_equity", "promoter_pct", "dividend_yield_pct")
    vals = {k: _num(fund.get(k)) for k in keys}
    fs = macro == "Financial Services"
    lines = []
    if vals["roe_pct"] is not None:
        lines.append(
            f"It earns {vals['roe_pct']:.0f} a year on every 100 of shareholders' money (return on equity)."
        )
    if vals["debt_to_equity"] is not None and not fs:
        lines.append(
            f"It owes {vals['debt_to_equity']:.1f} for every 1 of shareholders' money (debt to equity)."
        )
    return {**vals, "financial_company": fs, "lines": lines}


def _valuation(pe: float | None, sector_pe: float | None, peers: list[dict]) -> dict:
    peer_pes = [p["pe"] for p in peers if p["pe"] and p["pe"] > 0]
    med = median(peer_pes) if peer_pes else None
    text = None
    if pe and pe > 0:
        text = f"At today's price you pay {pe:.0f} times one year's profit"
        ref = sector_pe or med
        if ref:
            word = (
                "cheaper than" if pe < 0.9 * ref else "dearer than" if pe > 1.1 * ref else "about the same as"
            )
            text += f", {word} {'its sector' if sector_pe else 'its peers'} ({ref:.0f} times)"
        text += "."
    return {
        "pe": _r(pe),
        "sector_pe": _r(sector_pe),
        "peer_median_pe": _r(med),
        "peer_count": len(peer_pes),
        "text": text,
    }


def _sector(sec: dict | None, n: int, name: str | None) -> dict:
    if sec is None:
        return {"name": name, "rank": None, "of": n, "vs_market": {}, "breadth": None, "text": None}
    rank = (sec.get("rank") or {}).get("m3")
    vs = sec.get("vs_market") or {}
    m3 = vs.get("m3")
    text = None
    if m3 is not None:
        word = "beaten" if m3 >= 0 else "lagged"
        text = f"Its sector, {name}, has {word} the market by {abs(m3):.1f} points over 3 months"
        text += f" (rank {rank} of {n})." if rank else "."
    return {
        "name": name,
        "rank": rank,
        "of": n,
        "vs_market": {k: vs.get(k) for k in ("d1", "w1", "m1", "m3")},
        "breadth": sec.get("breadth"),
        "text": text,
    }


def _technical(frame: pd.DataFrame, bench: pd.Series) -> dict:
    out: dict = {
        "close": None,
        "sma50": None,
        "sma200": None,
        "above_50": None,
        "above_200": None,
        "rs63": None,
        "text": None,
    }
    if frame.empty:
        return out
    close = frame["close"].astype(float)
    last = float(close.iloc[-1])
    out["close"] = _r(last, 2)
    if len(close) >= 50:
        out["sma50"] = _r(float(close.tail(50).mean()), 2)
        out["above_50"] = last > out["sma50"]
    if len(close) >= 200:
        out["sma200"] = _r(float(close.tail(200).mean()), 2)
        out["above_200"] = last > out["sma200"]
    if len(close) > 63 and len(bench) > 63:
        stock = (last / float(close.iloc[-64]) - 1) * 100
        mkt = (float(bench.iloc[-1]) / float(bench.iloc[-64]) - 1) * 100
        out["rs63"] = _r(stock - mkt)
    bits = [
        f"The share is {'above' if out[k] else 'below'} its {n}-day average"
        for k, n in (("above_50", 50), ("above_200", 200))
        if out[k] is not None
    ]
    if bits:
        out["text"] = " and ".join(bits) + (
            f", and has {'beaten' if out['rs63'] >= 0 else 'trailed'} the market by "
            f"{abs(out['rs63']):.0f} points over 3 months."
            if out["rs63"] is not None
            else "."
        )
    return out


def _direction(code: str, name: str, eff: int) -> str:
    if code == "inr":
        up = "when the rupee weakens"
    elif code == "rates":
        up = "when interest rates fall"
    elif code == "reg":
        up = "when rules and approvals get tighter"
    else:
        up = f"if {name.lower()} rises"
    if eff > 0:
        return f"Does better {up}."
    if eff < 0:
        return f"Does worse {up}."
    if code == "reg":
        return "Can be hurt or helped either way by rules and approvals."
    return f"Can be hurt or helped either way by {name.lower()}."


def _economy(info: dict, series: dict[str, pd.Series], vix: pd.Series) -> tuple[list[dict], float]:
    """(one entry per factor, net push). push is +1 helping, -1 hurting, 0 hurt either way, None unknown."""
    names = presets()["_factors"]
    why = info.get("why", {})
    out, tail = [], 0.0
    for code, eff in info.get("factors", {}).items():
        name = names.get(code, code)
        entry: dict = {
            "factor": code,
            "name": name,
            "effect": eff,
            "why": why.get(code),
            "direction": _direction(code, name, eff),
            "series": SERIES.get(code),
            "value": None,
            "change_pct": None,
            "push": None,
            "verdict": None,
        }
        s = series.get(code)
        if s is not None:
            entry["value"], ch = _change(s)
            entry["change_pct"] = _r(ch)
            if ch is not None:
                thr = 1.5 if code == "inr" else 3
                if eff != 0 and abs(ch) >= thr:
                    entry["push"] = eff * (1 if ch > 0 else -1)
                    tail += entry["push"]
                elif eff == 0 and abs(ch) >= 10:
                    entry["push"], tail = 0, tail - 0.5
                else:
                    entry["push"] = None
                move = f"{name} is {'up' if ch >= 0 else 'down'} {abs(ch):.1f}% over 3 months"
                entry["verdict"] = move + {
                    1: ", which helps it.",
                    -1: ", which hurts it.",
                    0: "; big swings hurt it either way.",
                }.get(entry["push"], ", too small a move to matter.")
        out.append(entry)
    if not vix.empty:
        v, ch = _change(vix)
        word = "calm" if v is not None and v < 15 else "nervous" if v is not None and v >= 20 else "normal"
        out.append(
            {
                "factor": "vix",
                "name": "Market mood (India VIX)",
                "effect": 0,
                "why": None,
                "direction": "A higher India VIX means the market expects bigger swings.",
                "series": VIX,
                "value": _r(v),
                "change_pct": _r(ch),
                "push": None,
                "verdict": f"India VIX is {v:.1f}, so the market mood is {word}.",
            }
        )
    return out, tail


# ---- scores --------------------------------------------------------------------------------


def _scores(
    res: dict,
    fin: dict,
    val: dict,
    sec: dict,
    tail: float,
    has_econ: bool,
    tech: dict,
    norm: float,
    fund: dict,
) -> dict[str, float | None]:
    cons = res["profit_quarters"] / res["quarters"] * 10 if res["quarters"] else None
    growth = _mean(
        [
            _lin(res["revenue_growth_pct"], -10, 25),
            _lin(res["profit_growth_pct"], -20, 40),
            _lin(_num(fund.get("profit_growth_3y_pct")), -10, 30),
        ]
    )
    margin = res["margin_pct"]
    profit = _mean([_lin(margin / norm if margin is not None else None, 0, 2), _lin(fin["roe_pct"], 0, 25)])
    de = fin["debt_to_equity"]
    de_s = (
        None
        if de is None or fin["financial_company"]
        else (10 if de < 0.3 else 8 if de < 0.6 else 6 if de < 1 else 3.5 if de < 2 else 1)
    )
    balance = _mean([de_s, cons])
    ref = val["sector_pe"] or val["peer_median_pe"]
    value = None
    if val["pe"] and val["pe"] > 0 and ref:
        r = val["pe"] / ref
        value = (
            9
            if r <= 0.7
            else 7.5
            if r <= 0.9
            else 6
            if r <= 1.1
            else 4.5
            if r <= 1.4
            else 3
            if r <= 2
            else 1.5
        )
        g = res["profit_growth_pct"]
        if g is not None and g > 25 and r < 1.6:
            value = min(10, value + 1.5)
    sector = _lin(sec["vs_market"].get("m3"), -10, 10)
    economy = round(_clip(5 + tail * 1.5, 0, 10), 1) if has_econ else None
    pts = [
        (3, tech["above_50"]),
        (4, tech["above_200"]),
        (3, None if tech["rs63"] is None else tech["rs63"] > 0),
    ]
    have = [(w, ok) for w, ok in pts if ok is not None]
    technical = round(sum(w for w, ok in have if ok) / sum(w for w, _ in have) * 10, 1) if have else None
    return {
        "growth": growth,
        "profitability": profit,
        "balance_sheet": balance,
        "valuation": value,
        "sector": sector,
        "economy": economy,
        "technical": technical,
    }


def _grade(total: int | None) -> str | None:
    if total is None:
        return None
    return "A" if total >= 75 else "B" if total >= 62 else "C" if total >= 48 else "D" if total >= 35 else "E"


def _swot(
    res: dict, fin: dict, val: dict, sec: dict, tech: dict, norm: float, mcap: float | None, peers: list[dict]
) -> dict:
    s: list[str] = []
    w: list[str] = []
    g_pat, g_rev, margin = res["profit_growth_pct"], res["revenue_growth_pct"], res["margin_pct"]
    if g_pat is not None and g_pat > 20:
        s.append(f"Profit is growing fast: up {g_pat:.0f}% on a year earlier.")
    if g_rev is not None and g_rev > 15:
        s.append(f"Sales are growing: up {g_rev:.0f}% on a year earlier.")
    if margin is not None and margin >= norm:
        s.append(
            f"Keeps a healthy share of sales as profit ({margin:.1f}%, "
            f"usual for its kind is about {norm:.0f}%)."
        )
    if res["quarters"] >= 6 and res["profit_quarters"] == res["quarters"]:
        s.append(f"Made a profit in every one of the last {res['quarters']} quarters.")
    de = fin["debt_to_equity"]
    if de is not None and not fin["financial_company"] and de < 0.3:
        s.append(f"Very little debt ({de:.1f} for every 1 of its own money).")
    if peers and mcap and all(mcap >= (p["mcap_cr"] or 0) for p in peers):
        s.append("The biggest company among its peers.")
    if tech["rs63"] is not None and tech["rs63"] > 10:
        s.append(f"The share has beaten the market by {tech['rs63']:.0f} points over 3 months.")
    m3 = sec["vs_market"].get("m3")
    if m3 is not None and m3 > 3:
        s.append(f"Its sector has beaten the market by {m3:.0f} points over 3 months: money is flowing in.")
    pe, ref = val["pe"], val["sector_pe"] or val["peer_median_pe"]
    if pe and ref and pe < 0.85 * ref and (g_pat or 0) > 0:
        s.append(
            f"Cheaper than its sector ({pe:.0f} times profit against {ref:.0f}) "
            "while profit is still growing."
        )
    if margin is not None and margin < norm / 2:
        w.append(f"Thin profit margin ({margin:.1f}% of sales), so small cost changes hurt.")
    if g_pat is not None and g_pat < -10:
        w.append(f"Profit fell {abs(g_pat):.0f}% against a year earlier.")
    if g_rev is not None and g_rev < -5:
        w.append(f"Sales shrank {abs(g_rev):.0f}% against a year earlier.")
    if res["quarters"] and res["profit_quarters"] < res["quarters"]:
        w.append(
            f"Made a loss in {res['quarters'] - res['profit_quarters']} "
            f"of the last {res['quarters']} quarters."
        )
    if de is not None and not fin["financial_company"] and de > 1.5:
        w.append(f"Carries a lot of debt ({de:.1f} for every 1 of its own money).")
    if pe and ref and pe > 1.5 * ref:
        w.append(f"Expensive: {pe:.0f} times its yearly profit against about {ref:.0f} for its sector.")
    if m3 is not None and m3 < -3:
        w.append(f"Its sector has lagged the market by {abs(m3):.0f} points over 3 months.")
    if tech["above_200"] is False:
        w.append("The share is below its 200-day average, a sign of a weak long-term trend.")
    return {"Strengths": s, "Weaknesses": w}


# ---- build ---------------------------------------------------------------------------------


def _info(basic: str | None, macro: str | None, sector: str | None) -> tuple[dict, bool]:
    p = presets()
    if basic and basic in p:
        return p[basic], True
    d = p.get("_defaults", {}).get(macro or "")
    if d:
        return d, False
    where = f"in the {sector} sector" if sector else "listed on NSE"
    return {
        "what": f"A company {where}. We have no plain-language explainer for its exact business.",
        "factors": {},
        "why": {},
    }, False


def _size_word(mcap: float | None) -> str | None:
    if mcap is None:
        return None
    return (
        "very large"
        if mcap >= 100000
        else "large"
        if mcap >= 50000
        else "mid-sized"
        if mcap >= 15000
        else "small"
        if mcap >= 3000
        else "very small"
    )


def build(sym: str, conn: sqlite3.Connection) -> dict:
    """The note for `sym`. Raises KeyError for a symbol the app doesn't know."""
    sym = sym.upper()
    row = conn.execute("SELECT name, industry FROM symbols WHERE symbol=?", (sym,)).fetchone()
    if row is None:
        raise KeyError(sym)
    fund = _fundamentals(sym, conn)
    qs = _quarters(sym, conn)
    crow = db.fetchone_if_table(  # None until the drain has applied the N029 migration
        conn,
        "SELECT macro, sector, industry, basic_industry, pe, sector_pe FROM classification WHERE symbol=?",
        (sym,),
    )
    cls = dict(crow) if crow else {}
    sector_name = cls.get("sector") or row["industry"]
    peers = _peer_rows(sym, cls, conn) if cls else []
    sec_row, n_sectors = _snapshot_sector(cls.get("sector"))
    info, known = _info(cls.get("basic_industry"), cls.get("macro"), sector_name)
    norm = float(presets().get("_margin_norm", {}).get(cls.get("macro") or "", FALLBACK_NORM))

    start = (timeutil.today() - timedelta(days=420)).isoformat()
    frame = frames.load_frame(sym)  # the stock page's cached full frame (same key): no extra bars read
    frame = frame[frame.index >= pd.Timestamp(start)]
    bench = frames.load_benchmark(start)
    series = {
        code: frames.load_index(name, 140) for code, name in SERIES.items() if code in info.get("factors", {})
    }
    vix = frames.load_index(VIX, 140)

    res = _results(qs, fund)
    fin = _finances(fund, cls.get("macro"))
    mcap = _num(fund.get("market_cap_cr"))
    pe = _num(cls.get("pe")) or _num(fund.get("pe"))
    if (not pe or pe <= 0) and res["ttm_profit"] and res["ttm_profit"] > 0 and mcap:
        pe = mcap / res["ttm_profit"]
    val = _valuation(pe, _num(cls.get("sector_pe")), peers)
    sec = _sector(sec_row, n_sectors, sector_name)
    tech = _technical(frame, bench)
    econ, tail = _economy(info, series, vix)
    scores = _scores(
        res, fin, val, sec, tail, any(e["push"] is not None or e["verdict"] for e in econ), tech, norm, fund
    )
    have = {k: v for k, v in scores.items() if v is not None}
    total = (
        round(sum(have[k] * WEIGHTS[k] for k in have) / sum(WEIGHTS[k] for k in have) * 10) if have else None
    )

    missing = []
    for ok, label in (
        (bool(fund), "Fundamentals (ratios and market value)"),
        (bool(qs), "Quarterly results"),
        (bool(cls), "NSE classification"),
        (bool(peers), "Peer companies"),
        (sec_row is not None, "Sector strength (the sector map has not covered this sector)"),
        (not frame.empty, "Share price history"),
        (not bench.empty, "Market index prices"),
        (any(not s.empty for s in series.values()), "Crude oil and rupee prices"),
        (not vix.empty, "India VIX"),
    ):
        if not ok:
            missing.append(label)
    for key, v in scores.items():
        if v is None:
            missing.append(f"Score: {SCORE_LABELS[key]}")
    business = {
        "name": row["name"] or sym,
        "macro": cls.get("macro"),
        "sector": sector_name,
        "industry": cls.get("industry"),
        "basic_industry": cls.get("basic_industry"),
        "what": info["what"],
        "explainer_found": known,
        "mcap_cr": _r(mcap, 0),
        "size": _size_word(mcap),
    }
    return {
        "symbol": sym,
        "business": business,
        "results": res,
        "finances": fin,
        "valuation": val,
        "peers": peers,
        "sector": sec,
        "economy": econ,
        "technical": tech,
        "scores": scores,
        "weights": WEIGHTS,
        "total": total,
        "grade": _grade(total),
        "swot": _swot(res, fin, val, sec, tech, norm, mcap, peers),
        "missing": missing,
    }

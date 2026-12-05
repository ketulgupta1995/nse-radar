"""Walk-forward rotation over a batch of backtests (SPEC §18, N028).

Each month, rank every config on the previous `look` months and hold the top few next month.
Month m's pick only ever sees months before m. Pure functions, no database."""

from collections import defaultdict

Trades = list[dict]


def _monthly(trades: Trades) -> tuple[dict[str, float], dict[str, int]]:
    """Mean pnl_pct and trade count per exit month ("YYYY-MM")."""
    sums: dict[str, float] = defaultdict(float)
    counts: dict[str, int] = defaultdict(int)
    for t in trades:
        d, p = t.get("exit_date"), t.get("pnl_pct")
        if not d or p is None:
            continue
        sums[str(d)[:7]] += float(p)
        counts[str(d)[:7]] += 1
    return {m: sums[m] / counts[m] for m in sums}, dict(counts)


def _span(first: str, last: str) -> list[str]:
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while f"{y:04d}-{m:02d}" <= last:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _cagr(rets: list[float]) -> float | None:
    """Yearly growth (%) of chaining monthly returns (%)."""
    if not rets:
        return None
    growth = 1.0
    for r in rets:
        growth *= 1 + r / 100
    if growth <= 0:
        return -100.0
    return round((growth ** (12 / len(rets)) - 1) * 100, 2)


def rotate(results: dict[str, Trades], look: int = 6, top: int = 3, min_trades: int = 10) -> dict:
    look, top = max(1, look), max(1, top)
    per = {n: _monthly(t) for n, t in results.items()}
    seen = sorted({m for mean, _ in per.values() for m in mean})
    empty = {"months": [], "cagr_pct": None, "win_months_pct": None,
             "vs_best_single": None, "vs_average": None}  # fmt: skip
    if not seen:
        return empty
    months = _span(seen[0], seen[-1])
    if len(months) <= look:
        return empty
    mean = {n: [per[n][0].get(m, 0.0) for m in months] for n in per}
    cnt = {n: [per[n][1].get(m, 0) for m in months] for n in per}
    out: list[dict] = []
    for i in range(look, len(months)):
        scored = [
            (sum(mean[n][i - look : i]), n)
            for n in per
            if sum(cnt[n][i - look : i]) >= min_trades
        ]
        scored.sort(key=lambda s: (-s[0], s[1]))
        picked = [n for _, n in scored[:top]]
        ret = sum(mean[n][i] for n in picked) / len(picked) if picked else 0.0
        out.append({"month": months[i], "picked": picked, "ret_pct": round(ret, 3)})
    rets = [m["ret_pct"] for m in out]
    best = max(
        ((n, _cagr(mean[n][look:])) for n in per),
        key=lambda x: (x[1] if x[1] is not None else -1e9, x[0]),
    )
    avg = [sum(mean[n][i] for n in per) / len(per) for i in range(look, len(months))]
    return {
        "months": out,
        "cagr_pct": _cagr(rets),
        "win_months_pct": round(100 * sum(r > 0 for r in rets) / len(rets), 1),
        "vs_best_single": {"name": best[0], "cagr_pct": best[1]},
        "vs_average": _cagr(avg),
    }

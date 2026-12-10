"""Positions des opérateurs : position nette des money managers et son rang sur 3 ans."""
from __future__ import annotations

from datetime import date, timedelta


def net(r: dict, side: str) -> int | None:
    lo, sh = r.get(f"{side}_long"), r.get(f"{side}_short")
    return None if lo is None or sh is None else lo - sh


def percentile(values: list[float], x: float) -> float | None:
    """Part des valeurs inférieures ou égales à x, en % (rang de la dernière semaine dans l'historique)."""
    if not values:
        return None
    return round(100.0 * sum(1 for v in values if v <= x) / len(values), 1)


def summary(rows: list[dict], years: int = 3) -> dict | None:
    """Résumé d'un contrat : dernière semaine, variation, rang sur `years` ans, séries pour graphiques."""
    if not rows:
        return None
    rows = sorted(rows, key=lambda r: r["date"])
    end = date.fromisoformat(rows[-1]["date"])
    start = (end - timedelta(days=int(365.25 * years))).isoformat()
    win = [r for r in rows if r["date"] >= start]
    nets = [net(r, "mm") for r in win]
    last, prev = win[-1], (win[-2] if len(win) > 1 else None)
    mm = net(last, "mm")
    out = {
        "date": last["date"], "oi": last["oi"],
        "mm_long": last["mm_long"], "mm_short": last["mm_short"], "mm_net": mm,
        "mm_net_change": (mm - net(prev, "mm")) if prev else None,
        "mm_long_change": (last["mm_long"] - prev["mm_long"]) if prev else None,
        "mm_short_change": (last["mm_short"] - prev["mm_short"]) if prev else None,
        "mm_net_pct_oi": round(100.0 * mm / last["oi"], 1) if last["oi"] else None,
        "mm_ratio": round(last["mm_long"] / last["mm_short"], 2) if last["mm_short"] else None,
        "prod_net": net(last, "prod"), "swap_net": net(last, "swap"),
        "percentile": percentile([v for v in nets if v is not None], mm),
        "min": min(v for v in nets if v is not None), "max": max(v for v in nets if v is not None),
        "weeks": len(win), "since": win[0]["date"],
        "series": {
            "mm_net": [(r["date"], net(r, "mm")) for r in win],
            "mm_long": [(r["date"], r["mm_long"]) for r in win],
            "mm_short": [(r["date"], r["mm_short"]) for r in win],
            "prod_net": [(r["date"], net(r, "prod")) for r in win if net(r, "prod") is not None],
            "swap_net": [(r["date"], net(r, "swap")) for r in win if net(r, "swap") is not None],
        },
    }
    return out

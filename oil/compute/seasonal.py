"""Saisonnalité et fourchettes implicites.

- Saisonnalité du prix : variation moyenne du Brent par mois calendaire (moyennes mensuelles EIA).
- Saisonnalité des marges : cracks essence et diesel par mois calendaire (prix spot New York Harbor).
- Fourchettes : si la volatilité implicite du jour (OVX) s'appliquait, où le Brent aurait 68 % et
  95 % de chances de se trouver à chaque échéance (loi log-normale centrée sur le prix à terme).
"""
from __future__ import annotations

import math
from datetime import date
from statistics import median

from .series import Series

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def monthly_changes(s: Series) -> list[tuple[str, float]]:
    """Variation en % d'un mois sur l'autre (séries mensuelles AAAA-MM)."""
    return [(d1, 100 * (v1 / v0 - 1)) for (d0, v0), (d1, v1) in zip(s, s[1:]) if v0]


def by_month(s: Series, current_year: int | None = None) -> list[dict]:
    ch = monthly_changes(s)
    out = []
    for m in range(1, 13):
        vals = [v for d, v in ch if int(d[5:7]) == m and (current_year is None or int(d[:4]) < current_year)]
        cur = next((round(v, 2) for d, v in ch if int(d[5:7]) == m and current_year and int(d[:4]) == current_year), None)
        out.append({"month": m, "label": MOIS[m - 1], "n": len(vals),
                    "mean": round(sum(vals) / len(vals), 2) if vals else None,
                    "median": round(median(vals), 2) if vals else None,
                    "up_pct": round(100 * sum(1 for v in vals if v > 0) / len(vals), 0) if vals else None,
                    "current": cur})
    return out


def cracks_monthly(product_gal: Series, brent: Series) -> Series:
    b = dict(brent)
    return [(d, round(42 * v - b[d], 2)) for d, v in product_gal if d in b]


def crack_profile(crack: Series, years: int, current_year: int) -> list[dict]:
    """Par mois calendaire : moyenne, minimum, maximum sur `years` années pleines, et l'année en cours."""
    start = current_year - years
    out = []
    for m in range(1, 13):
        vals = [v for d, v in crack if int(d[5:7]) == m and start <= int(d[:4]) < current_year]
        cur = next((v for d, v in crack if int(d[5:7]) == m and int(d[:4]) == current_year), None)
        out.append({"month": m, "label": MOIS[m - 1], "mean": round(sum(vals) / len(vals), 2) if vals else None,
                    "min": min(vals) if vals else None, "max": max(vals) if vals else None, "current": cur,
                    "n": len(vals)})
    return out


def implied_ranges(points: list[dict], vol_pct: float, today: date, offsets=(1, 3, 6, 12)) -> list[dict]:
    """Fourchettes log-normales à 68 % et 95 % autour du prix à terme, pour quelques échéances."""
    if not points or not vol_pct:
        return []
    s = vol_pct / 100
    out = []
    for k in offsets:
        if k - 1 >= len(points):
            continue
        p = points[k - 1]
        end = date.fromisoformat(p.get("last_trade") or p["month"] + "-01")
        t = max((end - today).days, 1) / 365
        f, sd = p["price"], s * math.sqrt(t)
        mid = f * math.exp(-0.5 * s * s * t)
        out.append({"month": p["month"], "symbol": p.get("symbol"), "future": f, "days": (end - today).days,
                    "median": round(mid, 2),
                    "p68": [round(mid * math.exp(-sd), 2), round(mid * math.exp(sd), 2)],
                    "p95": [round(mid * math.exp(-1.96 * sd), 2), round(mid * math.exp(1.96 * sd), 2)]})
    return out

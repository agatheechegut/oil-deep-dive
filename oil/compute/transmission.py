"""Transmission entre marchés : bêtas, décalages, et répercussion du Brent sur la pompe.

- Bêta : de combien de % un marché bouge quand le Brent bouge de 1 %, sur rendements quotidiens.
- Décalages : corrélation entre le Brent du jour t et l'autre marché au jour t + k. Un pic à k > 0
  veut dire que l'autre marché réagit avec retard.
- Répercussion à la pompe : régression des variations hebdomadaires du prix hors taxes du gazole
  sur celles du Brent converti en €/L, avec quatre semaines de retard, séparément à la hausse et à
  la baisse (effet « fusée et plume » : les prix montent vite et redescendent lentement).
"""
from __future__ import annotations

from datetime import date, timedelta

from .correl import pearson, returns
from .moves import ols
from .series import Series, align


def beta(base: Series, other: Series, window: int = 250, kind: str = "log") -> dict | None:
    pairs = align(returns(base), returns(other, kind))[-window:]
    if len(pairs) < 60:
        return None
    x = [p[1][0] for p in pairs]
    y = [p[1][1] for p in pairs]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    vx = sum((a - mx) ** 2 for a in x)
    b = sum((a - mx) * (c - my) for a, c in zip(x, y)) / vx if vx else None
    r = pearson(x, y)
    return {"beta": round(b, 3) if b is not None else None, "corr": round(r, 3) if r is not None else None,
            "n": len(pairs)}


def lead_lag(base: Series, other: Series, lags=range(-3, 4), window: int = 500, kind: str = "log") -> list[dict]:
    rb = returns(base)[-window - 5:]
    ro = dict(returns(other, kind))
    od = sorted(ro)
    pos = {d: i for i, d in enumerate(od)}
    out = []
    for k in lags:
        x, y = [], []
        for d, v in rb:
            if d not in pos:
                continue
            j = pos[d] + k
            if 0 <= j < len(od):
                x.append(v)
                y.append(ro[od[j]])
        r = pearson(x, y)
        out.append({"lag": k, "corr": round(r, 3) if r is not None else None, "n": len(x)})
    return out


def weekly_brent_eur(brent_usd: Series, eurusd: Series, dates: list[str], bbl_l: float = 158.987) -> Series:
    """Brent moyen en €/L sur les 7 jours qui précèdent chaque date du bulletin (inclus)."""
    fx = dict(eurusd)
    daily = [(d, v / fx[d] / bbl_l) for d, v in brent_usd if d in fx and fx[d]]
    out = []
    for d in dates:
        lo = (date.fromisoformat(d) - timedelta(days=7)).isoformat()
        vals = [v for x, v in daily if lo < x <= d]
        if vals:
            out.append((d, round(sum(vals) / len(vals), 4)))
    return out


def pass_through(pump: Series, brent_eur: Series, lags: int = 4) -> dict | None:
    """Répercussion cumulée d'une variation de 1 c€/L du Brent sur le prix hors taxes à la pompe."""
    pairs = align(pump, brent_eur)
    if len(pairs) < lags + 30:
        return None
    dp = [(pairs[i][0], pairs[i][1][0] - pairs[i - 1][1][0]) for i in range(1, len(pairs))]
    db = [pairs[i][1][1] - pairs[i - 1][1][1] for i in range(1, len(pairs))]
    rows_s, rows_a, y = [], [], []
    for t in range(lags, len(dp)):
        lagged = [db[t - k] for k in range(lags + 1)]
        rows_s.append(lagged)
        rows_a.append([max(v, 0) for v in lagged] + [min(v, 0) for v in lagged])
        y.append(dp[t][1])
    sym, asym = ols(rows_s, y), ols(rows_a, y)
    if not sym or not asym:
        return None
    b, r2 = sym
    cum = [round(sum(b[1:k + 2]), 3) for k in range(lags + 1)]
    ba = asym[0]
    up = [round(sum(ba[1:k + 2]), 3) for k in range(lags + 1)]
    down = [round(sum(ba[lags + 2:lags + 3 + k]), 3) for k in range(lags + 1)]
    margin = [(d, round(p - bb, 4)) for d, (p, bb) in pairs]
    return {"weeks": len(y), "r2": round(r2, 3), "cumulative": cum, "up": up, "down": down,
            "margin": margin, "since": pairs[0][0]}

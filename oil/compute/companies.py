"""Vues par entreprise : ce qui fait bouger chaque modèle économique.

Un producteur gagne avec le prix du brut, un raffineur avec la marge de raffinage (crack), un
armateur avec le fret, une maison de négoce avec la volatilité et les écarts de prix. On le mesure
sur les cours de Bourse : bêta au Brent et corrélation avec les variations du crack.
"""
from __future__ import annotations

from datetime import date, timedelta

from .correl import pearson, returns
from .series import Series, align
from .transmission import beta

GROUPS = {
    "Majors intégrées": ["XOM", "CVX", "SHEL", "TTE", "BP", "EQNR"],
    "Compagnies nationales cotées": ["2222.SR", "PBR"],
    "Producteur indépendant": ["OXY"],
    "Raffineurs": ["VLO", "MPC", "PSX"],
    "Armateurs de pétroliers": ["FRO", "DHT", "STNG"],
    "Services pétroliers": ["SLB"],
}
DRIVER = {
    "Majors intégrées": "Prix du brut et du gaz, amortis par le raffinage et le négoce",
    "Compagnies nationales cotées": "Prix du brut et volumes autorisés par l'État ou l'OPEP+",
    "Producteur indépendant": "Prix du brut, presque sans amortisseur",
    "Raffineurs": "Marge de raffinage (crack), pas le niveau du brut",
    "Armateurs de pétroliers": "Taux de fret : distances, détroits, sanctions",
    "Services pétroliers": "Budgets de forage des producteurs, avec retard sur le prix",
}


def corr_with_changes(prices: Series, level: Series, window: int = 250) -> float | None:
    """Corrélation des rendements d'une action avec les variations quotidiennes d'un niveau (crack)."""
    dl = [(d1, v1 - v0) for (d0, v0), (d1, v1) in zip(level, level[1:])]
    pairs = align(returns(prices), dl)[-window:]
    if len(pairs) < 60:
        return None
    r = pearson([p[1][0] for p in pairs], [p[1][1] for p in pairs])
    return round(r, 3) if r is not None else None


def perf(prices: Series, days: int) -> float | None:
    if not prices:
        return None
    end = date.fromisoformat(prices[-1][0])
    start = (end - timedelta(days=days)).isoformat()
    base = next((v for d, v in prices if d >= start), None)
    return round(100 * (prices[-1][1] / base - 1), 1) if base else None


def rebased(prices: Series, days: int = 365, step: int = 5) -> Series:
    if not prices:
        return []
    end = date.fromisoformat(prices[-1][0])
    sub = [p for p in prices if p[0] >= (end - timedelta(days=days)).isoformat()]
    if not sub:
        return []
    b = sub[0][1]
    pts = sub[::step] + ([sub[-1]] if (len(sub) - 1) % step else [])
    return [(d, round(100 * v / b, 1)) for d, v in pts]


def build(equities: dict[str, Series], names: dict[str, str], brent: Series, crack: Series) -> dict:
    rows = []
    for group, tickers in GROUPS.items():
        for t in tickers:
            s = equities.get(t) or []
            if len(s) < 60:
                continue
            b = beta(brent, s)
            rows.append({"ticker": t, "name": names.get(t, t), "group": group, "last": s[-1][1], "date": s[-1][0],
                         "perf_1y": perf(s, 365), "perf_3m": perf(s, 91),
                         "beta_brent": b["beta"] if b else None, "corr_brent": b["corr"] if b else None,
                         "corr_crack": corr_with_changes(s, crack), "rebased": rebased(s)})
    return {"rows": rows, "groups": list(GROUPS), "drivers": DRIVER, "brent_rebased": rebased(brent),
            "brent_perf_1y": perf(brent, 365)}

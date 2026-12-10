"""Corrélations et volatilités, sur rendements quotidiens (jamais sur les niveaux de prix).

Deux séries de prix qui montent ensemble sur trois ans paraissent toujours corrélées : la
corrélation se calcule donc sur les variations quotidiennes, aux dates communes aux deux séries.
"""
from __future__ import annotations

import math

from .series import Series, align


def returns(s: Series, kind: str = "log") -> Series:
    """Rendements logarithmiques (prix) ou variations simples (niveaux : volatilité, taux)."""
    out = []
    for (d0, v0), (d1, v1) in zip(s, s[1:]):
        if kind == "log":
            if v0 and v1 and v0 > 0 and v1 > 0:
                out.append((d1, math.log(v1 / v0)))
        else:
            out.append((d1, v1 - v0))
    return out


def pearson(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def rolling(a: Series, b: Series, window: int, step: int = 5) -> Series:
    """Corrélation glissante sur `window` jours communs, relevée tous les `step` jours."""
    pairs = align(a, b)
    out = []
    for i in range(window, len(pairs) + 1, step):
        chunk = pairs[i - window:i]
        r = pearson([p[1][0] for p in chunk], [p[1][1] for p in chunk])
        if r is not None:
            out.append((chunk[-1][0], round(r, 3)))
    if pairs and len(pairs) >= window and (not out or out[-1][0] != pairs[-1][0]):
        chunk = pairs[-window:]
        r = pearson([p[1][0] for p in chunk], [p[1][1] for p in chunk])
        if r is not None:
            out.append((chunk[-1][0], round(r, 3)))
    return out


def last_corr(a: Series, b: Series, window: int) -> tuple[float | None, int]:
    pairs = align(a, b)[-window:]
    if len(pairs) < min(window, 20):
        return None, len(pairs)
    r = pearson([p[1][0] for p in pairs], [p[1][1] for p in pairs])
    return (round(r, 3) if r is not None else None), len(pairs)


def realized_vol(s: Series, window: int) -> float | None:
    """Volatilité réalisée annualisée (252 jours), en %."""
    r = [v for _, v in returns(s)][-window:]
    if len(r) < window:
        return None
    m = sum(r) / len(r)
    var = sum((x - m) ** 2 for x in r) / (len(r) - 1)
    return round(100 * math.sqrt(var * 252), 1)


def table(base: Series, others: dict[str, tuple[str, Series, str]], short: int = 60, long: int = 250) -> dict:
    """Corrélations du pétrole (base) avec chaque marché : {clé: {label, c60, c250, rolling}}."""
    rb = returns(base)
    out = {}
    for key, (label, s, kind) in others.items():
        ro = returns(s, kind)
        c_s, n_s = last_corr(rb, ro, short)
        c_l, n_l = last_corr(rb, ro, long)
        roll = rolling(rb, ro, short)
        out[key] = {"label": label, "c_short": c_s, "c_long": c_l, "n_short": n_s, "n_long": n_l,
                    "rolling": roll[-110:]}   # environ deux ans de points hebdomadaires
    return out

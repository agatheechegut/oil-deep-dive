"""Pourquoi le Brent a bougé : part expliquée par les marchés larges, part propre au pétrole.

Méthode : régression des rendements quotidiens du Brent sur ceux du dollar, des actions, du cuivre
et de l'or, estimée sur les 250 séances précédant le jour étudié (jamais sur le jour lui-même).
La « part des marchés » est ce que ces bêtas prédisent pour le jour ; le reste est propre au
pétrole (offre, stocks, géopolitique, positions). C'est une décomposition statistique, pas une
causalité : elle dit quelle part du mouvement ressemble à un mouvement de marché général.
"""
from __future__ import annotations

import math

from .correl import returns
from .series import Series


def _solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Élimination de Gauss avec pivot partiel (systèmes de petite taille)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[piv][c]) < 1e-14:
            return None
        m[c], m[piv] = m[piv], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def ols(xs: list[list[float]], y: list[float]) -> tuple[list[float], float] | None:
    """Moindres carrés avec constante : renvoie ([constante, b1, b2…], R²)."""
    n = len(y)
    if n < 10:
        return None
    rows = [[1.0] + x for x in xs]
    k = len(rows[0])
    xtx = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    xty = [sum(r[i] * yy for r, yy in zip(rows, y)) for i in range(k)]
    beta = _solve(xtx, xty)
    if beta is None:
        return None
    my = sum(y) / n
    fit = [sum(b * v for b, v in zip(beta, r)) for r in rows]
    ss_res = sum((yy - f) ** 2 for yy, f in zip(y, fit))
    ss_tot = sum((yy - my) ** 2 for yy in y)
    return beta, (1 - ss_res / ss_tot) if ss_tot else 0.0


def roll_days(levels: Series, last_trades: list[str]) -> set[str]:
    """Séances où le premier mois change d'échéance : la variation mélange deux contrats."""
    dates = [d for d, _ in levels]
    out = set()
    for lt in last_trades:
        nxt = next((d for d in dates if d > lt), None)
        if nxt:
            out.add(nxt)
    return out


def decompose(levels: Series, factors: dict[str, tuple[str, Series, str]], when: list[str],
              window: int = 250, rolls: set[str] | None = None) -> list[dict]:
    """Décompose la variation du Brent pour chaque date de `when`."""
    rolls = rolls or set()
    lv = dict(levels)
    dates = [d for d, _ in levels]
    prev = {d: dates[i - 1] for i, d in enumerate(dates) if i}
    rb = dict(returns(levels))
    fr = {k: dict(returns(s, kind)) for k, (_, s, kind) in factors.items()}
    keys = list(factors)
    common = [d for d in dates if d in rb and d not in rolls and all(d in fr[k] for k in keys)]
    out = []
    for d in when:
        if d not in prev or d not in rb:
            continue
        p0, p1 = lv[prev[d]], lv[d]
        item = {"date": d, "price": round(p1, 2), "move": round(p1 - p0, 2),
                "move_pct": round(100 * (p1 / p0 - 1), 2), "roll": d in rolls}
        hist = [x for x in common if x < d][-window:]
        fit = ols([[fr[k][x] for k in keys] for x in hist], [rb[x] for x in hist]) if len(hist) >= 60 else None
        if fit and all(d in fr[k] for k in keys):
            beta, r2 = fit
            contrib = []
            for i, k in enumerate(keys):
                f = fr[k][d]
                usd = p0 * (math.exp(beta[i + 1] * f) - 1) if factors[k][2] == "log" else p0 * beta[i + 1] * f
                fmove = 100 * (math.exp(f) - 1) if factors[k][2] == "log" else f
                contrib.append({"key": k, "label": factors[k][0], "factor_move": round(fmove, 2),
                                "beta": round(beta[i + 1], 3), "usd": round(usd, 2)})
            market = sum(c["usd"] for c in contrib)
            item.update({"market": round(market, 2), "own": round(item["move"] - market, 2),
                         "r2": round(r2, 3), "window": len(hist), "contrib": contrib})
        out.append(item)
    return out


def top_moves(levels: Series, n: int = 12, rolls: set[str] | None = None) -> list[str]:
    """Dates des plus fortes variations quotidiennes en %, hors changements d'échéance."""
    rolls = rolls or set()
    r = [(d, abs(v)) for d, v in returns(levels) if d not in rolls]
    return sorted(d for d, _ in sorted(r, key=lambda x: -x[1])[:n])


def day_change(s: Series, d: str) -> float | None:
    """Variation d'une série entre la séance précédente et `d`."""
    m = dict(s)
    if d not in m:
        return None
    before = [x for x, _ in s if x < d]
    return None if not before else round(m[d] - m[before[-1]], 4)


def sentence(item: dict, fr, signed) -> str:
    """Phrase écrite par le code, à partir des chiffres de la décomposition."""
    if item.get("roll"):
        return (f"Le Brent premier mois passe à {fr(item['price'])} $/b, mais cette séance change d'échéance : "
                f"la variation de {signed(item['move'])} $ compare deux contrats différents.")
    txt = f"Le Brent premier mois a {'pris' if item['move'] >= 0 else 'perdu'} {fr(abs(item['move']))} $ ({signed(item['move_pct'])} %), à {fr(item['price'])} $/b."
    if "market" not in item:
        return txt
    main = sorted(item["contrib"], key=lambda c: -abs(c["usd"]))[:2]
    detail = ", ".join(f"{c['label']} {signed(c['factor_move'])} %" for c in main)
    txt += (f" Les marchés larges en expliquent {signed(item['market'])} $ ({detail}) ; "
            f"le reste, {signed(item['own'])} $, est propre au pétrole.")
    if abs(item["own"]) > 2 * abs(item["market"]) and abs(item["own"]) >= 0.5:
        txt += " Le mouvement vient surtout du pétrole lui-même : offre, stocks, géopolitique ou positions."
    elif abs(item["market"]) > abs(item["own"]):
        txt += " Le pétrole a surtout suivi les autres marchés."
    return txt

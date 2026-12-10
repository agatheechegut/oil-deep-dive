"""Risk management : historique de prix alignés pour la VaR, ratio de couverture, scénarios de stress.

La VaR elle-même se calcule dans le navigateur (site/tools.js) sur le portefeuille saisi ; le code
fournit ici les variations de prix réelles et les paramètres qui en dépendent.
"""
from __future__ import annotations

from .series import Series, align


def aligned(series: dict[str, Series], days: int = 500) -> dict:
    keys = list(series)
    pairs = align(*[series[k] for k in keys])[-(days + 1):]
    return {"keys": keys, "dates": [d for d, _ in pairs], "prices": [[round(v, 4) for v in vals] for _, vals in pairs]}


def hedge_ratio(spot: Series, fut: Series, window: int = 250) -> dict | None:
    """Ratio de couverture de variance minimale : cov(ΔS, ΔF) / var(ΔF), sur variations en $/b."""
    pairs = align(spot, fut)
    ch = [(pairs[i][1][0] - pairs[i - 1][1][0], pairs[i][1][1] - pairs[i - 1][1][1]) for i in range(1, len(pairs))]
    ch = ch[-window:]
    if len(ch) < 60:
        return None
    ms = sum(a for a, _ in ch) / len(ch)
    mf = sum(b for _, b in ch) / len(ch)
    cov = sum((a - ms) * (b - mf) for a, b in ch) / (len(ch) - 1)
    vf = sum((b - mf) ** 2 for _, b in ch) / (len(ch) - 1)
    vs = sum((a - ms) ** 2 for a, _ in ch) / (len(ch) - 1)
    h = cov / vf if vf else None
    rho2 = cov * cov / (vf * vs) if vf and vs else None
    basis = [a - b for a, b in ch]
    mb = sum(basis) / len(basis)
    sd_basis = (sum((x - mb) ** 2 for x in basis) / (len(basis) - 1)) ** 0.5
    return {"ratio": round(h, 3) if h is not None else None, "effectiveness": round(rho2, 3) if rho2 is not None else None,
            "sd_spot": round(vs ** 0.5, 3), "sd_basis": round(sd_basis, 3), "n": len(ch)}

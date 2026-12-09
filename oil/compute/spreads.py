"""Spreads géographiques et marges de raffinage (cracks), en $/b.

Essence (RBOB) et diesel (ULSD) sont cotés en $/gallon : × 42 gallons par baril.
Les premiers mois NYMEX du brut et des produits n'expirent pas le même jour : les cracks
sur premiers mois sont une approximation courante, signalée sur le site.
"""
from __future__ import annotations

from .series import Series, align

GAL_PER_BBL = 42


def diff(a: Series, b: Series) -> Series:
    return [(d, round(x - y, 3)) for d, (x, y) in align(a, b)]


def cracks(wti: Series, rbob: Series, ulsd: Series) -> dict[str, Series]:
    g, d, c321 = [], [], []
    for day, (cl, rb, ho) in align(wti, rbob, ulsd):
        g.append((day, round(GAL_PER_BBL * rb - cl, 3)))
        d.append((day, round(GAL_PER_BBL * ho - cl, 3)))
        c321.append((day, round((2 * GAL_PER_BBL * rb + GAL_PER_BBL * ho - 3 * cl) / 3, 3)))
    return {"essence": g, "diesel": d, "c321": c321}

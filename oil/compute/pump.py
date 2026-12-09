"""Cascade du prix d'un litre de carburant en France, de la pompe jusqu'au brut.

On part du prix TTC observé et on retire ce que la loi fixe (TVA, accise) : ces deux lignes
sont exactes. On convertit le Brent en euros par litre. Le reste, par différence,
regroupe le raffinage, la logistique, la distribution, les biocarburants et les marges :
le site le nomme ainsi, sans prétendre le découper davantage tant que la note DGEC
n'est pas extraite.
"""
from __future__ import annotations

LITRES_PER_BBL = 158.987


def brent_eur_per_litre(brent_usd_bbl: float, eurusd: float) -> float:
    return brent_usd_bbl / eurusd / LITRES_PER_BBL


def _fr(v: float, d: int) -> str:
    return f"{v:.{d}f}".replace(".", ",")


def cascade(ttc: float, accise: float, tva: float, brent_usd_bbl: float, eurusd: float) -> dict:
    ht = ttc / (1 + tva)
    tva_eur = ttc - ht
    hors_accise = ht - accise
    brut = brent_eur_per_litre(brent_usd_bbl, eurusd)
    aval = hors_accise - brut
    steps = [
        {"key": "brut", "label": "Pétrole brut (Brent converti en euros)", "eur_l": brut,
         "formula": f"{_fr(brent_usd_bbl, 2)} $/b ÷ {_fr(eurusd, 4)} ÷ {_fr(LITRES_PER_BBL, 3)} L"},
        {"key": "aval", "label": "Raffinage, logistique, distribution, biocarburants et marges", "eur_l": aval,
         "formula": "par différence"},
        {"key": "accise", "label": "Accise sur les produits énergétiques", "eur_l": accise,
         "formula": "tarif légal"},
        {"key": "tva", "label": f"TVA à {tva * 100:.0f} % (aussi sur l'accise)", "eur_l": tva_eur,
         "formula": f"{_fr(ttc, 3)} − {_fr(ttc, 3)} ÷ {_fr(1 + tva, 2)}"},
    ]
    for s in steps:
        s["eur_l"] = round(s["eur_l"], 4)
        s["share_pct"] = round(100 * s["eur_l"] / ttc, 1)
    return {"ttc": round(ttc, 4), "steps": steps,
            "taxes_pct": round(100 * (accise + tva_eur) / ttc, 1)}

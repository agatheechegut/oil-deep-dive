"""Référentiel statique : qualités de brut et contrats. Valeurs indicatives, sourcées dans le README."""
from __future__ import annotations

import csv

from .paths import REFERENCE


def _read(name: str) -> list[dict]:
    with open(REFERENCE / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def grades() -> list[dict]:
    rows = _read("grades.csv")
    for r in rows:
        r["api"], r["sulfur_pct"] = float(r["api"]), float(r["sulfur_pct"])
    return rows


def exchanges() -> list[dict]:
    return _read("exchanges.csv")


CHOKEPOINTS_SOURCE = {
    "label": "EIA, Short-Term Energy Outlook, supplément Global Energy Security (tables 2 et 4)",
    "url": "https://www.eia.gov/outlooks/steo/report/energysecurity/article.php",
    "published": "2026-11-16",
    "note": "Volumes de pétrole brut et de produits, d'après le suivi des pétroliers de Vortexa. "
            "Les signaux AIS dans le détroit d'Ormuz sont peu fiables depuis fin février 2026 : "
            "l'EIA révise souvent ces chiffres.",
    "share_note": "En 2024, environ 20 Mb/j, soit à peu près 20 % de la consommation mondiale de liquides, "
                  "passaient par Ormuz ; 84 % du brut et des condensats qui y transitaient allaient vers l'Asie.",
    "share_url": "https://www.eia.gov/todayinenergy/detail.php?id=65504",
    "spare_note": "L'EIA estime à environ 2,6 Mb/j la capacité inutilisée des oléoducs saoudien et émirien "
                  "qui pourrait contourner le détroit en cas de perturbation.",
}


def chokepoints() -> dict:
    rows = _read("chokepoints.csv")
    quarters = [k for k in rows[0] if k[:1].isdigit()] if rows else []
    for r in rows:
        r["values"] = [[q, float(r.pop(q))] for q in quarters]
        r["keywords"] = [k for k in (r.get("keywords") or "").split("|") if k]
    bypass = _read("bypass.csv")
    for b in bypass:
        b["capacity_mbd"] = float(b["capacity_mbd"])
    return {"quarters": quarters, "rows": rows, "bypass": bypass, "source": CHOKEPOINTS_SOURCE}

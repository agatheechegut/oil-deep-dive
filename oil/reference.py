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

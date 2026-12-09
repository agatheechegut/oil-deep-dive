"""Stocks hebdomadaires face à leur bande saisonnière sur 5 ans.

Convention EIA : la moyenne sur 5 ans d'une semaine compare la même semaine des cinq
années précédentes. Les données EIA sont en milliers de barils ; le site affiche des
millions de barils.
"""
from __future__ import annotations

from datetime import date
from statistics import mean

from .series import Series


def iso_week(d: str) -> int:
    return min(date.fromisoformat(d).isocalendar()[1], 52)   # la semaine 53 rejoint la 52


def to_mb(s: Series) -> Series:
    return [(d, round(v / 1000, 3)) for d, v in s]


def seasonal(s: Series, years_back: int = 5) -> dict:
    """Bande min/max/moyenne par semaine sur les `years_back` années précédant la dernière,
    la courbe de l'année en cours et celle de l'année précédente."""
    if not s:
        return {}
    y_last = int(s[-1][0][:4])
    by_week: dict[int, list[float]] = {}
    for d, v in s:
        y = int(d[:4])
        if y_last - years_back <= y < y_last:
            by_week.setdefault(iso_week(d), []).append(v)
    band = [{"week": w, "min": round(min(v), 3), "max": round(max(v), 3), "avg": round(mean(v), 3), "n": len(v)}
            for w, v in sorted(by_week.items())]
    cur = [{"week": iso_week(d), "date": d, "value": v} for d, v in s if int(d[:4]) == y_last]
    prev = [{"week": iso_week(d), "date": d, "value": v} for d, v in s if int(d[:4]) == y_last - 1]
    return {"year": y_last, "years_back": years_back, "band": band, "current": cur, "previous": prev}


def latest(s: Series, years_back: int = 5) -> dict | None:
    if len(s) < 2:
        return None
    d, v = s[-1]
    w = iso_week(d)
    y = int(d[:4])
    same_week = [val for dd, val in s if iso_week(dd) == w and y - years_back <= int(dd[:4]) < y]
    out = {"date": d, "value": v, "change_week": round(v - s[-2][1], 3)}
    if len(same_week) >= 3:
        avg = mean(same_week)
        out.update({"avg5": round(avg, 3), "min5": round(min(same_week), 3), "max5": round(max(same_week), 3),
                    "dev": round(v - avg, 3), "dev_pct": round(100 * (v - avg) / avg, 2), "n5": len(same_week)})
    return out

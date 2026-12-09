"""Outils communs sur les séries [(date ISO, valeur)]."""
from __future__ import annotations

from datetime import date, timedelta

Series = list[tuple[str, float]]


def last(s: Series) -> tuple[str, float] | None:
    return s[-1] if s else None


def value_on_or_before(s: Series, d: str) -> tuple[str, float] | None:
    best = None
    for p, v in s:
        if p <= d:
            best = (p, v)
        else:
            break
    return best


def change_over(s: Series, days: int) -> float | None:
    """Variation entre la dernière valeur et la valeur d'il y a `days` jours calendaires."""
    if not s:
        return None
    d_last = date.fromisoformat(s[-1][0])
    prev = value_on_or_before(s, (d_last - timedelta(days=days)).isoformat())
    return None if prev is None else round(s[-1][1] - prev[1], 4)


def align(*series: Series) -> list[tuple[str, tuple[float, ...]]]:
    """Dates communes à toutes les séries."""
    maps = [dict(s) for s in series]
    common = sorted(set.intersection(*(set(m) for m in maps))) if maps else []
    return [(d, tuple(m[d] for m in maps)) for d in common]


def since(s: Series, start: str) -> Series:
    return [(d, v) for d, v in s if d >= start]

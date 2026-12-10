"""Rejeux de crises : séries quotidiennes et hebdomadaires sur une fenêtre, et chronologie sourcée."""
from __future__ import annotations

import csv
import math

from ..paths import REFERENCE
from .series import Series

WINDOWS = {
    "hormuz_2026": {"title": "Mars 2026 : la fermeture d'Ormuz", "start": "2026-02-02", "end": "2026-06-30",
                    "lesson": "Un choc d'offre physique : le baril disponible tout de suite s'arrache, la courbe "
                              "passe en forte backwardation, la volatilité explose, puis les réserves d'urgence et "
                              "la diplomatie font retomber le prix."},
    "wti_2020": {"title": "Avril 2020 : le WTI sous zéro", "start": "2020-02-03", "end": "2020-06-30",
                 "lesson": "Un choc de demande et un problème de stockage : la courbe passe en contango extrême, "
                           "Cushing se remplit, et le contrat qui expire ne trouve plus d'acheteur capable de "
                           "prendre livraison."},
}


def events(replay_id: str) -> list[dict]:
    with open(REFERENCE / "replay_events.csv", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["replay"] == replay_id]


def window(s: Series, start: str, end: str) -> Series:
    return [(d, v) for d, v in s if start <= d[:10] <= end]


def stats(s: Series) -> dict | None:
    if len(s) < 2:
        return None
    hi = max(s, key=lambda p: p[1])
    lo = min(s, key=lambda p: p[1])
    moves = [(d1, v1 - v0, (v1 / v0 - 1) * 100 if v0 > 0 else None) for (d0, v0), (d1, v1) in zip(s, s[1:])]
    up = max(moves, key=lambda m: m[1])
    dn = min(moves, key=lambda m: m[1])
    return {"first": list(s[0]), "last": list(s[-1]), "high": list(hi), "low": list(lo), "biggest_up": [up[0], round(up[1], 2)],
            "biggest_down": [dn[0], round(dn[1], 2)]}


def build(replay_id: str, daily: dict[str, tuple[str, Series]], weekly: dict[str, tuple[str, Series]]) -> dict:
    w = WINDOWS[replay_id]
    d = {k: {"label": lab, "data": window(s, w["start"], w["end"])} for k, (lab, s) in daily.items()}
    wk = {k: {"label": lab, "data": window(s, w["start"], w["end"])} for k, (lab, s) in weekly.items()}
    return {"id": replay_id, **w, "daily": {k: v for k, v in d.items() if v["data"]},
            "weekly": {k: v for k, v in wk.items() if v["data"]},
            "stats": {k: stats(v["data"]) for k, v in d.items() if len(v["data"]) > 1},
            "events": events(replay_id)}


def pct_move(s: Series, day: str) -> float | None:
    m = dict(s)
    before = [x for x, _ in s if x < day]
    if day not in m or not before or m[before[-1]] <= 0 or m[day] <= 0:
        return None
    return round(100 * (m[day] / m[before[-1]] - 1), 2)


def log_move(s: Series, day: str) -> float | None:
    p = pct_move(s, day)
    return None if p is None else math.log(1 + p / 100)

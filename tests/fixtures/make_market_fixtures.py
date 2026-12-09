"""Génère les données de TEST (fictives) du mode hors ligne, au format exact des sources.

Elles servent aux tests et à l'aperçu du site sans réseau. Le site affiche un bandeau
« données de test fictives » dès que le mode hors ligne est utilisé.

    python tests/fixtures/make_market_fixtures.py
"""
from __future__ import annotations

import csv
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent / "market"
TODAY = date(2026, 12, 9)
rng = random.Random(42)


def business_days(start: date, end: date):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def walk(n, start, vol, drift=0.0, floor=1.0, mean=None, pull=0.0):
    """Marche aléatoire, ramenée vers `mean` si demandé (données de test plausibles)."""
    x, out = start, []
    for _ in range(n):
        x = x * math.exp(drift + vol * rng.gauss(0, 1))
        if mean is not None:
            x += pull * (mean - x)
        x = max(floor, x)
        out.append(x)
    return out


def eia(rows, units):
    return {"response": {"total": len(rows), "dateFormat": "YYYY-MM-DD", "data": [
        {"period": p, "series": s, "value": v, "units": units} for p, s, v in rows]},
        "apiVersion": "2.1.x (données de test)"}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    days = list(business_days(TODAY - timedelta(days=3 * 365), TODAY - timedelta(days=2)))
    brent = walk(len(days), 74.0, 0.016, mean=82.0, pull=0.02)
    gap = walk(len(days), 4.5, 0.03, floor=2.0, mean=4.5, pull=0.05)
    wti = [b - g for b, g in zip(brent, gap)]
    rows = []
    for i, (d, b, w) in enumerate(zip(days, brent, wti)):
        rows.append((d.isoformat(), "RBRTE", round(b, 2) if i % 97 else str(round(b, 2))))
        rows.append((d.isoformat(), "RWTC", round(w, 2) if i != 5 else None))
    (OUT / "eia_spot.json").write_text(json.dumps(eia(rows, "$/BBL")), encoding="utf-8")

    fut = []
    for d, w in zip(days, wti):
        for k in range(1, 5):
            fut.append((d.isoformat(), f"RCLC{k}", round(w - 0.6 * (k - 1), 2)))
    (OUT / "eia_futures.json").write_text(json.dumps(eia(fut, "$/BBL")), encoding="utf-8")

    weeks, d = [], TODAY - timedelta(days=7 * 365)
    d -= timedelta(days=(d.weekday() - 4) % 7)
    while d <= TODAY - timedelta(days=5):
        weeks.append(d)
        d += timedelta(days=7)
    def seasonal(base, amp, noise, phase=0.0, trend=0.0):
        return [base + trend * i + amp * math.sin(2 * math.pi * (w.timetuple().tm_yday / 365.25 + phase)) + rng.gauss(0, noise)
                for i, w in enumerate(weeks)]
    series = {"WCESTUS1": seasonal(440000, 18000, 3500, 0.1), "W_EPC0_SAX_YCUOK_MBBL": seasonal(32000, 6000, 1200, 0.3),
              "WCSSTUS1": seasonal(560000, 0, 500, 0, -800), "WGTSTUS1": seasonal(228000, 12000, 2500, 0.05),
              "WDISTUS1": seasonal(122000, 9000, 2200, 0.6)}
    rows = [(w.isoformat(), s, round(v)) for s, vals in series.items() for w, v in zip(weeks, vals)]
    (OUT / "eia_stocks.json").write_text(json.dumps(eia(rows, "MBBL")), encoding="utf-8")
    util = seasonal(89.0, 3.0, 1.2, 0.2)
    (OUT / "eia_utilisation.json").write_text(json.dumps(eia(
        [(w.isoformat(), "WPULEUS3", round(min(v, 96.5), 1)) for w, v in zip(weeks, util)], "PERCENT")), encoding="utf-8")
    prod = [12000 + 2100 * i / len(weeks) + rng.gauss(0, 60) for i in range(len(weeks))]
    (OUT / "eia_production.json").write_text(json.dumps(eia(
        [(w.isoformat(), "WCRFPUS2", round(v)) for w, v in zip(weeks, prod)], "MBBL/D")), encoding="utf-8")

    fx = walk(len(days), 1.09, 0.004, floor=0.9)
    ng = walk(len(days), 3.0, 0.03, floor=1.5)
    with open(OUT / "yahoo_front.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["date", "CL=F", "BZ=F", "RB=F", "HO=F", "NG=F", "EURUSD=X"])
        for i, d in enumerate(days):
            b, w = brent[i], wti[i]
            rb = (w + 22 + 8 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365.25 - 1.2) + rng.gauss(0, 1.5)) / 42
            ho = (w + 32 + 6 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365.25 + 1.5) + rng.gauss(0, 1.5)) / 42
            wr.writerow([d.isoformat(), round(w, 2), round(b + 0.3, 2), round(rb, 4), round(ho, 4), round(ng[i], 3), round(fx[i], 4)])

    codes = "FGHJKMNQUVXZ"
    with open(OUT / "yahoo_curves.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["symbol", "date", "close"])
        for root, first, m1, slope in (("CL", (2027, 1), wti[-1], -0.55), ("BZ", (2027, 2), brent[-1] + 0.3, -0.48)):
            y, m = first
            for k in range(26):
                px = m1 + slope * k + 0.012 * k * k
                if not (root == "CL" and k == 17):          # une échéance absente : elle doit être sautée
                    wr.writerow([f"{root}{codes[m - 1]}{y % 100:02d}.NYM", (TODAY - timedelta(days=1)).isoformat(), round(px, 2)])
                m += 1
                if m == 13:
                    y, m = y + 1, 1

    (OUT / "carburants.json").write_text(json.dumps({"total_count": 1, "results": [
        {"gazole": 1.792, "n_gazole": 9104, "e10": 1.758, "n_e10": 7512, "sp95": 1.811, "n_sp95": 4321,
         "sp98": 1.869, "n_sp98": 8020}]}), encoding="utf-8")
    (OUT / "meta.json").write_text(json.dumps({"today": TODAY.isoformat(),
                                               "note": "Données de test fictives, générées par make_market_fixtures.py"}),
                                   encoding="utf-8")
    print("fixtures écrites dans", OUT)


if __name__ == "__main__":
    main()

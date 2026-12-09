"""Forme de la courbe à terme et spreads calendaires."""
from __future__ import annotations

import csv
from pathlib import Path

FLAT = 0.05   # $/b : en deçà, la courbe est dite plate


def metrics(points: list[dict]) -> dict:
    """M1, M2, M6, M12 et les écarts. Les échéances manquantes restent nulles."""
    px = [p["price"] for p in points]

    def at(i):
        return px[i] if len(px) > i else None

    m1, m2, m6, m12 = at(0), at(1), at(5), at(11)
    sub = lambda a, b: round(a - b, 2) if a is not None and b is not None else None
    m1_m6 = sub(m1, m6)
    if m1_m6 is None:
        shape = None
    elif m1_m6 > FLAT:
        shape = "backwardation"
    elif m1_m6 < -FLAT:
        shape = "contango"
    else:
        shape = "plate"
    return {"m1": m1, "m2": m2, "m6": m6, "m12": m12, "m1_m2": sub(m1, m2), "m1_m6": m1_m6,
            "m1_m12": sub(m1, m12), "shape": shape,
            "m1_symbol": points[0]["symbol"] if points else None,
            "date": points[0]["date"] if points else None}


FIELDS = ["date", "curve", "m1_symbol", "m1", "m2", "m6", "m12", "m1_m2", "m1_m6", "m1_m12"]


def append_snapshot(path: Path, curve: str, m: dict) -> None:
    """Garde une ligne par jour et par courbe : l'historique des spreads se construit run après run."""
    if not m.get("date") or m.get("m1") is None:
        return
    rows = []
    if path.exists():
        with open(path, encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if not (r["date"] == m["date"] and r["curve"] == curve)]
    rows.append({k: (curve if k == "curve" else m.get(k)) for k in FIELDS})
    rows.sort(key=lambda r: (r["date"], r["curve"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def snapshot_history(path: Path, curve: str) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        out = []
        for r in csv.DictReader(f):
            if r["curve"] != curve:
                continue
            out.append({k: (float(r[k]) if r[k] not in ("", "None") and k not in ("date", "curve", "m1_symbol") else r[k] or None)
                        for k in FIELDS})
        return out

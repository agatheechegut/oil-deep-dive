"""Connecteur EIA, API v2 (gratuit, clé EIA_API_KEY).

Format d'une réponse : {"response": {"total": N, "data": [{"period": "2026-12-04",
"series": "RBRTE", "value": 92.1, "units": "$/BBL", ...}]}}. La valeur arrive parfois en
texte, parfois nulle : elle est convertie, ou la ligne est ignorée.
"""
from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path

from .base import Fetched, SourceStatus

PAGE = 5000


def _params(ds: dict, start: str, offset: int, api_key: str) -> list[tuple[str, str]]:
    p = [("api_key", api_key), ("frequency", ds["frequency"]), ("data[0]", "value"),
         ("start", start), ("sort[0][column]", "period"), ("sort[0][direction]", "asc"),
         ("offset", str(offset)), ("length", str(PAGE))]
    p += [("facets[series][]", s) for s in ds["series"]]
    return p


def parse(payloads: list[dict], wanted: list[str]) -> dict[str, list[tuple[str, float]]]:
    out: dict[str, dict[str, float]] = {s: {} for s in wanted}
    for pl in payloads:
        for row in pl.get("response", {}).get("data", []):
            sid, period, val = row.get("series"), row.get("period"), row.get("value")
            if sid not in out or period is None or val in (None, "", "NA"):
                continue
            try:
                out[sid][str(period)] = float(val)
            except (TypeError, ValueError):
                continue
    return {s: sorted(v.items()) for s, v in out.items()}


def fetch_dataset(name: str, ds: dict, cfg: dict, offline_dir: Path | None = None,
                  client=None, today: date | None = None) -> Fetched:
    labels = ds["series"]
    st = SourceStatus(id=f"eia:{name}", label=f"EIA, {name} ({', '.join(labels)})",
                      url=f"{cfg['eia']['page_url']}", status="test" if offline_dir else "ok")
    wanted = list(labels)
    try:
        if offline_dir is not None:
            payloads = [json.loads((offline_dir / f"eia_{name}.json").read_text(encoding="utf-8"))]
        else:
            key = os.environ.get("EIA_API_KEY")
            if not key:
                return Fetched(st.fail("EIA_API_KEY absent : ajoute la clé gratuite dans les secrets GitHub"), {})
            import httpx
            client = client or httpx.Client(timeout=60)
            start_d = (today or date.today()) - timedelta(days=int(365.25 * ds.get("years", 3)))
            start = start_d.isoformat() if ds["frequency"] != "monthly" else start_d.strftime("%Y-%m")
            url = f"{cfg['eia']['base_url']}/{ds['route']}/data/"
            payloads, offset = [], 0
            while True:
                r = client.get(url, params=_params(ds, start, offset, key))
                r.raise_for_status()
                pl = r.json()
                payloads.append(pl)
                total = int(pl.get("response", {}).get("total", 0) or 0)
                offset += PAGE
                if offset >= total:
                    break
        series = parse(payloads, wanted)
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    missing = [s for s, v in series.items() if not v]
    lasts = [v[-1][0] for v in series.values() if v]
    st.last_period = max(lasts) if lasts else None
    stale = [s for s, v in series.items() if v and _is_stale(v[-1][0], ds["frequency"], today)]
    if missing and len(missing) == len(series):
        st.fail(f"aucune donnée pour {', '.join(missing)} (identifiants à vérifier avec oil.smoke)")
    elif missing or stale:
        notes = ([f"séries vides : {', '.join(missing)}"] if missing else []) + \
                ([f"séries plus mises à jour : {', '.join(stale)}"] if stale else [])
        st.status, st.detail = "partiel", " ; ".join(notes)
    return Fetched(st, series)


MAX_AGE_DAYS = {"daily": 10, "weekly": 21, "monthly": 70}


def _is_stale(period: str, frequency: str, today: date | None) -> bool:
    """Une série dont la dernière valeur est trop ancienne a probablement été arrêtée."""
    try:
        last = date.fromisoformat(period[:10] if len(period) >= 10 else period + "-01")
    except ValueError:
        return False
    return ((today or date.today()) - last).days > MAX_AGE_DAYS.get(frequency, 70)


def list_series(route: str, cfg: dict, client=None) -> list[tuple[str, str]]:
    """Identifiants disponibles sur une route (pour corriger la configuration)."""
    import httpx
    client = client or httpx.Client(timeout=60)
    r = client.get(f"{cfg['eia']['base_url']}/{route}/facet/series",
                   params={"api_key": os.environ.get("EIA_API_KEY", "")})
    r.raise_for_status()
    return [(f.get("id"), f.get("name", "")) for f in r.json().get("response", {}).get("facets", [])]

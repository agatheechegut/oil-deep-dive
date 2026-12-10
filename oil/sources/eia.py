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
    facet = ds.get("facet", "series")
    p += [(f"facets[{facet}][]", s) for s in ds["series"]]
    return p


def parse(payloads: list[dict], wanted: list[str], facet: str = "series") -> dict[str, list[tuple[str, float]]]:
    out: dict[str, dict[str, float]] = {s: {} for s in wanted}
    for pl in payloads:
        for row in pl.get("response", {}).get("data", []):
            sid, period, val = row.get(facet), row.get("period"), row.get("value")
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
    st = SourceStatus(id=f"eia:{name}", label=ds.get("label") or f"EIA, {name} ({', '.join(labels)})",
                      url=ds.get("page_url") or cfg["eia"]["page_url"], status="test" if offline_dir else "ok")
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
            start = str(ds.get("start") or start)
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
        series = parse(payloads, wanted, ds.get("facet", "series"))
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    missing = [s for s, v in series.items() if not v]
    lasts = [v[-1][0] for v in series.values() if v]
    if ds.get("forecast"):   # les prévisions dépassent aujourd'hui : on affiche le dernier mois écoulé
        cur = (today or date.today()).isoformat()[:7]
        lasts = [max((p for p, _ in v if p[:7] < cur), default=None) for v in series.values() if v]
        lasts = [p for p in lasts if p]
    st.last_period = max(lasts) if lasts else None
    max_age = ds.get("max_age_days")
    stale = [] if ds.get("historical") else \
        [s for s, v in series.items() if v and _is_stale(v[-1][0], ds["frequency"], today, max_age)]
    if missing and len(missing) == len(series):
        st.fail(f"aucune donnée pour {', '.join(missing)} (identifiants à vérifier avec oil.smoke)")
    elif missing or stale:
        notes = ([f"séries vides : {', '.join(missing)}"] if missing else []) + \
                ([f"séries plus mises à jour : {', '.join(stale)}"] if stale else [])
        st.status, st.detail = "partiel", " ; ".join(notes)
    return Fetched(st, series)


MAX_AGE_DAYS = {"daily": 10, "weekly": 21, "monthly": 70}


def _is_stale(period: str, frequency: str, today: date | None, max_age: int | None = None) -> bool:
    """Une série dont la dernière valeur est trop ancienne a probablement été arrêtée."""
    try:
        last = date.fromisoformat(period[:10] if len(period) >= 10 else period + "-01")
    except ValueError:
        return False
    return ((today or date.today()) - last).days > (max_age or MAX_AGE_DAYS.get(frequency, 70))


def list_series(route: str, cfg: dict, client=None, facet: str | None = None) -> list[tuple[str, str]]:
    """Identifiants disponibles sur une route (pour corriger la configuration)."""
    import httpx
    client = client or httpx.Client(timeout=60)
    facet = facet or ("seriesId" if route.strip("/") == "steo" else "series")
    r = client.get(f"{cfg['eia']['base_url']}/{route}/facet/{facet}",
                   params={"api_key": os.environ.get("EIA_API_KEY", "")})
    r.raise_for_status()
    return [(f.get("id"), f.get("name", "")) for f in r.json().get("response", {}).get("facets", [])]


def parse_imports(payloads: list[dict]) -> list[dict]:
    """Importations américaines de brut : une ligne par mois, pays d'origine et qualité (milliers de barils)."""
    out = []
    for pl in payloads:
        for row in pl.get("response", {}).get("data", []):
            try:
                q = float(row.get("quantity"))
            except (TypeError, ValueError):
                continue
            if row.get("originType") != "CTY" or not row.get("period"):
                continue
            out.append({"period": str(row["period"])[:7], "origin": row.get("originName") or row.get("originId"),
                        "origin_id": row.get("originId"), "grade": row.get("gradeName") or row.get("gradeId"),
                        "kbbl": q})
    return out


def fetch_imports(cfg: dict, offline_dir: Path | None = None, client=None, today: date | None = None) -> Fetched:
    c = cfg["imports_us"]
    st = SourceStatus(id="eia:imports", label="EIA, importations américaines de brut par pays d'origine",
                      url=c["page_url"], status="test" if offline_dir else "ok")
    try:
        if offline_dir is not None:
            payloads = [json.loads((offline_dir / "eia_imports.json").read_text(encoding="utf-8"))]
        else:
            key = os.environ.get("EIA_API_KEY")
            if not key:
                return Fetched(st.fail("EIA_API_KEY absent"), [])
            import httpx
            client = client or httpx.Client(timeout=60)
            start = ((today or date.today()) - timedelta(days=int(30.5 * int(c.get("months", 24))))).strftime("%Y-%m")
            url = f"{cfg['eia']['base_url']}/{c['route']}/data/"
            payloads, offset = [], 0
            while True:
                params = [("api_key", key), ("frequency", "monthly"), ("data[0]", "quantity"), ("start", start),
                          ("facets[originType][]", "CTY"), ("facets[destinationType][]", "US"),
                          ("sort[0][column]", "period"), ("sort[0][direction]", "asc"),
                          ("offset", str(offset)), ("length", str(PAGE))]
                r = client.get(url, params=params)
                r.raise_for_status()
                pl = r.json()
                payloads.append(pl)
                offset += PAGE
                if offset >= int(pl.get("response", {}).get("total", 0) or 0):
                    break
        rows = parse_imports(payloads)
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), [])
    if not rows:
        st.fail("aucune ligne d'importation reçue")
    else:
        st.last_period = max(r["period"] for r in rows)
    return Fetched(st, rows)

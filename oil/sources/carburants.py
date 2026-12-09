"""Prix moyens à la pompe en France, à partir du flux officiel des stations (mis à jour
toutes les 10 minutes, Licence ouverte 2.0). L'API Opendatasoft calcule elle-même les
moyennes : une seule requête, aucune station téléchargée.
"""
from __future__ import annotations

import json
from pathlib import Path

from .base import Fetched, SourceStatus, now_iso


def _query(fields: dict[str, str]) -> dict[str, str]:
    sel = ", ".join(f"avg({col}) as {k}, count({col}) as n_{k}" for k, col in fields.items())
    return {"select": sel, "limit": "1"}


def parse(payload: dict, fields: dict[str, str]) -> dict[str, dict]:
    row = (payload.get("results") or [{}])[0]
    out = {}
    for k in fields:
        v, n = row.get(k), row.get(f"n_{k}")
        if v is None:
            continue
        v = float(v)
        if v > 10:          # ancien format en millièmes d'euro
            v = v / 1000
        out[k] = {"eur_l": round(v, 4), "stations": int(n or 0)}
    return out


def fetch(cfg: dict, offline_dir: Path | None = None, client=None) -> Fetched:
    c = cfg["carburants"]
    st = SourceStatus(id="carburants", label="Prix des carburants en France, flux instantané (data.gouv.fr)",
                      url=c["page_url"], status="test" if offline_dir else "ok")
    try:
        if offline_dir is not None:
            payload = json.loads((offline_dir / "carburants.json").read_text(encoding="utf-8"))
        else:
            import httpx
            client = client or httpx.Client(timeout=60, follow_redirects=True)
            r = client.get(c["api_url"], params=_query(c["fields"]))
            r.raise_for_status()
            payload = r.json()
        prices = parse(payload, c["fields"])
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    if not prices:
        st.fail("aucune moyenne renvoyée")
    st.last_period = now_iso()[:10]
    return Fetched(st, prices)

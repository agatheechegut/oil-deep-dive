"""Positions des opérateurs (Commitments of Traders), rapport désagrégé « futures seulement ».

- CFTC (WTI, RBOB, ULSD du NYMEX) : API Socrata publique, sans clé. Les champs arrivent en texte.
- ICE Futures Europe (Brent, gasoil) : un CSV par année, mêmes colonnes que la CFTC.

Les deux sont ramenés au même format : une ligne par mardi de référence, avec les positions
longues et courtes des quatre catégories (producteurs, swap dealers, money managers, autres).
"""
from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime
from pathlib import Path

from .base import Fetched, SourceStatus

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

# Nom de colonne normalisé → clé courte. La CFTC écrit « swap__positions_short_all »,
# l'ICE « Swap_Positions_Short_All » : la normalisation absorbe ces écarts.
FIELDS = {
    "open_interest": "oi",
    "prod_merc_positions_long": "prod_long", "prod_merc_positions_short": "prod_short",
    "swap_positions_long": "swap_long", "swap_positions_short": "swap_short",
    "m_money_positions_long": "mm_long", "m_money_positions_short": "mm_short",
    "m_money_positions_spread": "mm_spread",
    "other_rept_positions_long": "other_long", "other_rept_positions_short": "other_short",
}


def _norm(key: str) -> str:
    k = key.strip().lower()
    while "__" in k:
        k = k.replace("__", "_")
    return k[:-4] if k.endswith("_all") else k


def _date(v: str) -> str | None:
    v = (v or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(v[:23] if "T" in v else v, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def normalize(row: dict, date_keys: tuple[str, ...]) -> dict | None:
    """Une ligne brute (CFTC ou ICE) → {date, oi, mm_long, ...}, ou None si incomplète."""
    low = {_norm(k): v for k, v in row.items() if k}
    d = next((_date(row[k]) for k in date_keys if row.get(k)), None)
    if not d:
        return None
    out = {"date": d}
    for src, dst in FIELDS.items():
        v = low.get(src)
        try:
            out[dst] = int(float(str(v).replace(",", ""))) if v not in (None, "", ".") else None
        except ValueError:
            out[dst] = None
    if out.get("mm_long") is None or out.get("mm_short") is None or not out.get("oi"):
        return None
    return out


def _dedupe(rows: list[dict]) -> list[dict]:
    by = {r["date"]: r for r in rows}
    return [by[d] for d in sorted(by)]


def fetch_cftc(cfg: dict, today: date, offline_dir: Path | None = None, client=None) -> Fetched:
    c = cfg["cot"]["cftc"]
    st = SourceStatus(id="cftc:cot", label="CFTC, Commitments of Traders désagrégé (NYMEX)", url=c["page_url"],
                      status="test" if offline_dir else "ok")
    codes = {v["code"]: k for k, v in c["contracts"].items()}
    try:
        if offline_dir is not None:
            raw = json.loads((offline_dir / "cftc_cot.json").read_text(encoding="utf-8"))
        else:
            import httpx
            client = client or httpx.Client(timeout=60, headers={"User-Agent": UA})
            start = date(today.year - int(cfg["cot"].get("years", 3)) - 1, today.month, 1).isoformat()
            where = (f"cftc_contract_market_code in({','.join(repr(k) for k in codes)}) "
                     f"AND report_date_as_yyyy_mm_dd >= '{start}T00:00:00'")
            r = client.get(c["url"], params={"$where": where, "$order": "report_date_as_yyyy_mm_dd ASC",
                                             "$limit": "20000"})
            r.raise_for_status()
            raw = r.json()
        out: dict[str, list[dict]] = {k: [] for k in c["contracts"]}
        for row in raw:
            key = codes.get(str(row.get("cftc_contract_market_code", "")).strip())
            n = normalize(row, ("report_date_as_yyyy_mm_dd",)) if key else None
            if n:
                out[key].append(n)
        out = {k: _dedupe(v) for k, v in out.items()}
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    return Fetched(_finish(st, out, today), out)


def parse_ice_csv(text: str, names: dict[str, str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {k: [] for k in names}
    by_name = {v.strip().lower(): k for k, v in names.items()}
    text = text.lstrip("\ufeff")
    if text.startswith("\u00ef\u00bb\u00bf"):       # BOM décodé en latin-1
        text = text[3:]
    for row in csv.DictReader(io.StringIO(text)):
        key = by_name.get((row.get("Market_and_Exchange_Names") or "").strip().lower())
        n = normalize(row, ("As_of_Date_Form_MM/DD/YYYY",)) if key else None
        if n:
            out[key].append(n)
    return out


def _get_csv(client, url: str, tries: int = 3, pause: float = 4.0) -> tuple[str | None, str]:
    """Le serveur de l'ICE renvoie parfois une page HTML (protection anti-robots) au lieu du CSV :
    on la reconnaît à l'en-tête attendu et on réessaie, avec une pause."""
    import time
    why = ""
    for i in range(tries):
        try:
            r = client.get(url)
            # Certains fichiers commencent par un BOM UTF-8 (2023, 2026) : décodés en utf-8-sig,
            # sinon la première colonne s'appelle « \ufeffMarket_and_Exchange_Names » et rien n'est lu.
            text = r.content.decode("utf-8-sig", errors="replace") if hasattr(r, "content") else r.text
            if r.status_code == 200 and text.lstrip("\ufeff").startswith("Market_and_Exchange_Names"):
                return text, ""
            why = f"HTTP {r.status_code}, {r.headers.get('content-type', '?').split(';')[0]}"
        except Exception as e:
            why = type(e).__name__
        if i < tries - 1:
            time.sleep(pause * (i + 1))
    return None, why


def fetch_ice(cfg: dict, today: date, offline_dir: Path | None = None, client=None) -> Fetched:
    c = cfg["cot"]["ice"]
    st = SourceStatus(id="ice:cot", label="ICE Futures Europe, Commitments of Traders (Brent, gasoil)",
                      url=c["page_url"], status="test" if offline_dir else "ok", optional=True)
    names = {k: v["name"] for k, v in c["contracts"].items()}
    out: dict[str, list[dict]] = {k: [] for k in names}
    errors = []
    years = range(today.year - int(cfg["cot"].get("years", 3)), today.year + 1)
    try:
        if offline_dir is not None:
            texts = [(offline_dir / "ice_cot.csv").read_text(encoding="utf-8")]
        else:
            import httpx
            client = client or httpx.Client(timeout=60, headers={"User-Agent": UA}, follow_redirects=True)
            texts = []
            for y in years:
                text, why = _get_csv(client, c["url_pattern"].format(year=y))
                if text is None:            # une année manquante n'empêche pas les autres
                    errors.append(f"{y} ({why})")
                else:
                    texts.append(text)
        for t in texts:
            for k, rows in parse_ice_csv(t, names).items():
                out[k] += rows
        out = {k: _dedupe(v) for k, v in out.items()}
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    _finish(st, out, today)
    if errors and st.status != "erreur":
        st.status, st.detail = "partiel", "; ".join(filter(None, [st.detail, "années manquantes : " + ", ".join(errors)]))
    return Fetched(st, out)


def _finish(st: SourceStatus, out: dict[str, list[dict]], today: date) -> SourceStatus:
    lasts = [v[-1]["date"] for v in out.values() if v]
    st.last_period = max(lasts) if lasts else None
    missing = [k for k, v in out.items() if not v]
    if len(missing) == len(out):
        st.fail("aucune position reçue")
        return st
    stale = [k for k, v in out.items() if v and (today - date.fromisoformat(v[-1]["date"])).days > 24]
    notes = ([f"contrats sans données : {', '.join(missing)}"] if missing else []) + \
            ([f"rapport en retard : {', '.join(stale)}"] if stale else [])
    if notes and st.status != "test":
        st.status, st.detail = "partiel", " ; ".join(notes)
    return st

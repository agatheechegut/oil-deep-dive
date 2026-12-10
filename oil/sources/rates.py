"""SOFR (New York Fed, API publique) et bulletin pétrolier hebdomadaire de la Commission européenne."""
from __future__ import annotations

import io
import json
from datetime import date, datetime, timedelta
from pathlib import Path

from .base import Fetched, SourceStatus

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def parse_sofr(payload: dict) -> list[tuple[str, float]]:
    pts = [(r["effectiveDate"], float(r["percentRate"])) for r in payload.get("refRates", [])
           if r.get("effectiveDate") and r.get("percentRate") is not None]
    return sorted(pts)


def fetch_sofr(cfg: dict, offline_dir: Path | None = None, client=None) -> Fetched:
    c = cfg["sofr"]
    st = SourceStatus(id="nyfed:sofr", label="New York Fed, taux SOFR", url=c["page_url"],
                      status="test" if offline_dir else "ok", optional=True)
    try:
        if offline_dir is not None:
            payload = json.loads((offline_dir / "sofr.json").read_text(encoding="utf-8"))
        else:
            import httpx
            client = client or httpx.Client(timeout=30, headers={"User-Agent": UA})
            r = client.get(c["url"])
            r.raise_for_status()
            payload = r.json()
        pts = parse_sofr(payload)
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), [])
    if not pts:
        st.fail("aucun taux reçu")
    else:
        st.last_period = pts[-1][0]
    return Fetched(st, pts)


def _excel_date(v) -> str | None:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if not 30000 < n < 80000:          # numéros de série Excel plausibles (1982 à 2119)
        return None
    return (date(1899, 12, 30) + timedelta(days=int(n))).isoformat()


def parse_bulletin(content: bytes, sheet: str, wanted: list[str], since: str | None = None) -> dict[str, list]:
    """Feuille « Prices wo taxes » : ligne 1 = codes (FR_price_wo_tax_diesel…), données dès la ligne 4,
    colonne A = date (numéro de série Excel), prix en euros pour 1 000 litres. Renvoie des €/L."""
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb[sheet] if sheet in wb.sheetnames else wb.worksheets[1]
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    cols = {str(h).strip(): i for i, h in enumerate(header) if h}
    idx = {w: cols[w] for w in wanted if w in cols}
    out: dict[str, dict[str, float]] = {w: {} for w in idx}
    for row in rows:
        d = _excel_date(row[0] if row else None)
        if not d or (since and d < since):
            continue
        for w, i in idx.items():
            v = row[i] if i < len(row) else None
            try:
                x = float(v)
            except (TypeError, ValueError):
                continue
            if x > 0:
                out[w][d] = round(x / 1000, 4)
    wb.close()
    return {w: sorted(v.items()) for w, v in out.items()}


def fetch_bulletin(cfg: dict, today: date, offline_dir: Path | None = None, client=None) -> Fetched:
    c = cfg["oil_bulletin"]
    st = SourceStatus(id="ec:oil_bulletin", label="Commission européenne, bulletin pétrolier (prix hors taxes)",
                      url=c["page_url"], status="test" if offline_dir else "ok", optional=True)
    since = date(today.year - int(c.get("years", 8)), 1, 1).isoformat()
    try:
        if offline_dir is not None:
            content = (offline_dir / "oil_bulletin.xlsx").read_bytes()
        else:
            import httpx
            client = client or httpx.Client(timeout=120, headers={"User-Agent": UA}, follow_redirects=True)
            r = client.get(c["url"])
            r.raise_for_status()
            content = r.content
        data = parse_bulletin(content, c.get("sheet", "Prices wo taxes"), list(c["series"]), since)
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    missing = [k for k in c["series"] if not data.get(k)]
    lasts = [v[-1][0] for v in data.values() if v]
    st.last_period = max(lasts) if lasts else None
    if len(missing) == len(c["series"]):
        st.fail("aucune série lue dans le fichier (structure à vérifier)")
    elif missing and st.status != "test":
        st.status, st.detail = "partiel", f"séries absentes : {', '.join(missing)}"
    return Fetched(st, data)

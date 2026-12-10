"""Connecteur Yahoo Finance via yfinance : premiers mois, produits, change, et courbes à terme.

Source gratuite mais non officielle (usage personnel). Une échéance absente est simplement
sautée : la courbe affiche ce qui existe, jamais une valeur interpolée.
"""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from .base import Fetched, SourceStatus

MONTH_CODES = "FGHJKMNQUVXZ"   # janvier → décembre


def _expiry_rules():
    from ..compute.calendar import brent_last_trade, wti_last_trade
    return {"wti": wti_last_trade, "brent": brent_last_trade}


EXPIRY = _expiry_rules()


def contract_symbols(root: str, suffix: str, start: date, n_months: int = 30) -> list[tuple[str, str]]:
    """(symbole Yahoo, mois AAAA-MM) pour les échéances à partir du mois de `start`."""
    out, y, m = [], start.year, start.month
    for _ in range(n_months):
        out.append((f"{root}{MONTH_CODES[m - 1]}{y % 100:02d}.{suffix}", f"{y:04d}-{m:02d}"))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def _closes(df, tickers: list[str]) -> dict[str, list[tuple[str, float]]]:
    """Colonnes de clôture d'un DataFrame yfinance, quel que soit son format de colonnes."""
    import pandas as pd
    if df is None or len(df) == 0:
        return {t: [] for t in tickers}
    close = df["Close"] if "Close" in df.columns.get_level_values(0) else df
    if isinstance(close, pd.Series):
        close = close.to_frame(tickers[0])
    out = {}
    for t in tickers:
        if t not in close.columns:
            out[t] = []
            continue
        s = close[t].dropna()
        out[t] = [(pd.Timestamp(i).date().isoformat(), round(float(v), 4)) for i, v in s.items()]
    return out


def _read_csv_series(path: Path) -> dict[str, list[tuple[str, float]]]:
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    cols = [c for c in rows[0] if c != "date"] if rows else []
    return {c: [(r["date"], float(r[c])) for r in rows if r[c] not in ("", None)] for c in cols}


def fetch_front(cfg: dict, offline_dir: Path | None = None) -> Fetched:
    return fetch_daily(cfg, "front", "Yahoo Finance, premiers mois et change", offline_dir)


def fetch_markets(cfg: dict, offline_dir: Path | None = None) -> Fetched:
    """Marchés liés (dollar, actions, or, cuivre, OVX, taux courts) : corrélations et pricer."""
    return fetch_daily(cfg, "markets", "Yahoo Finance, marchés liés (dollar, S&P 500, or, cuivre, OVX, taux)",
                       offline_dir, optional=True)


def fetch_equities(cfg: dict, offline_dir: Path | None = None) -> Fetched:
    """Actions des entreprises du secteur (majors, raffineurs, armateurs, services)."""
    return fetch_daily(cfg, "equities", "Yahoo Finance, actions du secteur pétrolier", offline_dir, optional=True)


def fetch_daily(cfg: dict, key: str, label: str, offline_dir: Path | None = None, optional: bool = False) -> Fetched:
    y = cfg["yahoo"]
    tickers = list(y.get(key) or {})
    st = SourceStatus(id=f"yahoo:{key}", label=label, url=y["page_url"], status="test" if offline_dir else "ok",
                      optional=optional)
    try:
        if offline_dir is not None:
            data = _read_csv_series(offline_dir / f"yahoo_{key}.csv")
        else:
            import yfinance as yf
            df = yf.download(tickers, period=f"{y['history_years']}y", interval="1d",
                             auto_adjust=False, progress=False, threads=True)
            data = _closes(df, tickers)
            for t in [t for t in tickers if not data.get(t)]:   # Yahoo omet parfois une série : un second essai
                try:
                    data[t] = _closes(yf.download(t, period=f"{y['history_years']}y", interval="1d",
                                                  auto_adjust=False, progress=False), [t])[t]
                except Exception:
                    pass
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    missing = [t for t in tickers if not data.get(t)]
    lasts = [v[-1][0] for v in data.values() if v]
    st.last_period = max(lasts) if lasts else None
    if len(missing) == len(tickers):
        st.fail("aucune série reçue de Yahoo Finance")
    elif missing:
        st.status, st.detail = "partiel", f"séries vides : {', '.join(missing)}"
    return Fetched(st, data)


def fetch_curves(cfg: dict, today: date, offline_dir: Path | None = None) -> Fetched:
    y = cfg["yahoo"]
    st = SourceStatus(id="yahoo:curves", label="Yahoo Finance, courbes à terme (échéance par échéance)",
                      url=y["page_url"], status="test" if offline_dir else "ok")
    curves: dict[str, list[dict]] = {}
    try:
        if offline_dir is not None:
            with open(offline_dir / "yahoo_curves.csv", encoding="utf-8") as f:
                last = {r["symbol"]: (r["date"], float(r["close"])) for r in csv.DictReader(f) if r["close"]}
        else:
            import yfinance as yf
            syms = [s for c in y["curves"].values() for s, _ in contract_symbols(c["root"], c["suffix"], today)]
            df = yf.download(syms, period="7d", interval="1d", auto_adjust=False, progress=False, threads=True)
            last = {s: v[-1] for s, v in _closes(df, syms).items() if v}
        for key, c in y["curves"].items():
            expiry = EXPIRY.get(c.get("expiry", ""))
            cands = []
            for sym, month in contract_symbols(c["root"], c["suffix"], today):
                if sym not in last:
                    continue
                if expiry and expiry(int(month[:4]), int(month[5:])) < today:
                    continue        # contrat expiré : son dernier cours n'est plus une échéance de la courbe
                d, px = last[sym]
                pt = {"symbol": sym, "month": month, "price": px, "date": d}
                if expiry:   # dernier jour de cotation : horizon du pricer d'options
                    pt["last_trade"] = expiry(int(month[:4]), int(month[5:])).isoformat()
                cands.append(pt)
            if cands:   # cours périmé (contrat qui ne cote plus) : écarté
                newest = max(date.fromisoformat(p["date"]) for p in cands)
                cands = [p for p in cands if (newest - date.fromisoformat(p["date"])).days <= 4]
            curves[key] = cands[:y["curve_months"]]
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    n = {k: len(v) for k, v in curves.items()}
    dates = [p["date"] for v in curves.values() for p in v]
    st.last_period = max(dates) if dates else None
    if not any(n.values()):
        st.fail("aucune échéance reçue")
    elif min(n.values()) < 6:
        st.status, st.detail = "partiel", f"échéances reçues : {n}"
    return Fetched(st, curves)

"""Couche données : récupère les sources, calcule, et écrit site/data/market.json.

Aucun LLM ici. Chaque chiffre publié garde sa source et sa date ; une source en panne
apparaît en « erreur » sur le site, et les blocs qui en dépendent restent vides.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .compute import calendar, curve, pump, spreads, stocks
from .compute.series import change_over, last
from .news.models import DataPoint
from .paths import CACHE, FIXTURES, HISTORY, SITE_DATA, config, ensure_fixtures
from .reference import exchanges, grades
from .sources import carburants, dgec, eia, yahoo
from .sources.base import now_iso

STOCK_KEYS = {"crude": "WCESTUS1", "cushing": "W_EPC0_SAX_YCUOK_MBBL", "spr": "WCSSTUS1",
              "gasoline": "WGTSTUS1", "distillate": "WDISTUS1"}
STOCK_LABELS = {"crude": "Stocks commerciaux de brut, États-Unis (hors SPR)", "cushing": "Stocks de brut à Cushing",
                "spr": "Réserve stratégique américaine (SPR)", "gasoline": "Stocks d'essence, États-Unis",
                "distillate": "Stocks de distillats (diesel, fioul), États-Unis"}
FUELS = {"gazole": "Gazole", "e10": "SP95-E10", "sp95": "SP95", "sp98": "SP98"}


def fr(v: float | None, d: int = 2) -> str:
    if v is None:
        return "—"
    s = f"{abs(v):,.{d}f}".replace(",", " ").replace(".", ",")
    return ("−" if v < 0 else "") + s


def day_fr(iso: str | None) -> str:
    if not iso:
        return "—"
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {calendar.MONTHS_FR[d.month - 1]} {d.year}"


def month_fr(ym: str) -> str:
    return f"{calendar.MONTHS_FR[int(ym[5:7]) - 1]} {ym[:4]}"


def signed(v: float | None, d: int = 2) -> str:
    return "—" if v is None else ("+" if v > 0 else "") + fr(v, d)


def _trim(s, years=3):
    if not s:
        return s
    y, rest = int(s[-1][0][:4]), s[-1][0][4:]
    start = f"{y - years}{rest}"
    return [p for p in s if p[0] >= start]


def build(offline: bool = False, today: date | None = None) -> dict:
    cfg = config()
    fx = FIXTURES / "market" if offline else None
    if offline:
        ensure_fixtures()
        today = date.fromisoformat(json.loads((fx / "meta.json").read_text(encoding="utf-8"))["today"])
    today = today or date.today()
    hist_path = (CACHE / "offline" / "curve_snapshots.csv") if offline else (HISTORY / "curve_snapshots.csv")

    eia_data, statuses = {}, []
    for name, ds in cfg["eia"]["datasets"].items():
        got = eia.fetch_dataset(name, ds, cfg, offline_dir=fx, today=today)
        statuses.append(got.status)
        eia_data.update(got.data or {})
    front = yahoo.fetch_front(cfg, offline_dir=fx)
    curves_f = yahoo.fetch_curves(cfg, today, offline_dir=fx)
    pumps = carburants.fetch(cfg, offline_dir=fx)
    note = dgec.fetch_latest(cfg, today, CACHE / "dgec", offline=offline)
    statuses += [front.status, curves_f.status, pumps.status, note.status]
    fd = front.data or {}

    m: dict = {"updated": now_iso(), "mode": "test" if offline else "live", "today": today.isoformat()}

    # --- prix ---------------------------------------------------------------------------
    brent_spot, wti_spot = eia_data.get("RBRTE", []), eia_data.get("RWTC", [])
    m["prices"] = {
        "brent_spot": _trim(brent_spot), "wti_spot": _trim(wti_spot),
        "brent_front": _trim(fd.get("BZ=F", [])), "wti_front": _trim(fd.get("CL=F", [])),
        "henry_hub": _trim(fd.get("NG=F", [])),
    }
    eurusd = last(fd.get("EURUSD=X", []))
    m["prices"]["eurusd"] = eurusd

    # --- courbes ------------------------------------------------------------------------
    m["curves"] = {}
    for key, pts in (curves_f.data or {}).items():
        met = curve.metrics(pts)
        curve.append_snapshot(hist_path, key, met)
        m["curves"][key] = {"label": cfg["yahoo"]["curves"][key]["label"], "points": pts, "metrics": met,
                            "history": curve.snapshot_history(hist_path, key)}

    # --- spreads ------------------------------------------------------------------------
    cr = spreads.cracks(fd.get("CL=F", []), fd.get("RB=F", []), fd.get("HO=F", []))
    m["spreads"] = {"brent_wti": _trim(spreads.diff(brent_spot, wti_spot)),
                    "brent_wti_futures": _trim(spreads.diff(fd.get("BZ=F", []), fd.get("CL=F", []))),
                    "brent_wti_same_month": spreads.same_month((curves_f.data or {}).get("brent", []),
                                                               (curves_f.data or {}).get("wti", [])),
                    "physical_premium": _trim(spreads.diff(brent_spot, fd.get("BZ=F", []))),
                    "cracks": {k: _trim(v) for k, v in cr.items()}}

    # --- stocks et activité ----------------------------------------------------------------
    m["stocks"] = {}
    for key, sid in STOCK_KEYS.items():
        s = stocks.to_mb(eia_data.get(sid, []))
        m["stocks"][key] = {"label": STOCK_LABELS[key], "series_id": sid, "unit": "Mb",
                            "latest": stocks.latest(s), "seasonal": stocks.seasonal(s)}
    util, prod = eia_data.get("WPULEUS3", []), eia_data.get("WCRFPUS2", [])
    m["activity"] = {
        "utilisation": {"label": "Taux d'utilisation des raffineries américaines", "unit": "%",
                        "latest": last(util), "change_week": change_over(util, 7), "series": _trim(util, 2)},
        "production": {"label": "Production de brut des États-Unis", "unit": "Mb/j",
                       "latest": (lambda x: (x[0], round(x[1] / 1000, 3)) if x else None)(last(prod)),
                       "series": [(d, round(v / 1000, 3)) for d, v in _trim(prod, 3)]},
    }

    # --- prix à la pompe ------------------------------------------------------------------
    fis = cfg["fiscalite"]
    brent_used = last(brent_spot) or last(fd.get("BZ=F", []))
    m["pump"] = {"date": pumps.status.last_period, "brent": brent_used, "eurusd": eurusd,
                 "accise_since": fis["since"], "tax_sources": fis["sources"], "fuels": {}}
    if brent_used and eurusd:
        for k, p in (pumps.data or {}).items():
            c = pump.cascade(p["eur_l"], fis["accise_eur_l"][k], fis["tva"], brent_used[1], eurusd[1])
            c.update({"label": FUELS[k], "stations": p["stations"]})
            m["pump"]["fuels"][k] = c
    m["dgec"] = note.data or {}

    # --- calendrier et référentiel --------------------------------------------------------
    m["calendar"] = {"upcoming": calendar.upcoming(today), "monthly": calendar.MONTHLY}
    m["reference"] = {"grades": grades(), "exchanges": exchanges()}

    m["sources"] = [s.__dict__ for s in statuses]
    m["datapoints"] = [d.model_dump() for d in datapoints(m, cfg)]
    m["highlights"] = highlights(m)
    return m


def datapoints(m: dict, cfg: dict) -> list[DataPoint]:
    """Chiffres citables par les agents ([D1], [D2]...) : tous viennent du code."""
    eia_url, y_url = cfg["eia"]["page_url"], cfg["yahoo"]["page_url"]
    out: list[DataPoint] = []

    digits = {"$/b": 2, "Mb": 1, "Mb/j": 2, "€/L": 3, "%": 1}

    def add(label, value, unit, url, src, formula=None):
        if value is None:
            return
        out.append(DataPoint(id=f"D{len(out) + 1}", label=label, value=round(float(value), digits.get(unit, 3)),
                             unit=unit, source_url=url, source_label=src, formula=formula))

    p = m["prices"]
    if p["brent_spot"]:
        d, v = p["brent_spot"][-1]
        add(f"Brent spot au {day_fr(d)}", v, "$/b", eia_url, "EIA (RBRTE)")
    if p["wti_spot"]:
        d, v = p["wti_spot"][-1]
        add(f"WTI spot au {day_fr(d)}", v, "$/b", eia_url, "EIA (RWTC)")
    if m["spreads"]["brent_wti"]:
        d, v = m["spreads"]["brent_wti"][-1]
        add(f"Écart Brent − WTI spot au {day_fr(d)}", v, "$/b", eia_url, "EIA, calcul", "RBRTE − RWTC")
    sm = m["spreads"]["brent_wti_same_month"]
    if sm:
        add(f"Écart Brent − WTI à terme, échéance {month_fr(sm['month'])}", sm["spread"], "$/b", y_url,
            "Yahoo Finance, calcul", f"{sm['brent_symbol']} − {sm['wti_symbol']}")
    if m["spreads"]["physical_premium"]:
        d, v = m["spreads"]["physical_premium"][-1]
        add(f"Brent spot moins Brent premier mois à terme, au {day_fr(d)}", v, "$/b", eia_url,
            "EIA et Yahoo Finance, calcul", "RBRTE − BZ=F")
    for key, c in m["curves"].items():
        mt = c["metrics"]
        add(f"{c['label']} : premier mois ({mt.get('m1_symbol')})", mt.get("m1"), "$/b", y_url, "Yahoo Finance")
        add(f"{c['label']} : écart M1 − M6", mt.get("m1_m6"), "$/b", y_url, "Yahoo Finance, calcul", "M1 − M6")
    cr = m["spreads"]["cracks"]
    if cr["c321"]:
        d, v = cr["c321"][-1]
        add(f"Crack 3-2-1 (NYMEX, premiers mois) au {day_fr(d)}", v, "$/b", y_url, "Yahoo Finance, calcul",
            "(2 × 42 × RBOB + 42 × ULSD − 3 × WTI) / 3")
    for key in ("crude", "cushing", "spr"):
        st = m["stocks"][key]
        lt = st["latest"]
        if lt:
            add(f"{st['label']}, semaine au {day_fr(lt['date'])}", lt["value"], "Mb", eia_url, f"EIA ({st['series_id']})")
            if "dev" in lt:
                add(f"{st['label']} : écart à la moyenne 5 ans", lt["dev"], "Mb", eia_url, "EIA, calcul",
                    "stock − moyenne des 5 années précédentes, même semaine")
    a = m["activity"]
    if a["utilisation"]["latest"]:
        d, v = a["utilisation"]["latest"]
        add(f"Taux d'utilisation des raffineries américaines, semaine au {day_fr(d)}", v, "%", eia_url, "EIA (WPULEUS3)")
    if a["production"]["latest"]:
        d, v = a["production"]["latest"]
        add(f"Production de brut des États-Unis, semaine au {day_fr(d)}", v, "Mb/j", eia_url, "EIA (WCRFPUS2)")
    for k, f in m["pump"]["fuels"].items():
        add(f"Prix moyen du {f['label']} en France ({day_fr(m['pump']['date'])})", f["ttc"], "€/L",
            cfg["carburants"]["page_url"], "data.gouv.fr")
        add(f"Part des taxes dans le prix du {f['label']}", f["taxes_pct"], "%", cfg["carburants"]["page_url"],
            "calcul (accise et TVA)")
    return out


def highlights(m: dict) -> list[str]:
    """Phrases écrites par du code, à partir des chiffres calculés : aucun LLM."""
    out = []
    p = m["prices"]
    if p["brent_spot"]:
        d, v = p["brent_spot"][-1]
        ch = change_over(p["brent_spot"], 7)
        out.append(f"Le Brent spot vaut {fr(v)} $/b au {day_fr(d)}" + (f", {signed(ch)} $ sur une semaine." if ch is not None else "."))
    b = m["curves"].get("brent", {}).get("metrics", {})
    if b.get("shape"):
        txt = {"backwardation": "en backwardation : le premier mois dépasse le sixième de",
               "contango": "en contango : le sixième mois dépasse le premier de",
               "plate": "presque plate : l'écart entre le premier et le sixième mois est de"}[b["shape"]]
        out.append(f"La courbe du Brent est {txt} {fr(abs(b['m1_m6']))} $/b.")
    if m["spreads"]["brent_wti"]:
        d, v = m["spreads"]["brent_wti"][-1]
        txt = f"Le Brent spot vaut {fr(v)} $/b de plus que le WTI spot (au {day_fr(d)})"
        sm = m["spreads"]["brent_wti_same_month"]
        if sm:
            txt += f" ; sur les futures de même échéance ({month_fr(sm['month'])}), l'écart est de {fr(sm['spread'])} $/b"
        out.append(txt + ".")
    pp = m["spreads"]["physical_premium"]
    if pp and abs(pp[-1][1]) >= 1:
        d, v = pp[-1]
        pos = "au-dessus" if v > 0 else "en dessous"
        out.append(f"Le Brent spot cote {fr(abs(v))} $/b {pos} du Brent premier mois à terme (au {day_fr(d)}) : "
                   + ("le baril disponible tout de suite se paie plus cher que le baril à terme."
                      if v > 0 else "le baril disponible tout de suite se paie moins cher que le baril à terme."))
    lt = m["stocks"]["crude"]["latest"]
    if lt and "dev" in lt:
        pos = "au-dessus" if lt["dev"] > 0 else "en dessous"
        out.append(f"Les stocks commerciaux américains de brut sont de {fr(lt['value'], 1)} Mb, {fr(abs(lt['dev']), 1)} Mb "
                   f"{pos} de leur moyenne sur 5 ans pour la même semaine (semaine au {day_fr(lt['date'])}).")
    cr = m["spreads"]["cracks"]["c321"]
    if cr:
        out.append(f"Le crack 3-2-1 sur les premiers mois NYMEX est à {fr(cr[-1][1])} $/b.")
    g = m["pump"]["fuels"].get("gazole")
    if g:
        out.append(f"Le gazole se vend en moyenne {fr(g['ttc'], 3)} €/L en France, dont {fr(g['taxes_pct'], 1)} % de taxes.")
    return out


def write(m: dict, out_dir: Path = SITE_DATA) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "market.json"
    path.write_text(json.dumps(m, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    return path

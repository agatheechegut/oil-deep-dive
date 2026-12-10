"""Couche données : récupère les sources, calcule, et écrit site/data/market.json.

Aucun LLM ici. Chaque chiffre publié garde sa source et sa date ; une source en panne
apparaît en « erreur » sur le site, et les blocs qui en dépendent restent vides.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .compute import balance, calendar, correl, curve, positions, pump, spreads, stocks
from .compute.series import change_over, last
from .news.models import DataPoint
from .paths import CACHE, FIXTURES, HISTORY, SITE_DATA, config, ensure_fixtures
from .reference import chokepoints, exchanges, grades
from . import market_v2
from .sources import carburants, comtrade, cot, dgec, eia, rates, yahoo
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
    return f"{'1er' if d.day == 1 else d.day} {calendar.MONTHS_FR[d.month - 1]} {d.year}"


def month_fr(ym: str) -> str:
    return f"{calendar.MONTHS_FR[int(ym[5:7]) - 1]} {ym[:4]}"


def quarter_fr(q: str) -> str:
    """« T3 2026 » ou « 3T26 » → « 3e trimestre 2026 »."""
    q = q.strip()
    if q.startswith("T"):
        n, y = q[1], q.split()[-1]
    else:
        n, y = q[0], "20" + q[-2:]
    return f"{'1er' if n == '1' else n + 'e'} trimestre {y}"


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

    eia_data, eia_sep, statuses = {}, {}, []
    for name, ds in cfg["eia"]["datasets"].items():
        got = eia.fetch_dataset(name, ds, cfg, offline_dir=fx, today=today)
        statuses.append(got.status)
        if ds.get("separate"):      # mêmes identifiants qu'un autre jeu (autre fréquence) : gardé à part
            eia_sep[name] = got.data or {}
        else:
            eia_data.update(got.data or {})
    front = yahoo.fetch_front(cfg, offline_dir=fx)
    mkts = yahoo.fetch_markets(cfg, offline_dir=fx)
    curves_f = yahoo.fetch_curves(cfg, today, offline_dir=fx)
    pumps = carburants.fetch(cfg, offline_dir=fx)
    note = dgec.fetch_latest(cfg, today, CACHE / "dgec", offline=offline)
    cot_us = cot.fetch_cftc(cfg, today, offline_dir=fx)
    cot_ice = cot.fetch_ice(cfg, today, offline_dir=fx)
    equities = yahoo.fetch_equities(cfg, offline_dir=fx)
    imports_us = eia.fetch_imports(cfg, offline_dir=fx, today=today)
    world = comtrade.fetch(cfg, today, offline_dir=fx, pause=0 if offline else 2.5)
    sofr = rates.fetch_sofr(cfg, offline_dir=fx)
    bulletin = rates.fetch_bulletin(cfg, today, offline_dir=fx)
    statuses += [front.status, mkts.status, curves_f.status, pumps.status, note.status, cot_us.status, cot_ice.status,
                 equities.status, imports_us.status, world.status, sofr.status, bulletin.status]
    fd = front.data or {}
    md = mkts.data or {}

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
    m["prices"]["products"] = {"rbob": last(fd.get("RB=F", [])), "ulsd": last(fd.get("HO=F", []))}   # $/gallon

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

    # --- offre et demande (STEO), commerce américain, rendements de raffinage ---------------
    steo_ids = cfg["eia"]["datasets"].get("steo", {}).get("series", {})
    m["balance"] = balance.build({k: eia_data.get(k, []) for k in steo_ids}, today.isoformat()[:7])
    m["balance"]["labels"] = steo_ids
    kbd = lambda s: [(d, round(v / 1000, 3)) for d, v in s]
    m["trade"] = {"imports": kbd(_trim(eia_data.get("WCRIMUS2", []), 2)),
                  "exports": kbd(_trim(eia_data.get("WCREXUS2", []), 2)),
                  "net": kbd(_trim(eia_data.get("WCRNTUS2", []), 2))}
    ylabels = cfg["eia"]["datasets"].get("yields", {}).get("series", {})
    ylast = [eia_data[k][-1][0] for k in ylabels if eia_data.get(k)]
    ym = max(ylast) if ylast else None
    m["yields"] = {"month": ym, "items": [{"id": k, "label": lab, "pct": dict(eia_data.get(k, [])).get(ym)}
                                          for k, lab in ylabels.items() if dict(eia_data.get(k, [])).get(ym) is not None]}

    # --- positions des opérateurs (COT) ---------------------------------------------------
    m["positions"] = {}
    for src_got, conf, url in ((cot_us, cfg["cot"]["cftc"], cfg["cot"]["cftc"]["page_url"]),
                               (cot_ice, cfg["cot"]["ice"], cfg["cot"]["ice"]["page_url"])):
        for key, c in conf["contracts"].items():
            s = positions.summary((src_got.data or {}).get(key, []), int(cfg["cot"].get("years", 3)))
            if s:
                m["positions"][key] = dict(s, label=c["label"], source_url=url)

    # --- corrélations et volatilité ---------------------------------------------------------
    brent_d = fd.get("BZ=F", [])
    others = {"wti": ("WTI (CL=F)", fd.get("CL=F", []), "log"),
              "dollar": ("Indice dollar (DXY)", md.get("DX-Y.NYB", []), "log"),
              "sp500": ("S&P 500", md.get("^GSPC", []), "log"),
              "gold": ("Or (GC=F)", md.get("GC=F", []), "log"),
              "copper": ("Cuivre (HG=F)", md.get("HG=F", []), "log"),
              "gas": ("Gaz Henry Hub (NG=F)", fd.get("NG=F", []), "log"),
              "ovx": ("Volatilité implicite OVX (variation)", md.get("^OVX", []), "diff")}
    others = {k: v for k, v in others.items() if v[1]}
    m["correlations"] = {"base": "Brent premier mois (BZ=F)", "short": 60, "long": 250,
                         "table": correl.table(brent_d, others) if brent_d else {},
                         "vol": {"brent_20": correl.realized_vol(brent_d, 20), "brent_60": correl.realized_vol(brent_d, 60),
                                 "wti_20": correl.realized_vol(fd.get("CL=F", []), 20),
                                 "ovx": last(md.get("^OVX", [])), "ovx_series": _trim(md.get("^OVX", []), 2)},
                         "rate": last(md.get("^IRX", []))}

    # --- calendrier et référentiel --------------------------------------------------------
    m["calendar"] = {"upcoming": calendar.upcoming(today), "monthly": calendar.MONTHLY}
    m["reference"] = {"grades": grades(), "exchanges": exchanges(), "chokepoints": chokepoints()}

    m["deep"] = market_v2.build(m, cfg, today, eia_data, eia_sep, fd, md, equities.data or {}, imports_us.data or [],
                                world.data or {}, sofr.data or [], bulletin.data or {}, (fr, signed))
    m["sources"] = [s.__dict__ for s in statuses]
    m["datapoints"] = [d.model_dump() for d in datapoints(m, cfg)]
    m["highlights"] = highlights(m)
    return m


def datapoints(m: dict, cfg: dict) -> list[DataPoint]:
    """Chiffres citables par les agents ([D1], [D2]...) : tous viennent du code."""
    eia_url, y_url = cfg["eia"]["page_url"], cfg["yahoo"]["page_url"]
    out: list[DataPoint] = []

    digits = {"$/b": 2, "Mb": 1, "Mb/j": 2, "€/L": 3, "%": 1, "contrats": 0}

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
    # V1 : bilan mondial, OPEP, positions, flux
    bl = m.get("balance") or {}
    steo_url = cfg["eia"]["datasets"].get("steo", {}).get("page_url", eia_url)
    cur_q = next((q for q in bl.get("quarters", []) if q["forecast"]), None)
    if cur_q:
        add(f"Solde mondial production moins consommation, {quarter_fr(cur_q['q'])} (prévision EIA)", cur_q["balance"], "Mb/j",
            steo_url, "EIA STEO, calcul", "PAPR_WORLD − PATC_WORLD")
    spare = (bl.get("opec") or {}).get("spare_ref")
    if spare is not None and bl.get("ref_month"):
        add(f"Capacité de production disponible de l'OPEP, {month_fr(bl['ref_month'])}", spare, "Mb/j", steo_url,
            "EIA STEO (COPS_OPEC)")
    for key in ("wti", "brent"):
        ps = (m.get("positions") or {}).get(key)
        if ps:
            add(f"Position nette des money managers, {ps['label']}, semaine au {day_fr(ps['date'])}", ps["mm_net"],
                "contrats", ps["source_url"], "Commitments of Traders, calcul", "positions longues − positions courtes")
            add(f"Rang de cette position nette sur 3 ans ({ps['label']})", ps["percentile"], "%", ps["source_url"],
                "Commitments of Traders, calcul", "part des semaines où la position nette était inférieure ou égale")
    if m.get("trade", {}).get("net"):
        d, v = m["trade"]["net"][-1]
        add(f"Importations nettes de brut des États-Unis, semaine au {day_fr(d)}", v, "Mb/j", eia_url, "EIA (WCRNTUS2)")
    ck = (m.get("reference") or {}).get("chokepoints")
    if ck:
        h = next((r for r in ck["rows"] if r["id"] == "hormuz"), None)
        if h:
            q, v = h["values"][-1]
            add(f"Pétrole transitant par le détroit d'Ormuz, {quarter_fr(q)}", v, "Mb/j", ck["source"]["url"],
                "EIA, Global Energy Security")
    mv = m.get("move")
    if mv and not mv.get("roll"):
        add(f"Variation du Brent premier mois (BZ=F) le {day_fr(mv['date'])}", mv["move"], "$/b", y_url, "Yahoo Finance, calcul")
        if "market" in mv:
            add(f"Part de cette variation expliquée par les marchés larges (dollar, actions, cuivre, or)", mv["market"], "$/b",
                y_url, "Yahoo Finance, régression sur 250 séances", "somme des bêtas × variations des marchés du jour")
            add(f"Part de cette variation propre au pétrole", mv["own"], "$/b", y_url, "Yahoo Finance, calcul",
                "variation du Brent − part des marchés larges")
    ovx = (m.get("correlations") or {}).get("vol", {}).get("ovx")
    if ovx:
        add(f"Volatilité implicite du pétrole (OVX) au {day_fr(ovx[0])}", ovx[1], "%", y_url, "Yahoo Finance (^OVX)")
    return out


def highlights(m: dict) -> list[str]:
    """Phrases écrites par du code, à partir des chiffres calculés : aucun LLM."""
    out = []
    p = m["prices"]
    if (m.get("move") or {}).get("sentence"):
        out.append(m["move"]["sentence"])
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
    bl = m.get("balance") or {}
    cur_q = next((q for q in bl.get("quarters", []) if q["forecast"]), None)
    if cur_q:
        sens = "un excédent" if cur_q["balance"] > 0 else "un déficit"
        out.append(f"L'EIA prévoit {sens} de {fr(abs(cur_q['balance']))} Mb/j entre production et consommation mondiales "
                   f"au {quarter_fr(cur_q['q'])}.")
    ps = (m.get("positions") or {}).get("wti")
    if ps and ps.get("percentile") is not None:
        sens = "acheteurs nets" if ps["mm_net"] > 0 else "vendeurs nets"
        out.append(f"Les money managers sont {sens} de {fr(abs(ps['mm_net']), 0)} contrats WTI (semaine au {day_fr(ps['date'])}), "
                   f"une position égale ou supérieure à celle de {fr(ps['percentile'], 0)} % des semaines des trois dernières années.")
    return out


def write(m: dict, out_dir: Path = SITE_DATA) -> Path:
    """market.json (résumé du jour) et deep.json (séries longues des pages V2, chargé à la demande)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    m = dict(m)
    deep = m.pop("deep", None)
    path = out_dir / "market.json"
    path.write_text(json.dumps(m, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    if deep is not None:
        (out_dir / "deep.json").write_text(json.dumps({"updated": m.get("updated"), "mode": m.get("mode"), **deep},
                                                      ensure_ascii=False, separators=(",", ":"), default=str),
                                           encoding="utf-8")
    return path

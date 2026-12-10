"""V2 : mouvements du jour, prévisions et saisonnalité, transmission, entreprises, rejeux, risques,
flux par pays, trade finance. Aucun LLM ici : tout est calculé par le code à partir des sources.

Les blocs lourds (séries longues) vont dans site/data/deep.json, chargé seulement par les pages qui
en ont besoin ; market.json garde le résumé du jour.
"""
from __future__ import annotations

import csv
from datetime import date

from .compute import companies, flows, moves, replay, risk, seasonal, transmission
from .compute.calendar import brent_last_trade
from .compute.correl import realized_vol
from .compute.series import align, last
from .paths import REFERENCE


def _months(first: str, last_: str, extra: int = 3) -> list[tuple[int, int]]:
    y, m = int(first[:4]), int(first[5:7])
    ly, lm = int(last_[:4]), int(last_[5:7]) + extra
    ly, lm = ly + (lm - 1) // 12, (lm - 1) % 12 + 1
    out = []
    while (y, m) <= (ly, lm):
        out.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def traders() -> list[dict]:
    with open(REFERENCE / "traders.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ("revenue_bn", "net_profit_bn", "oil_volume_mbd", "equity_bn"):
            r[k] = float(r[k]) if r.get(k) else None
        # Bénéfice du groupe rapporté aux barils de pétrole traités : ordre de grandeur seulement,
        # le résultat inclut aussi le gaz, l'électricité et les métaux.
        r["profit_per_bbl"] = round(r["net_profit_bn"] * 1e9 / (r["oil_volume_mbd"] * 1e6 * 365), 2) \
            if r["net_profit_bn"] and r["oil_volume_mbd"] else None
    return rows


def build(m: dict, cfg: dict, today: date, eia_data: dict, eia_sep: dict, fd: dict, md: dict, eq: dict,
          imports_rows: list, world: dict, sofr: list, bulletin: dict, fmt) -> dict:
    fr, signed = fmt
    deep: dict = {}
    brent_f = fd.get("BZ=F", [])
    wti_f = fd.get("CL=F", [])

    # --- mouvements du jour --------------------------------------------------------------
    factors = {"dollar": ("Dollar (DXY)", md.get("DX-Y.NYB", []), "log"),
               "sp500": ("S&P 500", md.get("^GSPC", []), "log"),
               "copper": ("Cuivre", md.get("HG=F", []), "log"),
               "gold": ("Or", md.get("GC=F", []), "log")}
    factors = {k: v for k, v in factors.items() if v[1]}
    move = None
    if len(brent_f) > 70 and factors:
        lts = [brent_last_trade(y, mo).isoformat() for y, mo in _months(brent_f[0][0], brent_f[-1][0])]
        rolls = moves.roll_days(brent_f, lts)
        recent = moves.decompose(brent_f, factors, [d for d, _ in brent_f[-23:]], rolls=rolls)
        # les plus fortes séances, parmi celles qui ont 250 séances d'historique pour estimer les bêtas
        tops = moves.decompose(brent_f, factors, moves.top_moves(brent_f[250:], 12, rolls), rolls=rolls)
        if recent:
            move = dict(recent[-1])
            d = move["date"]
            cr = m["spreads"]["cracks"]
            move["sentence"] = moves.sentence(move, fr, signed)
            move["context"] = [
                {"label": "WTI premier mois", "value": moves.day_change(wti_f, d), "unit": "$/b"},
                {"label": "Écart Brent − WTI (premiers mois)", "value": moves.day_change(m["spreads"]["brent_wti_futures"], d), "unit": "$/b"},
                {"label": "Crack 3-2-1", "value": moves.day_change(cr["c321"], d), "unit": "$/b"},
                {"label": "Volatilité implicite (OVX)", "value": moves.day_change(md.get("^OVX", []), d), "unit": "points"},
                {"label": "Gaz TTF", "value": moves.day_change(md.get("TTF=F", []), d), "unit": "€/MWh"},
                {"label": "Essence RBOB", "value": (lambda v: round(v * 42, 2) if v is not None else None)(moves.day_change(fd.get("RB=F", []), d)), "unit": "$/b"},
                {"label": "Diesel ULSD", "value": (lambda v: round(v * 42, 2) if v is not None else None)(moves.day_change(fd.get("HO=F", []), d)), "unit": "$/b"},
            ]
        deep["moves"] = {"recent": recent, "top": tops,
                         "method": "Régression des rendements quotidiens du Brent (BZ=F) sur ceux du dollar, du S&P 500, "
                                   "du cuivre et de l'or, sur les 250 séances précédentes."}
    m["move"] = move

    # --- prévisions et saisonnalité ------------------------------------------------------------
    pl = eia_sep.get("prices_long", {})
    brent_m = pl.get("RBRTE", [])
    gas_c = seasonal.cracks_monthly(pl.get("EER_EPMRU_PF4_Y35NY_DPG", []), brent_m)
    dsl_c = seasonal.cracks_monthly(pl.get("EER_EPD2DXL0_PF4_Y35NY_DPG", []), brent_m)
    jet_c = seasonal.cracks_monthly(pl.get("EER_EPJK_PF4_RGC_DPG", []), brent_m)
    ovx = last(md.get("^OVX", []))
    bpts = (m["curves"].get("brent") or {}).get("points", [])
    deep["seasonal"] = {
        "brent_by_month": seasonal.by_month(brent_m, today.year) if brent_m else [],
        "brent_since": brent_m[0][0] if brent_m else None,
        "cracks": {"essence": seasonal.crack_profile(gas_c, 10, today.year),
                   "diesel": seasonal.crack_profile(dsl_c, 10, today.year),
                   "kerosene": seasonal.crack_profile(jet_c, 10, today.year)},
        "cracks_series": {"essence": gas_c[-60:], "diesel": dsl_c[-60:], "kerosene": jet_c[-60:]},
        "implied": seasonal.implied_ranges(bpts, ovx[1], today) if ovx and bpts else [],
        "implied_realized": seasonal.implied_ranges(bpts, realized_vol(brent_f, 60) or 0, today) if bpts else [],
        "ovx": ovx, "rv60": realized_vol(brent_f, 60),
    }

    # --- transmission entre marchés -----------------------------------------------------------
    tr_list = {"wti": ("WTI (CL=F)", wti_f, "log"), "rbob": ("Essence RBOB", fd.get("RB=F", []), "log"),
               "ulsd": ("Diesel ULSD", fd.get("HO=F", []), "log"), "ttf": ("Gaz TTF (Europe)", md.get("TTF=F", []), "log"),
               "hh": ("Gaz Henry Hub (États-Unis)", fd.get("NG=F", []), "log"),
               "fro": ("Frontline (fret brut, proxy boursier)", eq.get("FRO", []), "log"),
               "stng": ("Scorpio Tankers (fret produits, proxy boursier)", eq.get("STNG", []), "log"),
               "dollar": ("Dollar (DXY)", md.get("DX-Y.NYB", []), "log")}
    betas = []
    for k, (lab, s, kind) in tr_list.items():
        b = transmission.beta(brent_f, s, kind=kind) if s else None
        if b:
            betas.append({"key": k, "label": lab, **b})
    lags = {k: {"label": tr_list[k][0], "lags": transmission.lead_lag(brent_f, tr_list[k][1])}
            for k in ("rbob", "ulsd", "ttf", "fro") if tr_list[k][1] and brent_f}
    pump = {}
    eur = fd.get("EURUSD=X", [])
    rbrte = eia_data.get("RBRTE", [])
    for key, lab in (("FR_price_wo_tax_diesel", "Gazole, France"), ("FR_price_wo_tax_euro95", "SP95, France"),
                     ("DE_price_wo_tax_diesel", "Gazole, Allemagne")):
        s = [p for p in bulletin.get(key, []) if eur and p[0] >= eur[0][0]]
        be = transmission.weekly_brent_eur(rbrte, eur, [d for d, _ in s]) if s and rbrte else []
        pt = transmission.pass_through(s, be) if be else None
        if pt:
            pump[key] = {"label": lab, **pt, "pump": s, "brent_eur": be}
    deep["transmission"] = {"betas": betas, "lags": lags, "pump": pump,
                            "bulletin_last": max((v[-1][0] for v in bulletin.values() if v), default=None)}

    # --- entreprises ---------------------------------------------------------------------------
    deep["companies"] = companies.build(eq, cfg["yahoo"].get("equities", {}), brent_f, m["spreads"]["cracks"]["c321"])
    deep["companies"]["traders"] = traders()

    # --- rejeux ---------------------------------------------------------------------------------
    prem = [(d, round(a - b, 2)) for d, (a, b) in align(rbrte, brent_f)]
    kb = lambda s: [(d, round(v / 1000, 1)) for d, v in s]
    f20 = eia_sep.get("fut_2020", {})
    m1m2 = [(d, round(a - b, 2)) for d, (a, b) in align(f20.get("RCLC1", []), f20.get("RCLC2", []))]
    deep["replays"] = {
        "hormuz_2026": replay.build("hormuz_2026", {
            "brent_spot": ("Brent spot (EIA)", rbrte), "brent_fut": ("Brent premier mois (BZ=F)", brent_f),
            "wti_spot": ("WTI spot (EIA)", eia_data.get("RWTC", [])), "premium": ("Brent spot − Brent premier mois", prem),
            "ovx": ("Volatilité implicite OVX", md.get("^OVX", [])), "ttf": ("Gaz TTF (€/MWh)", md.get("TTF=F", []))},
            {"crude": ("Stocks commerciaux de brut US (Mb)", kb(eia_data.get("WCESTUS1", []))),
             "spr": ("Réserve stratégique US (Mb)", kb(eia_data.get("WCSSTUS1", [])))}),
        "wti_2020": replay.build("wti_2020", {
            "wti_spot": ("WTI spot (EIA)", eia_data.get("RWTC", [])), "brent_spot": ("Brent spot (EIA)", rbrte),
            "wti_m1": ("WTI premier mois (NYMEX, EIA)", f20.get("RCLC1", [])),
            "wti_m2": ("WTI deuxième mois (NYMEX, EIA)", f20.get("RCLC2", [])),
            "m1m2": ("WTI M1 − M2", m1m2)},
            {"cushing": ("Stocks de Cushing (Mb)", kb(eia_data.get("W_EPC0_SAX_YCUOK_MBBL", []))),
             "crude": ("Stocks commerciaux de brut US (Mb)", kb(eia_data.get("WCESTUS1", [])))}),
    }

    # --- risques ------------------------------------------------------------------------------
    rk = {"brent_fut": brent_f, "wti_fut": wti_f,
          "rbob": [(d, v * 42) for d, v in fd.get("RB=F", [])], "ulsd": [(d, v * 42) for d, v in fd.get("HO=F", [])],
          "brent_phys": rbrte}
    labels = {"brent_fut": "Future Brent (BZ)", "wti_fut": "Future WTI (CL)", "rbob": "Essence RBOB",
              "ulsd": "Diesel ULSD", "brent_phys": "Brent physique (spot EIA)"}
    rk = {k: v for k, v in rk.items() if v}
    scen = []
    for day, lab, src in (("2020-03-09", "9 mars 2020 : guerre des prix", "eia"), ("2020-04-20", "20 avril 2020 : WTI sous zéro", "eia"),
                          ("2026-03-12", "12 mars 2026 : Ormuz, Brent au-dessus de 100 $", "mkt"),
                          ("2026-04-08", "8 avril 2026 : cessez-le-feu", "mkt")):
        if src == "eia":
            b = moves.day_change(rbrte, day)
            w = moves.day_change(f20.get("RCLC1", []), day)
            mv = {"brent_fut": b, "wti_fut": w, "brent_phys": b, "rbob": b, "ulsd": b}
            note = "Futures Brent et produits : variation du Brent spot de l'EIA (pas de série quotidienne gratuite de cette époque)."
        else:
            mv = {k: moves.day_change(s, day) for k, s in rk.items()}
            note = "Variations réelles de chaque instrument ce jour-là."
        if any(v is not None for v in mv.values()):
            scen.append({"date": day, "label": lab, "moves": mv, "note": note})
    deep["risk"] = {"labels": labels, **risk.aligned(rk), "hedge": risk.hedge_ratio(rbrte, brent_f), "scenarios": scen}

    # --- qui achète à qui ------------------------------------------------------------------------
    deep["flows"] = {"us": flows.us_imports(imports_rows), "world": world,
                     "malaysia": flows.malaysia_check(world, eia_data.get("COPR_MY", [])),
                     "bpt": cfg["comtrade"].get("barrels_per_tonne", 7.33)}

    # --- trade finance -----------------------------------------------------------------------
    m["finance"] = {"sofr": last(sofr), "sofr_series": sofr[-260:], "irx": last(md.get("^IRX", []))}
    return deep

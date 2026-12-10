"""Génère les données de TEST (fictives) du mode hors ligne, au format exact des sources.

Elles servent aux tests et à l'aperçu du site sans réseau. Le site affiche un bandeau
« données de test fictives » dès que le mode hors ligne est utilisé.

    python tests/fixtures/make_market_fixtures.py
"""
from __future__ import annotations

import csv
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent / "market"
TODAY = date(2026, 12, 9)
rng = random.Random(42)


def business_days(start: date, end: date):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def walk(n, start, vol, drift=0.0, floor=1.0, mean=None, pull=0.0):
    """Marche aléatoire, ramenée vers `mean` si demandé (données de test plausibles)."""
    x, out = start, []
    for _ in range(n):
        x = x * math.exp(drift + vol * rng.gauss(0, 1))
        if mean is not None:
            x += pull * (mean - x)
        x = max(floor, x)
        out.append(x)
    return out


def eia(rows, units):
    return {"response": {"total": len(rows), "dateFormat": "YYYY-MM-DD", "data": [
        {"period": p, "series": s, "value": v, "units": units} for p, s, v in rows]},
        "apiVersion": "2.1.x (données de test)"}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    days7 = list(business_days(TODAY - timedelta(days=7 * 365), TODAY - timedelta(days=2)))
    days = list(business_days(TODAY - timedelta(days=3 * 365), TODAY - timedelta(days=2)))
    brent7 = walk(len(days7), 64.0, 0.016, mean=78.0, pull=0.02)
    gap7 = walk(len(days7), 4.5, 0.03, floor=2.0, mean=4.5, pull=0.05)
    wti7 = [b - g for b, g in zip(brent7, gap7)]
    brent, wti = brent7[-len(days):], wti7[-len(days):]
    rows = []
    for i, (d, b, w) in enumerate(zip(days7, brent7, wti7)):
        if d == date(2020, 4, 20):
            w = -36.98                                    # le jour où le WTI spot est passé sous zéro
        rows.append((d.isoformat(), "RBRTE", round(b, 2) if i % 97 else str(round(b, 2))))
        rows.append((d.isoformat(), "RWTC", round(w, 2) if i != 5 else None))
    (OUT / "eia_spot.json").write_text(json.dumps(eia(rows, "$/BBL")), encoding="utf-8")
    fut20 = []
    for d, w in zip(days7, wti7):
        if date(2019, 12, 1) <= d <= date(2024, 4, 30):
            for k in range(1, 5):
                fut20.append((d.isoformat(), f"RCLC{k}", round((w if d != date(2020, 4, 20) else -37.63) + 0.9 * (k - 1), 2)))
    (OUT / "eia_fut_2020.json").write_text(json.dumps(eia(fut20, "$/BBL")), encoding="utf-8")
    months21 = [f"{y}-{mo:02d}" for y in range(2005, 2027) for mo in range(1, 13) if f"{y}-{mo:02d}" <= "2026-11"]
    lvl = walk(len(months21), 55.0, 0.07, mean=75, pull=0.05)
    pl = []
    for i, (mth, b) in enumerate(zip(months21, lvl)):
        season = math.sin(2 * math.pi * (int(mth[5:]) - 2) / 12)
        pl += [(mth, "RBRTE", round(b, 2)), (mth, "RWTC", round(b - 4, 2)),
               (mth, "EER_EPMRU_PF4_Y35NY_DPG", round((b + 18 + 7 * season) / 42, 4)),
               (mth, "EER_EPD2DXL0_PF4_Y35NY_DPG", round((b + 28 - 5 * season) / 42, 4)),
               (mth, "EER_EPJK_PF4_RGC_DPG", round((b + 22) / 42, 4))]
    (OUT / "eia_prices_long.json").write_text(json.dumps(eia(pl, "$")), encoding="utf-8")

    fut = []
    for d, w in zip(days, wti):
        for k in range(1, 5):
            fut.append((d.isoformat(), f"RCLC{k}", round(w - 0.6 * (k - 1), 2)))
    (OUT / "eia_futures.json").write_text(json.dumps(eia(fut, "$/BBL")), encoding="utf-8")

    weeks, d = [], TODAY - timedelta(days=7 * 365)
    d -= timedelta(days=(d.weekday() - 4) % 7)
    while d <= TODAY - timedelta(days=5):
        weeks.append(d)
        d += timedelta(days=7)
    def seasonal(base, amp, noise, phase=0.0, trend=0.0):
        return [base + trend * i + amp * math.sin(2 * math.pi * (w.timetuple().tm_yday / 365.25 + phase)) + rng.gauss(0, noise)
                for i, w in enumerate(weeks)]
    series = {"WCESTUS1": seasonal(440000, 18000, 3500, 0.1), "W_EPC0_SAX_YCUOK_MBBL": seasonal(32000, 6000, 1200, 0.3),
              "WCSSTUS1": seasonal(560000, 0, 500, 0, -800), "WGTSTUS1": seasonal(228000, 12000, 2500, 0.05),
              "WDISTUS1": seasonal(122000, 9000, 2200, 0.6)}
    rows = [(w.isoformat(), s, round(v)) for s, vals in series.items() for w, v in zip(weeks, vals)]
    (OUT / "eia_stocks.json").write_text(json.dumps(eia(rows, "MBBL")), encoding="utf-8")
    util = seasonal(89.0, 3.0, 1.2, 0.2)
    (OUT / "eia_utilisation.json").write_text(json.dumps(eia(
        [(w.isoformat(), "WPULEUS3", round(min(v, 96.5), 1)) for w, v in zip(weeks, util)], "PERCENT")), encoding="utf-8")
    prod = [12000 + 2100 * i / len(weeks) + rng.gauss(0, 60) for i in range(len(weeks))]
    (OUT / "eia_production.json").write_text(json.dumps(eia(
        [(w.isoformat(), "WCRFPUS2", round(v)) for w, v in zip(weeks, prod)], "MBBL/D")), encoding="utf-8")

    fx = walk(len(days), 1.09, 0.004, floor=0.9)
    ng = walk(len(days), 3.0, 0.03, floor=1.5)
    with open(OUT / "yahoo_front.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["date", "CL=F", "BZ=F", "RB=F", "HO=F", "NG=F", "EURUSD=X"])
        for i, d in enumerate(days):
            b, w = brent[i], wti[i]
            rb = (w + 22 + 8 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365.25 - 1.2) + rng.gauss(0, 1.5)) / 42
            ho = (w + 32 + 6 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365.25 + 1.5) + rng.gauss(0, 1.5)) / 42
            wr.writerow([d.isoformat(), round(w, 2), round(b + 0.3, 2), round(rb, 4), round(ho, 4), round(ng[i], 3), round(fx[i], 4)])

    codes = "FGHJKMNQUVXZ"
    with open(OUT / "yahoo_curves.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["symbol", "date", "close"])
        for root, first, m1, slope in (("CL", (2027, 1), wti[-1], -0.55), ("BZ", (2027, 2), brent[-1] + 0.3, -0.48)):
            y, m = first
            for k in range(26):
                px = m1 + slope * k + 0.012 * k * k
                if not (root == "CL" and k == 17):          # une échéance absente : elle doit être sautée
                    wr.writerow([f"{root}{codes[m - 1]}{y % 100:02d}.NYM", (TODAY - timedelta(days=1)).isoformat(), round(px, 2)])
                m += 1
                if m == 13:
                    y, m = y + 1, 1

    # --- V1 : marchés liés, commerce, rendements, STEO, positions -----------------------------
    mk = {"^OVX": walk(len(days), 38.0, 0.04, floor=15, mean=38, pull=0.05),
          "DX-Y.NYB": walk(len(days), 104.0, 0.004, floor=80),
          "^GSPC": walk(len(days), 5800.0, 0.01, drift=0.0003, floor=1000),
          "GC=F": walk(len(days), 2600.0, 0.009, drift=0.0003, floor=500),
          "HG=F": walk(len(days), 4.3, 0.013, floor=1),
          "^IRX": walk(len(days), 4.3, 0.01, floor=0.1, mean=4.2, pull=0.05),
          "TTF=F": walk(len(days), 35.0, 0.03, floor=8, mean=40, pull=0.03)}
    # Les actions suivent en partie le Brent (bêta), le reste est propre à chaque entreprise
    br = [math.log(b1 / b0) for b0, b1 in zip(brent, brent[1:])]
    eqs = {"XOM": (110, 0.5), "CVX": (150, 0.5), "SHEL": (70, 0.45), "TTE": (60, 0.45), "BP": (35, 0.5), "EQNR": (25, 0.55),
           "2222.SR": (28, 0.2), "PBR": (14, 0.6), "OXY": (55, 0.9), "VLO": (140, 0.2), "MPC": (160, 0.2), "PSX": (130, 0.2),
           "FRO": (22, 0.3), "DHT": (11, 0.25), "STNG": (55, 0.3), "SLB": (45, 0.6)}
    with open(OUT / "yahoo_equities.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["date", *eqs])
        lv = {k: v[0] for k, v in eqs.items()}
        for i, d in enumerate(days):
            if i:
                for k, (_, b) in eqs.items():
                    lv[k] *= math.exp(b * br[i - 1] + rng.gauss(0, 0.012))
            wr.writerow([d.isoformat(), *(round(lv[k], 2) for k in eqs)])
    with open(OUT / "yahoo_markets.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["date", *mk])
        for i, d in enumerate(days):
            wr.writerow([d.isoformat(), *(round(mk[k][i], 4) for k in mk)])

    trade = []
    for i, w in enumerate(weeks[-160:]):
        imp, exp = 6200 + rng.gauss(0, 350), 3900 + rng.gauss(0, 400)
        trade += [(w.isoformat(), "WCRIMUS2", round(imp)), (w.isoformat(), "WCREXUS2", round(exp)),
                  (w.isoformat(), "WCRNTUS2", round(imp - exp))]
    (OUT / "eia_trade.json").write_text(json.dumps(eia(trade, "MBBL/D")), encoding="utf-8")

    ym = [f"{y}-{m:02d}" for y in range(2024, 2027) for m in range(1, 13)][-27:]   # jusqu'à septembre 2026
    ym = [x for x in ym if x <= "2026-09"]
    ylds = {"MGFRYUS3": 45.0, "MDIRYUS3": 30.5, "MKJRYUS3": 11.0, "MRERYUS3": 2.1, "MCKRYUS3": 4.4,
            "MAPRYUS3": 2.5, "MSGRYUS3": 3.8, "M_EPL0_YRY_NUS_PER": 3.0}
    (OUT / "eia_yields.json").write_text(json.dumps(eia(
        [(x, s, round(v + rng.gauss(0, 0.4), 1)) for x in ym for s, v in ylds.items()], "%")), encoding="utf-8")

    months = [f"{y}-{m:02d}" for y in range(2023, 2028) for m in range(1, 13) if f"{y}-{m:02d}" >= "2023-12"]
    base = {"PAPR_WORLD": 104.0, "PATC_WORLD": 104.6, "PAPR_OPEC": 32.0, "PAPR_NONOPEC": 72.0, "PAPR_OPECPLUS": 48.0,
            "COPR_OPECPLUS": 40.0, "COPR_OPEC": 27.0, "COPC_OPEC": 30.0, "COPS_OPEC": 2.5,
            "COPR_SA": 9.2, "COPR_RS": 9.3, "COPR_IZ": 4.2, "COPR_IR": 3.3, "COPR_KU": 2.5, "COPR_KZ": 1.8,
            "COPR_AG": 0.95, "COPR_MY": 0.38, "COPR_LY": 1.2, "COPR_NI": 1.5, "COPR_VE": 0.9, "COPR_MX": 1.6, "COPR_MU": 0.8,
            "PAPR_US": 21.5, "PAPR_SA": 10.5, "PAPR_RS": 10.6, "PAPR_CA": 6.0, "PAPR_CH": 5.3, "PAPR_IZ": 4.4,
            "PAPR_TC": 4.0, "PAPR_BR": 4.0, "PAPR_IR": 4.6, "PAPR_KU": 2.7, "PAPR_KZ": 2.1, "PAPR_NO": 2.1,
            "PAPR_GY": 0.8, "PATC_OECD": 46.0, "PATC_NON_OECD": 58.5, "PATC_US": 20.6, "PATC_CH": 16.8,
            "PATC_IN": 5.7, "PATC_JA": 3.3, "BREPUUS": 82.0, "WTIPUUS": 78.0, "T3_STCHANGE_WORLD": 0.0}
    steo = []
    for i, x in enumerate(months):
        season = math.sin(2 * math.pi * (int(x[5:]) - 3) / 12)
        vals = {}
        for s, v in base.items():
            vals[s] = v * (1 + 0.004 * i / 12) + (0.6 * season if s == "PATC_WORLD" else 0) + rng.gauss(0, v * 0.004)
        vals["T3_STCHANGE_WORLD"] = vals["PATC_WORLD"] - vals["PAPR_WORLD"]
        for s, val in vals.items():
            steo.append({"period": x, "seriesId": s, "seriesDescription": s, "value": f"{val:.4f}",
                         "unit": "million barrels per day"})
    steo.append({"period": "2024-02", "seriesId": "PAPR_WORLD", "value": None, "unit": "million barrels per day"})
    (OUT / "eia_steo.json").write_text(json.dumps({"response": {"total": len(steo), "data": steo},
                                                   "apiVersion": "2.1.x (données de test)"}), encoding="utf-8")

    tuesdays, d = [], TODAY - timedelta(days=4 * 365)
    d += timedelta(days=(1 - d.weekday()) % 7)
    while d <= TODAY - timedelta(days=8):
        tuesdays.append(d)
        d += timedelta(days=7)

    def positions(n_oi, mm_l, mm_s):
        out, ml, ms = [], mm_l, mm_s
        for _ in tuesdays:
            ml, ms = max(1000, ml + rng.gauss(0, mm_l * 0.06)), max(1000, ms + rng.gauss(0, mm_s * 0.06))
            ml += 0.04 * (mm_l - ml)
            ms += 0.04 * (mm_s - ms)
            oi = n_oi + rng.gauss(0, n_oi * 0.02)
            out.append((round(oi), round(ml), round(ms), round(oi * 0.18), round(oi * 0.25), round(oi * 0.30), round(oi * 0.17)))
        return out
    cftc = []
    for code, name, args in (("067651", "WTI-PHYSICAL - NEW YORK MERCANTILE EXCHANGE", (1850000, 180000, 90000)),
                             ("111659", "GASOLINE RBOB - NEW YORK MERCANTILE EXCHANGE", (420000, 60000, 20000)),
                             ("022651", "NY HARBOR ULSD - NEW YORK MERCANTILE EXCHANGE", (330000, 40000, 35000))):
        for t, (oi, ml, ms, pl, ps, sl, ss) in zip(tuesdays, positions(*args)):
            cftc.append({"market_and_exchange_names": name, "report_date_as_yyyy_mm_dd": f"{t.isoformat()}T00:00:00.000",
                         "cftc_contract_market_code": code, "open_interest_all": str(oi),
                         "prod_merc_positions_long": str(pl), "prod_merc_positions_short": str(ps),
                         "swap_positions_long_all": str(sl), "swap__positions_short_all": str(ss),
                         "m_money_positions_long_all": str(ml), "m_money_positions_short_all": str(ms),
                         "m_money_positions_spread": "25000"})
    (OUT / "cftc_cot.json").write_text(json.dumps(cftc), encoding="utf-8")
    cols = ["Market_and_Exchange_Names", "As_of_Date_In_Form_YYMMDD", "As_of_Date_Form_MM/DD/YYYY", "Open_Interest_All",
            "Prod_Merc_Positions_Long_All", "Prod_Merc_Positions_Short_All", "Swap_Positions_Long_All",
            "Swap_Positions_Short_All", "Swap_Positions_Spread_All", "M_Money_Positions_Long_All",
            "M_Money_Positions_Short_All", "M_Money_Positions_Spread_All", "Open_Interest_Old"]
    with open(OUT / "ice_cot.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(cols)
        for name, args in (("ICE Brent Crude Futures - ICE Futures Europe", (3300000, 320000, 150000)),
                           ("ICE Gasoil Futures - ICE Futures Europe", (900000, 120000, 70000))):
            for t, (oi, ml, ms, pl, ps, sl, ss) in zip(tuesdays[:-3], positions(*args)):   # l'ICE publie avec retard
                wr.writerow([name, t.strftime("%y%m%d"), f"{t.month}/{t.day:02d}/{t.year}", oi, pl, ps, sl, ss, 0, ml, ms, 30000, oi])
            wr.writerow([name.replace("Futures -", "Futures and Options -"), "260101", "01/06/2026", 1, 1, 1, 1, 1, 1, 1, 1, 1, 1])

    # --- V2 : importations, Comtrade, SOFR, bulletin pétrolier ---------------------------------------
    origins = [("CTY_CA", "Canada", "HSO", 4000 * 30), ("CTY_MX", "Mexico", "HSO", 450 * 30), ("CTY_SA", "Saudi Arabia", "MED", 280 * 30),
               ("CTY_IQ", "Iraq", "MED", 200 * 30), ("CTY_BR", "Brazil", "LSW", 210 * 30), ("CTY_CO", "Colombia", "HSO", 230 * 30),
               ("CTY_GY", "Guyana", "LSW", 120 * 30), ("CTY_EC", "Ecuador", "HSO", 150 * 30)]
    imp = []
    for y in (2024, 2025, 2026):
        for mo in range(1, 13):
            if f"{y}-{mo:02d}" > "2026-09" or f"{y}-{mo:02d}" < "2024-10":
                continue
            for oid, name, g, kb in origins:
                imp.append({"period": f"{y}-{mo:02d}", "originId": oid, "originName": name, "originType": "CTY",
                            "destinationType": "US", "gradeId": g, "gradeName": {"HSO": "Heavy Sour", "MED": "Medium", "LSW": "Light Sweet"}[g],
                            "quantity": str(round(kb * (1 + rng.gauss(0, 0.08)))), "quantity-units": "thousand barrels"})
    (OUT / "eia_imports.json").write_text(json.dumps({"response": {"total": len(imp), "data": imp}}), encoding="utf-8")
    partners = {643: ("Russian Federation", "RUS"), 682: ("Saudi Arabia", "SAU"), 458: ("Malaysia", "MYS"), 368: ("Iraq", "IRQ"),
                512: ("Oman", "OMN"), 76: ("Brazil", "BRA"), 784: ("United Arab Emirates", "ARE"), 842: ("USA", "USA")}
    def rep(year, shares, total_mt):
        return {"count": len(shares), "data": [{"refYear": year, "period": str(year), "partnerCode": 0, "netWgt": total_mt * 1e9,
                                                 "primaryValue": total_mt * 5.5e8, "motCode": 0, "customsCode": "C00", "partner2Code": 0}] +
                [{"refYear": year, "period": str(year), "partnerCode": c, "netWgt": total_mt * s * 1e9, "primaryValue": total_mt * s * 5.5e8,
                  "motCode": 0, "customsCode": "C00", "partner2Code": 0} for c, s in shares.items()]}
    ct = {"partners": {"results": [{"PartnerCode": c, "PartnerDesc": n, "PartnerCodeIsoAlpha3": iso} for c, (n, iso) in partners.items()]},
          "reporters": {"156": rep(2025, {643: 0.19, 682: 0.14, 458: 0.12, 368: 0.11, 512: 0.07, 76: 0.07}, 579),
                        "699": rep(2025, {643: 0.35, 368: 0.2, 682: 0.14, 784: 0.09, 842: 0.04}, 263),
                        "392": rep(2025, {784: 0.42, 682: 0.39, 842: 0.05}, 115)}}
    (OUT / "comtrade.json").write_text(json.dumps(ct), encoding="utf-8")
    sofr = [{"effectiveDate": d.isoformat(), "type": "SOFR", "percentRate": round(3.9 + 0.3 * math.sin(i / 40), 2)}
            for i, d in enumerate(days[-260:])]
    (OUT / "sofr.json").write_text(json.dumps({"refRates": list(reversed(sofr))}), encoding="utf-8")
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = "Prices with taxes"
    ws = wb.create_sheet("Prices wo taxes")
    ws.append(["Consumer prices net of duties and taxes", "CTR", "EU_price_wo_tax_euro95", "EU_price_wo_tax_diesel",
               "CTR", "DE_price_wo_tax_euro95", "DE_price_wo_tax_diesel", "CTR", "FR_price_wo_tax_euro95",
               "FR_price_wo_tax_diesel"])
    ws.append([None, None, "Euro-super 95", "Gas oil automobile"])
    ws.append(["Date", None, "1000 l", "1000 l"])
    fxd = dict(zip([d.isoformat() for d in days], fx))
    bd = dict(zip([d.isoformat() for d in days], brent))
    monday = TODAY - timedelta(days=TODAY.weekday())
    weeks_b = []
    while monday >= TODAY - timedelta(days=3 * 365):
        weeks_b.append(monday)
        monday -= timedelta(days=7)
    for w in weeks_b:                      # du plus récent au plus ancien, comme le fichier de la Commission
        ks = [k for k in bd if (w - timedelta(days=7)).isoformat() < k <= w.isoformat()]
        be = sum(bd[k] / fxd[k] / 158.987 for k in ks) / len(ks) if ks else None
        if be is None:
            continue
        serial = (w - date(1899, 12, 30)).days
        ws.append([serial, "EU_", round((be + 0.30) * 1000, 2), round((be + 0.42) * 1000, 2), "DE_",
                   round((be + 0.33) * 1000, 2), round((be + 0.45) * 1000, 2), "FR_", round((be + 0.31) * 1000, 2),
                   round((be + 0.40 + rng.gauss(0, 0.01)) * 1000, 2)])
    ws.append([None, "The prices communicated by the Member States are the prices most frequently charged."])
    wb.save(OUT / "oil_bulletin.xlsx")

    (OUT / "carburants.json").write_text(json.dumps({"total_count": 1, "results": [
        {"gazole": 1.792, "n_gazole": 9104, "e10": 1.758, "n_e10": 7512, "sp95": 1.811, "n_sp95": 4321,
         "sp98": 1.869, "n_sp98": 8020}]}), encoding="utf-8")
    (OUT / "meta.json").write_text(json.dumps({"today": TODAY.isoformat(),
                                               "note": "Données de test fictives, générées par make_market_fixtures.py"}),
                                   encoding="utf-8")
    print("fixtures écrites dans", OUT)


if __name__ == "__main__":
    main()

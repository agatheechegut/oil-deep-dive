"""V1 : bilan offre-demande, positions, corrélations, flux, et leurs connecteurs."""
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from oil.compute import balance, correl, positions
from oil.reference import chokepoints
from oil.sources import cot, eia

ROOT = Path(__file__).resolve().parents[1]


# --- connecteurs ---------------------------------------------------------------------------
def test_eia_steo_uses_series_id_facet():
    ds = {"frequency": "monthly", "series": {"PAPR_WORLD": "x"}, "facet": "seriesId"}
    params = eia._params(ds, "2024-01", 0, "k")
    assert ("facets[seriesId][]", "PAPR_WORLD") in params
    pl = {"response": {"data": [{"period": "2027-01", "seriesId": "PAPR_WORLD", "value": "105.5"},
                                {"period": "2027-02", "seriesId": "PAPR_WORLD", "value": None}]}}
    assert eia.parse([pl], ["PAPR_WORLD"], "seriesId") == {"PAPR_WORLD": [("2027-01", 105.5)]}


def test_cot_normalizes_cftc_and_ice_rows_alike():
    cftc = {"report_date_as_yyyy_mm_dd": "2026-12-01T00:00:00.000", "open_interest_all": "1850112",
            "m_money_positions_long_all": "143915", "m_money_positions_short_all": "131953",
            "prod_merc_positions_long": "100", "prod_merc_positions_short": "300",
            "swap_positions_long_all": "50", "swap__positions_short_all": "20"}
    ice = {"As_of_Date_Form_MM/DD/YYYY": "1/13/2026", "Open_Interest_All": "3261805",
           "M_Money_Positions_Long_All": "362138", "M_Money_Positions_Short_All": "168772",
           "Swap_Positions_Short_All": "7", "Open_Interest_Old": "999"}
    a = cot.normalize(cftc, ("report_date_as_yyyy_mm_dd",))
    b = cot.normalize(ice, ("As_of_Date_Form_MM/DD/YYYY",))
    assert (a["date"], a["oi"], a["mm_long"], a["mm_short"], a["swap_short"]) == ("2026-12-01", 1850112, 143915, 131953, 20)
    assert (b["date"], b["oi"], b["mm_long"], b["swap_short"]) == ("2026-01-13", 3261805, 362138, 7)
    assert cot.normalize({"report_date_as_yyyy_mm_dd": "2026-12-01"}, ("report_date_as_yyyy_mm_dd",)) is None


def test_ice_csv_keeps_futures_only_rows():
    text = ("Market_and_Exchange_Names,As_of_Date_Form_MM/DD/YYYY,Open_Interest_All,M_Money_Positions_Long_All,M_Money_Positions_Short_All\n"
            "ICE Brent Crude Futures - ICE Futures Europe,11/03/2026,100,60,10\n"
            "ICE Brent Crude Futures and Options - ICE Futures Europe,11/03/2026,200,70,20\n"
            "ICE Cocoa Futures - ICE Futures Europe,11/03/2026,5,1,1\n")
    out = cot.parse_ice_csv(text, {"brent": "ICE Brent Crude Futures - ICE Futures Europe"})
    assert [(r["date"], r["oi"]) for r in out["brent"]] == [("2026-11-03", 100)]
    # Les fichiers 2023 et 2026 de l'ICE commencent par un BOM UTF-8
    raw = b"\xef\xbb\xbf" + text.encode("utf-8")
    for decoded in (raw.decode("utf-8"), raw.decode("latin-1")):
        got = cot.parse_ice_csv(decoded, {"brent": "ICE Brent Crude Futures - ICE Futures Europe"})
        assert len(got["brent"]) == 1


def test_ice_retries_when_served_html(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda s: None)

    class R:
        def __init__(self, text, ct):
            self.text, self.status_code, self.headers = text, 200, {"content-type": ct}

    class Client:
        def __init__(self):
            self.n = 0

        def get(self, url):
            self.n += 1
            if self.n == 1:
                return R("<html>Access denied</html>", "text/html; charset=utf-8")
            r = R("Market_and_Exchange_Names,As_of_Date_Form_MM/DD/YYYY\n", "text/csv")
            r.content = b"\xef\xbb\xbf" + r.text.encode()
            return r

    text, why = cot._get_csv(Client(), "u")
    assert text and text.startswith("Market_and_Exchange_Names")

    class Blocked(Client):
        def get(self, url):
            return R("<html>Access denied</html>", "text/html")
    text, why = cot._get_csv(Blocked(), "u")
    assert text is None and why == "HTTP 200, text/html"


# --- calculs -------------------------------------------------------------------------------
def test_positions_net_and_percentile():
    rows = [{"date": f"2026-0{i}-01", "oi": 1000, "mm_long": 100 + 10 * i, "mm_short": 50,
             "prod_long": 10, "prod_short": 40, "swap_long": 5, "swap_short": 1} for i in range(1, 6)]
    s = positions.summary(rows)
    assert s["mm_net"] == 100 and s["mm_net_change"] == 10           # 150 − 50 ; 100 − 90
    assert s["percentile"] == 100.0                                 # plus haute position des 5 semaines
    assert s["prod_net"] == -30 and s["mm_net_pct_oi"] == 10.0
    assert positions.percentile([1, 2, 3, 4], 2) == 50.0


def test_correlation_on_returns_not_levels():
    days = [f"2026-01-{d:02d}" for d in range(1, 31)]
    a = [(d, 100 * math.exp(0.01 * i + (0.02 if i % 2 else -0.02))) for i, d in enumerate(days)]
    same = [(d, 2 * v) for d, v in a]                                # mêmes rendements
    opposite = [(d, 1e4 / v) for d, v in a]                         # rendements opposés
    assert correl.last_corr(correl.returns(a), correl.returns(same), 20)[0] == pytest.approx(1.0)
    assert correl.last_corr(correl.returns(a), correl.returns(opposite), 20)[0] == pytest.approx(-1.0)
    steady = [(d, 100 * 1.01 ** i) for i, d in enumerate(days)]
    assert correl.realized_vol(steady, 20) == 0.0
    t = correl.table(a, {"x": ("X", same, "log")}, short=20, long=25)
    assert t["x"]["c_short"] == pytest.approx(1.0) and t["x"]["rolling"]


def test_balance_quarters_and_forecast_flag():
    months = [f"2026-{m:02d}" for m in range(1, 13)]
    steo = {"PAPR_WORLD": [(m, 100.0 + i) for i, m in enumerate(months)],
            "PATC_WORLD": [(m, 101.0 + i) for i, m in enumerate(months)],
            "PAPR_US": [(m, 20.0) for m in months], "PAPR_SA": [(m, 9.0) for m in months],
            "COPS_OPEC": [(m, 2.0) for m in months]}
    b = balance.build(steo, "2026-11")
    assert b["ref_month"] == "2026-10"
    assert [q["q"] for q in b["quarters"]] == ["T1 2026", "T2 2026", "T3 2026", "T4 2026"]
    assert all(q["balance"] == -1.0 for q in b["quarters"])
    assert [q["forecast"] for q in b["quarters"]] == [False, False, False, True]
    assert [p["name"] for p in b["producers"]] == ["États-Unis", "Arabie saoudite"]
    assert b["opec"]["spare_ref"] == 2.0


def test_chokepoints_reference_is_complete():
    c = chokepoints()
    assert c["quarters"][-1] == "3T26"
    h = {r["id"]: dict(r["values"]) for r in c["rows"]}
    for q in c["quarters"]:                        # brut + produits = total à l'arrondi près
        assert abs(h["hormuz_crude"][q] + h["hormuz_products"][q] - h["hormuz"][q]) <= 0.11
    assert h["hormuz"]["3T26"] == 9.1 and {b["id"] for b in c["bypass"]} == {"east_west", "adcop", "goreh_jask"}
    assert c["source"]["url"].startswith("https://www.eia.gov/")


# --- pipeline hors ligne ---------------------------------------------------------------------
def test_offline_market_has_v1_blocks():
    from oil import market
    m = market.build(offline=True)
    assert m["balance"]["quarters"] and m["balance"]["producers"]
    assert {"wti", "brent", "rbob", "ulsd", "gasoil"} <= set(m["positions"])
    assert {"dollar", "sp500", "gold", "copper", "ovx"} <= set(m["correlations"]["table"])
    assert m["correlations"]["rate"] and m["correlations"]["vol"]["ovx"]
    assert m["yields"]["items"] and m["trade"]["net"]
    assert all("last_trade" in p for p in m["curves"]["brent"]["points"])
    labels = " | ".join(d["label"] for d in m["datapoints"])
    assert "Ormuz" in labels and "money managers" in labels and "Solde mondial" in labels
    assert market.quarter_fr("T4 2026") == "4e trimestre 2026" and market.quarter_fr("1T26") == "1er trimestre 2026"
    json.dumps(m, ensure_ascii=False, default=str)


# --- outils du site (JavaScript) ------------------------------------------------------------
@pytest.mark.skipif(shutil.which("node") is None, reason="Node absent")
def test_tools_js_black76_and_tools():
    script = """
    const T = require(%r);
    const c = T.black76('call', 80, 80, 0.5, 0.3, 0.05), p = T.black76('put', 80, 80, 0.5, 0.3, 0.05);
    const c2 = T.black76('call', 85, 80, 0.25, 0.4, 0.04), p2 = T.black76('put', 85, 80, 0.25, 0.4, 0.04);
    const iv = T.impliedVol('call', c2.price, 85, 80, 0.25, 0.04);
    const kc = T.zeroCostCall(80, 72, 0.5, 0.35, 0.04);
    const pp = T.black76('put', 80, 72, 0.5, 0.35, 0.04).price, cc = T.black76('call', 80, kc, 0.5, 0.35, 0.04).price;
    const g = T.cargo({buyPrice: 80, buyDiff: -1, freight: 3, insurancePct: 0.1, lossPct: 0.2, other: 0.3,
                       rate: 0.06, days: 30, sellPrice: 86, sellDiff: 0.5, volume: 1e6});
    const k = T.carry({near: 70, far: 73, months: 6, rate: 0.05, storage: 0.4});
    console.log(JSON.stringify({c: c.price, p: p.price, parity: (c2.price - p2.price) - Math.exp(-0.04*0.25)*(85-80),
      iv, kc, gap: pp - cc, cd: c.delta, pd: p.delta, n0: T.N(0), n196: T.N(1.96),
      cargo: [g.buy, g.cost, g.margin], carry: k.profit, gpw: T.gpw([{yieldPct: 50, price: 100}, {yieldPct: 60, price: 50}]).value}));
    """ % str(ROOT / "site" / "tools.js")
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    # Référence : Black-76 à la monnaie, F = K = 80, T = 0,5, vol 30 %, r 5 % (calcul exact avec NormalDist)
    from statistics import NormalDist
    nd, d1 = NormalDist().cdf, 0.5 * 0.3 * math.sqrt(0.5)
    ref = math.exp(-0.025) * 80 * (nd(d1) - nd(-d1))
    assert out["c"] == pytest.approx(ref, abs=1e-5) and out["p"] == pytest.approx(out["c"], abs=1e-9)
    assert abs(out["parity"]) < 1e-9                      # parité call-put sur future
    assert out["iv"] == pytest.approx(0.4, abs=1e-6)
    assert abs(out["gap"]) < 1e-6 and out["kc"] > 80     # tunnel à prime nulle
    assert out["cd"] - out["pd"] == pytest.approx(math.exp(-0.025), abs=1e-7)   # delta call − delta put = e^(−rT)
    assert out["n0"] == pytest.approx(0.5, abs=1e-7) and out["n196"] == pytest.approx(0.9750, abs=1e-4)
    buy, cost, margin = out["cargo"]
    # coût = 79 + 3 + 79 × 6 % × 30/360 + 0,079 + 0,158 + 0,3
    assert buy == 79 and cost == pytest.approx(79 + 3 + 0.395 + 0.079 + 0.158 + 0.3) and margin == pytest.approx(86.5 - cost)
    assert out["carry"] == pytest.approx(3 - 70 * 0.05 * 0.5 - 2.4)
    assert out["gpw"] == pytest.approx(80.0)

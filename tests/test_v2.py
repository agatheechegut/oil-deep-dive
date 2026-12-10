"""V2 : mouvements, saisonnalité, transmission, entreprises, rejeux, risques, flux, connecteurs."""
import io
import json
import math
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from oil.compute import companies, flows, moves, replay, risk, seasonal, transmission
from oil.sources import comtrade, eia, rates

ROOT = Path(__file__).resolve().parents[1]


def _days(n, start=date(2025, 1, 1)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


# --- mouvements du jour ------------------------------------------------------------------------
def test_ols_recovers_known_betas():
    import random
    rng = random.Random(1)
    xs = [[rng.gauss(0, 1), rng.gauss(0, 1)] for _ in range(300)]
    y = [0.1 + 2 * a - 0.5 * b for a, b in xs]
    beta, r2 = moves.ols(xs, y)
    assert beta == pytest.approx([0.1, 2, -0.5], abs=1e-9) and r2 == pytest.approx(1.0)


def test_decompose_splits_market_and_own_move():
    import random
    rng = random.Random(7)
    days = _days(320)
    f = [100.0]
    for _ in days[1:]:
        f.append(f[-1] * math.exp(rng.gauss(0, 0.01)))
    fr = [math.log(b / a) for a, b in zip(f, f[1:])]
    brent = [80.0]
    for i, r in enumerate(fr):
        brent.append(brent[-1] * math.exp(0.5 * r + (0.03 if i == len(fr) - 1 else 0)))   # dernier jour : choc propre
    lv = list(zip(days, brent))
    out = moves.decompose(lv, {"x": ("Facteur", list(zip(days, f)), "log")}, [days[-1]])
    it = out[0]
    assert it["contrib"][0]["beta"] == pytest.approx(0.5, abs=1e-6)
    assert it["market"] + it["own"] == pytest.approx(it["move"], abs=0.011)
    assert abs(it["own"]) > abs(it["market"]) or abs(fr[-1]) > 0.02
    assert "propre au pétrole" in moves.sentence(it, lambda v, d=2: f"{v:.2f}", lambda v, d=2: f"{v:+.2f}")


def test_roll_days_and_day_change():
    s = [("2026-11-27", 80.0), ("2026-11-30", 81.0), ("2026-12-01", 79.0)]
    assert moves.roll_days(s, ["2026-11-30"]) == {"2026-12-01"}
    assert moves.day_change(s, "2026-12-01") == -2.0 and moves.day_change(s, "2026-11-27") is None
    it = {"roll": True, "price": 79.0, "move": -2.0}
    assert "change d'échéance" in moves.sentence(it, lambda v, d=2: str(v), lambda v, d=2: str(v))


# --- saisonnalité ------------------------------------------------------------------------------
def test_seasonality_by_month_and_cracks():
    s = [(f"{y}-{m:02d}", 100.0 * (1.1 if m == 3 else 1.0)) for y in (2023, 2024, 2025) for m in range(1, 13)]
    bm = seasonal.by_month(s, 2025)
    mar, apr = bm[2], bm[3]
    assert mar["mean"] == pytest.approx(10.0) and mar["up_pct"] == 100
    assert apr["mean"] == pytest.approx(-9.09, abs=0.01) and apr["current"] == pytest.approx(-9.09, abs=0.01)
    crack = seasonal.cracks_monthly([("2025-01", 2.5)], [("2025-01", 80.0)])
    assert crack == [("2025-01", 25.0)]                         # 42 × 2,5 − 80


def test_implied_ranges_are_lognormal():
    pts = [{"month": "2027-01", "price": 80.0, "last_trade": "2027-12-09", "symbol": "X"}]
    r = seasonal.implied_ranges(pts, 40.0, date(2026, 12, 9), offsets=(1,))[0]
    t, s = 365 / 365, 0.4
    mid = 80 * math.exp(-0.5 * s * s * t)
    assert r["median"] == pytest.approx(mid, abs=0.01)
    assert r["p68"][0] == pytest.approx(mid * math.exp(-s), abs=0.01) and r["p95"][1] == pytest.approx(mid * math.exp(1.96 * s), abs=0.01)


# --- transmission --------------------------------------------------------------------------------
def test_beta_and_lead_lag():
    import random
    rng = random.Random(3)
    days = _days(300)
    b = [100.0]
    for _ in days[1:]:
        b.append(b[-1] * math.exp(rng.gauss(0, 0.02)))
    rb = [math.log(y / x) for x, y in zip(b, b[1:])]
    o = [50.0]
    for i in range(1, len(days)):        # l'autre marché réagit avec un jour de retard
        o.append(o[-1] * math.exp(0.8 * (rb[i - 2] if i >= 2 else 0)))
    br, ot = list(zip(days, b)), list(zip(days, o))
    lags = {x["lag"]: x["corr"] for x in transmission.lead_lag(br, ot)}
    assert lags[1] == pytest.approx(1.0, abs=1e-6) and abs(lags[0]) < 0.3
    same = list(zip(days, [2 * x for x in b]))
    assert transmission.beta(br, same)["beta"] == pytest.approx(1.0)


def test_pass_through_detects_asymmetry():
    import random
    rng = random.Random(5)
    weeks = [(date(2023, 1, 2) + timedelta(days=7 * i)).isoformat() for i in range(160)]
    be, pump = [0.5], [1.0]
    for _ in weeks[1:]:
        d = rng.gauss(0, 0.02)
        be.append(be[-1] + d)
        pump.append(pump[-1] + (1.0 * d if d > 0 else 0.5 * d))   # hausse répercutée en entier, baisse à moitié
    pt = transmission.pass_through(list(zip(weeks, pump)), list(zip(weeks, be)))
    assert pt["up"][0] == pytest.approx(1.0, abs=1e-6) and pt["down"][0] == pytest.approx(0.5, abs=1e-6)
    eur = transmission.weekly_brent_eur([("2026-12-01", 80.0), ("2026-12-02", 82.0)], [("2026-12-01", 1.0), ("2026-12-02", 1.0)],
                                        ["2026-12-07"])
    assert eur == [("2026-12-07", round(81.0 / 158.987, 4))]


# --- entreprises, flux, risques, rejeux ---------------------------------------------------------------
def test_companies_and_traders_margin():
    days = _days(300)
    br = [(d, 80 * (1 + 0.01 * math.sin(i))) for i, d in enumerate(days)]
    eq = {"XOM": [(d, 100 * (1 + 0.01 * math.sin(i))) for i, d in enumerate(days)]}
    crack = [(d, 20 + math.cos(i)) for i, d in enumerate(days)]
    c = companies.build(eq, {"XOM": "ExxonMobil"}, br, crack)
    row = c["rows"][0]
    assert row["group"] == "Majors intégrées" and row["beta_brent"] == pytest.approx(1.0, abs=0.05)
    from oil.market_v2 import traders
    t = {(r["name"], r["period"]): r for r in traders()}
    # 2,7 Md$ / (6,6 Mb/j × 365) ≈ 1,12 $/b
    assert t[("Trafigura", "exercice clos fin sept. 2025")]["profit_per_bbl"] == pytest.approx(1.12, abs=0.01)


def test_us_imports_and_malaysia_check():
    rows = [{"period": f"2026-{m:02d}", "origin": o, "origin_id": o, "grade": g, "kbbl": kb}
            for m in range(1, 13) for o, g, kb in (("Canada", "Heavy Sour", 3100.0), ("Mexico", "Heavy Sour", 310.0))]
    u = flows.us_imports(rows)
    assert u["origins"][0]["name"] == "Canada" and u["origins"][1]["name"] == "Mexique"
    assert u["total_mbd"] == pytest.approx(3410 * 12 / 365 / 1000, abs=1e-3)
    world = {"156": {"year": 2025, "partners": [{"name": "Malaisie", "iso": "MYS", "mbd": 1.3}]}}
    mc = flows.malaysia_check(world, [("2025-01", 0.5), ("2025-02", 0.6)])
    assert mc["production_mbd"] == 0.55 and mc["ratio"] == pytest.approx(2.4, abs=0.05)


def test_hedge_ratio_and_aligned():
    days = _days(300)
    fut = [(d, 80 + math.sin(i / 3) * 5) for i, d in enumerate(days)]
    spot = [(d, 0.8 * v + 10) for d, v in fut]
    h = risk.hedge_ratio(spot, fut)
    assert h["ratio"] == pytest.approx(0.8) and h["effectiveness"] == pytest.approx(1.0)
    a = risk.aligned({"a": fut, "b": spot}, days=100)
    assert a["keys"] == ["a", "b"] and len(a["prices"]) == 101


def test_replay_window_and_events():
    s = [("2020-04-17", 18.27), ("2020-04-20", -36.98), ("2020-04-21", 8.91)]
    r = replay.build("wti_2020", {"wti_spot": ("WTI", s)}, {})
    st = r["stats"]["wti_spot"]
    assert st["low"] == ["2020-04-20", -36.98] and st["biggest_down"] == ["2020-04-20", -55.25]
    assert any(e["date"] == "2020-04-20" and e["source_url"].startswith("https://") for e in r["events"])
    for rid in replay.WINDOWS:
        for e in replay.events(rid):
            assert e["source_url"].startswith("https://") and e["title"] and e["date"]


# --- connecteurs -------------------------------------------------------------------------------------
def test_comtrade_parse_keeps_partner_rows_only():
    pl = {"data": [{"partnerCode": 0, "netWgt": 1e9, "refYear": 2025, "motCode": 0, "customsCode": "C00", "partner2Code": 0},
                   {"partnerCode": 643, "netWgt": 6e8, "primaryValue": 3e8, "refYear": 2025, "motCode": 0, "customsCode": "C00", "partner2Code": 0},
                   {"partnerCode": 643, "netWgt": 1e8, "refYear": 2025, "motCode": 2100, "customsCode": "C00", "partner2Code": 0}]}
    rows = comtrade.parse(pl)
    assert [(r["partner_code"], r["kg"]) for r in rows] == [(643, 6e8)]


def test_sofr_and_imports_parsers():
    assert rates.parse_sofr({"refRates": [{"effectiveDate": "2026-12-09", "percentRate": 3.91},
                                          {"effectiveDate": "2026-12-08", "percentRate": 3.9}]}) == [("2026-12-08", 3.9), ("2026-12-09", 3.91)]
    pl = {"response": {"data": [{"period": "2026-09", "originType": "CTY", "originName": "Canada", "originId": "CTY_CA",
                                 "gradeName": "Heavy Sour", "quantity": "120000"},
                                {"period": "2026-09", "originType": "REG", "originName": "Canada", "quantity": "1"}]}}
    assert eia.parse_imports([pl]) == [{"period": "2026-09", "origin": "Canada", "origin_id": "CTY_CA", "grade": "Heavy Sour", "kbbl": 120000.0}]


def test_oil_bulletin_parser_reads_excel_serial_dates():
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = "Prices with taxes"
    ws = wb.create_sheet("Prices wo taxes")
    ws.append(["titre", "CTR", "FR_price_wo_tax_diesel", "FR_price_wo_tax_euro95"])
    ws.append([None, None, "Gas oil"])
    ws.append(["Date", None, "1000 l"])
    ws.append([46363, "FR_", 1067.8, 943.5])           # 7 décembre 2026
    ws.append([46356, "FR_", 1070.0, None])
    ws.append([None, "note de bas de page"])
    buf = io.BytesIO()
    wb.save(buf)
    out = rates.parse_bulletin(buf.getvalue(), "Prices wo taxes", ["FR_price_wo_tax_diesel", "FR_price_wo_tax_euro95"])
    assert out["FR_price_wo_tax_diesel"] == [("2026-11-30", 1.07), ("2026-12-07", 1.0678)]
    assert out["FR_price_wo_tax_euro95"] == [("2026-12-07", 0.9435)]


# --- pipeline hors ligne ----------------------------------------------------------------------------
def test_offline_writes_deep_json(tmp_path):
    from oil import market
    m = market.build(offline=True)
    assert m["move"]["sentence"] and m["finance"]["sofr"]
    market.write(m, tmp_path)
    deep = json.loads((tmp_path / "deep.json").read_text(encoding="utf-8"))
    for k in ("moves", "seasonal", "transmission", "companies", "replays", "risk", "flows"):
        assert deep[k], k
    assert "deep" not in json.loads((tmp_path / "market.json").read_text(encoding="utf-8"))
    assert deep["replays"]["wti_2020"]["stats"]["wti_spot"]["low"][1] == -36.98
    assert deep["flows"]["world"]["156"]["reporter"] == "Chine"


# --- outils du site : VaR et financement ---------------------------------------------------------------
@pytest.mark.skipif(shutil.which("node") is None, reason="Node absent")
def test_tools_js_risk_and_finance():
    script = """
    const T = require(%r);
    const pnl = T.pnlSeries([[100, 100], [101, 101.5], [99, 98], [100, 99]], [1000, -1000]);
    const r = T.risk([-5, -1, 0, 1, 2, 3, -2, 4, -3, 1], 0.95);
    const f = T.finance({volume: 1e6, price: 80, days: 60, lcPct: 0.15, advancePct: 90, sofr: 4, spread: 1.5,
                         initialMargin: 8000, grossMargin: 1.5, hedgedPct: 100});
    console.log(JSON.stringify({pnl, v: r.varHist, es: r.es, q: T.quantile([1, 2, 3, 4, 5], 0.25),
      f: [f.lcFee, f.interest, f.equity, f.net, f.roe, f.marginCall(10)]}));
    """ % str(ROOT / "site" / "tools.js")
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out["pnl"] == [-500, 1500, 0]
    assert out["q"] == 2 and out["v"] == pytest.approx(4.1) and out["es"] == pytest.approx(5)
    lc, interest, equity, net, roe, call = out["f"]
    assert lc == pytest.approx(120000) and interest == pytest.approx(72e6 * 0.055 * 60 / 360)
    assert equity == pytest.approx(8e6 + 8e6) and net == pytest.approx(1.5e6 - lc - interest)
    assert roe == pytest.approx(net / equity * 6) and call == pytest.approx(1e7)

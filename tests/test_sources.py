"""Connecteurs : formats des réponses, sans réseau (transport simulé)."""
import json
from datetime import date

import httpx
import pandas as pd

from oil.paths import config
from oil.sources import carburants, eia, yahoo


def test_eia_parse_handles_text_and_null_values():
    pl = {"response": {"total": 3, "data": [
        {"period": "2026-12-01", "series": "RBRTE", "value": "80.5"},
        {"period": "2026-12-02", "series": "RBRTE", "value": None},
        {"period": "2026-12-01", "series": "OTHER", "value": 1}]}}
    assert eia.parse([pl], ["RBRTE"]) == {"RBRTE": [("2026-12-01", 80.5)]}


def test_eia_pages_and_reports_missing_series(monkeypatch):
    monkeypatch.setenv("EIA_API_KEY", "k")
    calls = []

    def h(req):
        off = int(req.url.params["offset"])
        calls.append(off)
        rows = [{"period": f"2026-01-{i + 1:02d}", "series": "RBRTE", "value": 70 + i} for i in range(3)] if off == 0 else \
               [{"period": "2026-02-01", "series": "RBRTE", "value": 99}]
        return httpx.Response(200, json={"response": {"total": eia.PAGE + 1, "data": rows}})
    ds = {"route": "petroleum/pri/spt", "frequency": "daily", "years": 1, "series": {"RBRTE": "Brent", "RWTC": "WTI"}}
    got = eia.fetch_dataset("spot", ds, config(), client=httpx.Client(transport=httpx.MockTransport(h)), today=date(2026, 12, 9))
    assert calls == [0, eia.PAGE]
    assert got.data["RBRTE"][-1] == ("2026-02-01", 99.0)
    assert got.status.status == "partiel" and "RWTC" in got.status.detail


def test_eia_without_key_is_an_error_not_a_crash(monkeypatch):
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    got = eia.fetch_dataset("spot", config()["eia"]["datasets"]["spot"], config())
    assert got.status.status == "erreur" and "EIA_API_KEY" in got.status.detail


def test_contract_symbols_roll_over_year():
    s = yahoo.contract_symbols("CL", "NYM", date(2026, 11, 15), 3)
    assert s == [("CLX26.NYM", "2026-11"), ("CLZ26.NYM", "2026-12"), ("CLF27.NYM", "2027-01")]


def test_yahoo_closes_multiindex():
    idx = pd.to_datetime(["2026-12-07", "2026-12-08"])
    cols = pd.MultiIndex.from_product([["Close", "Open"], ["CL=F", "BZ=F"]])
    df = pd.DataFrame([[70, 75, 0, 0], [71, None, 0, 0]], index=idx, columns=cols)
    out = yahoo._closes(df, ["CL=F", "BZ=F", "NG=F"])
    assert out["CL=F"] == [("2026-12-07", 70.0), ("2026-12-08", 71.0)]
    assert out["BZ=F"] == [("2026-12-07", 75.0)] and out["NG=F"] == []


def test_carburants_average_query_and_units():
    fields = {"gazole": "gazole_prix", "e10": "e10_prix"}
    seen = {}

    def h(req):
        seen["select"] = req.url.params["select"]
        return httpx.Response(200, json={"results": [{"gazole": 1789.0, "n_gazole": 9000, "e10": 1.75, "n_e10": 7000}]})
    cfg = dict(config())
    cfg["carburants"] = dict(cfg["carburants"], fields=fields)
    got = carburants.fetch(cfg, client=httpx.Client(transport=httpx.MockTransport(h)))
    assert "avg(gazole_prix) as gazole" in seen["select"]
    assert got.data == {"gazole": {"eur_l": 1.789, "stations": 9000}, "e10": {"eur_l": 1.75, "stations": 7000}}


def test_eia_stale_series_is_flagged(monkeypatch):
    monkeypatch.setenv("EIA_API_KEY", "k")
    rows = [{"period": "2024-04-05", "series": "RCLC1", "value": 86.9}]
    h = lambda req: httpx.Response(200, json={"response": {"total": 1, "data": rows}})
    ds = {"route": "petroleum/pri/fut", "frequency": "daily", "years": 1, "series": {"RCLC1": "WTI"}}
    got = eia.fetch_dataset("fut", ds, config(), client=httpx.Client(transport=httpx.MockTransport(h)), today=date(2026, 12, 9))
    assert got.status.status == "partiel" and "plus mises à jour" in got.status.detail


def test_curves_skip_expired_contracts(tmp_path):
    # BZF27 a expiré le 30 novembre 2026 : son dernier cours ne doit pas devenir le M1
    (tmp_path / "yahoo_curves.csv").write_text(
        "symbol,date,close\nBZF27.NYM,2026-11-30,95.0\nBZG27.NYM,2026-12-08,90.1\nBZH27.NYM,2026-12-08,88.2\n"
        "CLF27.NYM,2026-12-08,82.4\n", encoding="utf-8")
    got = yahoo.fetch_curves(config(), date(2026, 12, 2), offline_dir=tmp_path)
    assert [p["symbol"] for p in got.data["brent"]] == ["BZG27.NYM", "BZH27.NYM"]


def test_yahoo_missing_series_is_fetched_again(monkeypatch):
    import sys
    import types
    idx = pd.to_datetime(["2026-12-09", "2026-12-10"])

    def download(tickers, **kw):
        if isinstance(tickers, list):          # premier appel groupé : Yahoo oublie BZ=F
            cols = pd.MultiIndex.from_product([["Close"], tickers])
            return pd.DataFrame([[70.0 if t != "BZ=F" else None for t in tickers]] * 2, index=idx, columns=cols)
        return pd.DataFrame({"Close": [88.0, 89.0]}, index=idx)   # second essai, ticker seul
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=download))
    got = yahoo.fetch_front(config())
    assert got.data["BZ=F"] == [("2026-12-09", 88.0), ("2026-12-10", 89.0)]
    assert got.status.status == "ok"

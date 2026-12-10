"""Calculs de marché : chaque formule est testée sur des chiffres faits à la main."""
from datetime import date

import pytest

from oil.compute import calendar, curve, pump, spreads, stocks
from oil.compute.series import align, change_over


def test_cracks_formulas():
    c = spreads.cracks([("2026-12-01", 80.0)], [("2026-12-01", 2.5)], [("2026-12-01", 3.0)])
    assert c["essence"] == [("2026-12-01", 25.0)]          # 42 × 2,5 − 80
    assert c["diesel"] == [("2026-12-01", 46.0)]           # 42 × 3 − 80
    assert c["c321"] == [("2026-12-01", 32.0)]             # (2 × 105 + 126 − 240) / 3


def test_diff_and_align_only_common_dates():
    a = [("2026-12-01", 90.0), ("2026-12-02", 91.0)]
    b = [("2026-12-02", 85.0), ("2026-12-03", 86.0)]
    assert spreads.diff(a, b) == [("2026-12-02", 6.0)]
    assert len(align(a, b)) == 1


def test_change_over_uses_value_on_or_before():
    s = [("2026-11-30", 80.0), ("2026-12-04", 82.0), ("2026-12-07", 85.0)]
    assert change_over(s, 7) == 5.0


def test_curve_shape():
    pts = [{"symbol": f"S{i}", "month": f"2027-{i + 1:02d}", "price": 90 - i, "date": "2026-12-08"} for i in range(12)]
    m = curve.metrics(pts)
    assert (m["m1_m2"], m["m1_m6"], m["m1_m12"], m["shape"]) == (1, 5, 11, "backwardation")
    pts = [dict(p, price=80 + 0.5 * i) for i, p in enumerate(pts)]
    assert curve.metrics(pts)["shape"] == "contango"
    assert curve.metrics(pts[:3])["shape"] is None            # pas de M6 : pas de verdict


def test_curve_snapshot_one_row_per_day(tmp_path):
    p = tmp_path / "h.csv"
    m = {"date": "2026-12-08", "m1": 80, "m2": 79, "m6": 76, "m12": 73, "m1_m2": 1, "m1_m6": 4, "m1_m12": 7, "m1_symbol": "X"}
    curve.append_snapshot(p, "brent", m)
    curve.append_snapshot(p, "brent", dict(m, m1=81))          # même jour : remplacé, pas dupliqué
    h = curve.snapshot_history(p, "brent")
    assert len(h) == 1 and h[0]["m1"] == 81


def test_stocks_five_year_band():
    # données EIA : un vendredi par semaine ; on compare la même semaine ISO des cinq années précédentes
    s = [(date.fromisocalendar(y, 49, 5).isoformat(), 400.0 + y - 2020) for y in range(2020, 2027)]
    s.insert(-1, (date.fromisocalendar(2026, 48, 5).isoformat(), 410.0))
    lt = stocks.latest(s)
    assert lt["avg5"] == pytest.approx(403.0)                  # 2021..2025 → 401..405
    assert lt["dev"] == pytest.approx(3.0) and lt["change_week"] == pytest.approx(-4.0)


def test_pump_cascade_adds_up():
    c = pump.cascade(ttc=1.80, accise=0.6075, tva=0.20, brent_usd_bbl=80.0, eurusd=1.10)
    total = sum(s["eur_l"] for s in c["steps"])
    assert total == pytest.approx(1.80, abs=1e-3)
    brut = next(s for s in c["steps"] if s["key"] == "brut")["eur_l"]
    assert brut == pytest.approx(80 / 1.10 / 158.987, abs=1e-4)
    assert c["taxes_pct"] == pytest.approx(100 * (0.6075 + 0.30) / 1.80, abs=0.1)


@pytest.mark.parametrize("ym,expected", [((2027, 1), date(2026, 12, 21)),   # 25 déc. férié → 4 jours ouvrés avant
                                         ((2027, 2), date(2027, 1, 20)),    # lundi 25 janv. → mercredi 20
                                         ((2026, 8), date(2026, 7, 21))])   # samedi 25 juil. → 4 jours avant
def test_wti_expiry(ym, expected):
    assert calendar.wti_last_trade(*ym) == expected


def test_brent_expiry_last_uk_business_day():
    assert calendar.brent_last_trade(2027, 2) == date(2026, 12, 31)
    assert calendar.brent_last_trade(2027, 3) == date(2027, 1, 29)
    assert calendar.brent_last_trade(2026, 6) == date(2026, 4, 30)


def test_easter_and_holidays():
    assert calendar.easter(2026) == date(2026, 4, 5)
    assert date(2026, 11, 26) in calendar.us_holidays(2026)     # Thanksgiving
    assert date(2026, 12, 28) in calendar.uk_holidays(2026)     # Boxing Day reporté (samedi 26)


def test_upcoming_converts_new_york_time_to_paris():
    ev = [e for e in calendar.upcoming(date(2026, 12, 7), days=7) if "EIA" in e["name"]]
    assert ev and "16 h 30 à Paris" in ev[0]["time"]


def test_brent_wti_same_delivery_month():
    b = [{"symbol": "BZG27.NYM", "month": "2027-02", "price": 90.0, "date": "2026-12-09"},
         {"symbol": "BZH27.NYM", "month": "2027-03", "price": 88.0, "date": "2026-12-09"}]
    w = [{"symbol": "CLF27.NYM", "month": "2027-01", "price": 83.0, "date": "2026-12-09"},
         {"symbol": "CLG27.NYM", "month": "2027-02", "price": 82.5, "date": "2026-12-09"}]
    sm = spreads.same_month(b, w)
    assert (sm["month"], sm["spread"]) == ("2027-02", 7.5)      # février contre février, pas premier mois contre premier mois

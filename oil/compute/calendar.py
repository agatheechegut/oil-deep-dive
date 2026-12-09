"""Calendrier : publications hebdomadaires et mensuelles, expirations des futures.

Règles d'expiration (fiches contrats des bourses) :
- WTI (NYMEX) : la cotation s'arrête 3 jours ouvrés avant le 25 du mois précédant le mois
  de livraison ; si le 25 n'est pas ouvré, 4 jours ouvrés avant.
- Brent (ICE) : dernier jour ouvré du deuxième mois précédant le mois du contrat.
Jours fériés : liste principale des États-Unis (NYMEX) et d'Angleterre (ICE Futures Europe).
Les fermetures exceptionnelles ne sont pas connues du code : dates à confirmer sur le site
de la bourse.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

NY, PARIS = ZoneInfo("America/New_York"), ZoneInfo("Europe/Paris")
MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
             "octobre", "novembre", "décembre"]
DAYS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return date(y, month, day)


def _nth_weekday(y, m, weekday, n):
    d = date(y, m, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(y, m, weekday):
    d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed_us(d: date) -> date:
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


def us_holidays(y: int) -> set[date]:
    return {_observed_us(date(y, 1, 1)), _nth_weekday(y, 1, 0, 3), _nth_weekday(y, 2, 0, 3),
            easter(y) - timedelta(days=2), _last_weekday(y, 5, 0), _observed_us(date(y, 6, 19)),
            _observed_us(date(y, 7, 4)), _nth_weekday(y, 9, 0, 1), _nth_weekday(y, 11, 3, 4),
            _observed_us(date(y, 12, 25))}


def uk_holidays(y: int) -> set[date]:
    out = {easter(y) - timedelta(days=2), easter(y) + timedelta(days=1), _nth_weekday(y, 5, 0, 1),
           _last_weekday(y, 5, 0), _last_weekday(y, 8, 0)}
    ny = date(y, 1, 1)
    out.add(ny if ny.weekday() < 5 else ny + timedelta(days=7 - ny.weekday()))
    xmas, boxing = date(y, 12, 25), date(y, 12, 26)
    if xmas.weekday() == 5:
        out |= {date(y, 12, 27), date(y, 12, 28)}
    elif xmas.weekday() == 6:
        out |= {date(y, 12, 26), date(y, 12, 27)}
    elif xmas.weekday() == 4:
        out |= {xmas, date(y, 12, 28)}
    else:
        out |= {xmas, boxing}
    return out


def is_business(d: date, holidays) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year)


def business_days_before(d: date, n: int, holidays) -> date:
    while n:
        d -= timedelta(days=1)
        if is_business(d, holidays):
            n -= 1
    return d


def wti_last_trade(year: int, month: int) -> date:
    py, pm = (year - 1, 12) if month == 1 else (year, month - 1)
    d25 = date(py, pm, 25)
    return business_days_before(d25, 3 if is_business(d25, us_holidays) else 4, us_holidays)


def brent_last_trade(year: int, month: int) -> date:
    m, y = month - 2, year
    if m <= 0:
        m, y = m + 12, y - 1
    d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    while not is_business(d, uk_holidays):
        d -= timedelta(days=1)
    return d


def fr_date(d: date) -> str:
    return f"{DAYS_FR[d.weekday()]} {d.day} {MONTHS_FR[d.month - 1]} {d.year}"


def _ny_to_paris(d: date, hh: int, mm: int) -> str:
    return datetime.combine(d, time(hh, mm), NY).astimezone(PARIS).strftime("%H h %M")


WEEKLY = [  # (jour, heure NY ou None, nom, ce qu'on regarde, source)
    (1, (16, 30), "Stocks API (estimation privée)", "Première estimation des stocks américains", "American Petroleum Institute"),
    (2, (10, 30), "Rapport hebdomadaire de l'EIA (WPSR)", "Stocks, production, raffinage américains", "EIA"),
    (3, None, "Weekly Oil Bulletin", "Prix et taxes des carburants dans l'UE", "Commission européenne"),
    (4, None, "Note hebdomadaire DGEC", "Brent daté, cotations Rotterdam, marges, prix France", "DGEC"),
    (4, (13, 0), "Rig count Baker Hughes", "Nombre d'appareils de forage actifs", "Baker Hughes"),
    (4, (15, 30), "Rapport COT de la CFTC", "Positions des fonds et des industriels (au mardi)", "CFTC"),
]

MONTHLY = [
    {"name": "Base JODI-Oil", "when": "vers le 20 du mois", "what": "Production, demande, stocks et commerce par pays", "source": "JODI"},
    {"name": "Rapports mensuels OPEP, AIE et EIA (STEO)", "when": "vers le milieu du mois", "what": "Bilans et prévisions d'offre et de demande", "source": "OPEP, AIE, EIA"},
    {"name": "Prix officiels de vente Saudi Aramco", "when": "début de mois", "what": "Différentiels par région pour le mois suivant", "source": "Saudi Aramco"},
]


def upcoming(today: date, days: int = 21) -> list[dict]:
    out = []
    for i in range(days + 1):
        d = today + timedelta(days=i)
        for wd, hm, name, what, src in WEEKLY:
            if d.weekday() != wd:
                continue
            if hm and d in us_holidays(d.year):
                continue
            if not hm and (d.month, d.day) in ((12, 25), (1, 1)):   # publications européennes : jours fériés
                continue
            item = {"date": d.isoformat(), "date_fr": fr_date(d), "name": name, "what": what, "source": src,
                    "kind": "publication"}
            if hm:
                item["time"] = f"{hm[0]} h {hm[1]:02d} à New York, {_ny_to_paris(d, *hm)} à Paris"
            out.append(item)
    for y, m in _next_months(today, 4):
        for name, fn, code in (("WTI", wti_last_trade, "CL"), ("Brent", brent_last_trade, "BZ")):
            d = fn(y, m)
            if today <= d <= today + timedelta(days=days + 40):
                out.append({"date": d.isoformat(), "date_fr": fr_date(d), "kind": "expiration",
                            "name": f"Expiration du {name} {MONTHS_FR[m - 1]} {y}",
                            "what": "Dernier jour de cotation (date calculée, à confirmer sur le site de la bourse)",
                            "source": "NYMEX" if name == "WTI" else "ICE Futures Europe"})
    return sorted(out, key=lambda x: (x["date"], x["kind"] != "expiration"))


def _next_months(today: date, n: int):
    y, m = today.year, today.month
    for _ in range(n):
        m += 1
        if m == 13:
            y, m = y + 1, 1
        yield y, m

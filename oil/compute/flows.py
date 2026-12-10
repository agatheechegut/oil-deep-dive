"""Qui achète à qui : importations américaines par origine (EIA) et grands importateurs (UN Comtrade)."""
from __future__ import annotations

import calendar

NAMES_FR = {
    "Mexico": "Mexique", "Saudi Arabia": "Arabie saoudite", "Iraq": "Irak", "Brazil": "Brésil", "Colombia": "Colombie",
    "Ecuador": "Équateur", "Libya": "Libye", "Norway": "Norvège", "United Kingdom": "Royaume-Uni",
    "Russian Federation": "Russie", "Russia": "Russie", "United Arab Emirates": "Émirats arabes unis",
    "Malaysia": "Malaisie", "Kuwait": "Koweït", "Argentina": "Argentine", "USA": "États-Unis",
    "United States": "États-Unis", "United States of America": "États-Unis", "Indonesia": "Indonésie",
    "Egypt": "Égypte", "Algeria": "Algérie", "Cameroon": "Cameroun", "Equatorial Guinea": "Guinée équatoriale",
    "Azerbaijan": "Azerbaïdjan", "Australia": "Australie", "China": "Chine", "Thailand": "Thaïlande",
    "Netherlands": "Pays-Bas", "Spain": "Espagne", "Germany": "Allemagne", "Italy": "Italie", "Türkiye": "Turquie",
    "Turkey": "Turquie", "Iran": "Iran", "Iran (Islamic Rep. of)": "Iran", "Venezuela": "Venezuela",
    "Venezuela (Bolivarian Rep. of)": "Venezuela", "Congo": "Congo", "Dem. Rep. of the Congo": "RD Congo",
    "Chad": "Tchad", "Trinidad and Tobago": "Trinité-et-Tobago", "Guatemala": "Guatemala", "Peru": "Pérou",
    "Brunei Darussalam": "Brunei", "Viet Nam": "Viêt Nam", "Rep. of Korea": "Corée du Sud", "Japan": "Japon",
    "India": "Inde", "Singapore": "Singapour", "Senegal": "Sénégal", "South Sudan": "Soudan du Sud",
    "Côte d'Ivoire": "Côte d'Ivoire", "Kazakhstan": "Kazakhstan", "Nigeria": "Nigeria", "Angola": "Angola",
    "Canada": "Canada", "Guyana": "Guyana", "Oman": "Oman", "Qatar": "Qatar", "Ghana": "Ghana", "Gabon": "Gabon",
}


def name_fr(name: str) -> str:
    return NAMES_FR.get(name, name)


GRADES_FR = {"Light Sweet": "léger peu soufré", "Light Sour": "léger soufré", "Medium": "moyen",
             "Heavy Sweet": "lourd peu soufré", "Heavy Sour": "lourd soufré"}


def us_imports(rows: list[dict], top: int = 12) -> dict | None:
    """Douze derniers mois : Mb/j par pays et par qualité ; série mensuelle des cinq premiers pays."""
    if not rows:
        return None
    months = sorted({r["period"] for r in rows})
    last12 = months[-12:]
    days = sum(calendar.monthrange(int(m[:4]), int(m[5:]))[1] for m in last12)
    by_origin: dict[str, float] = {}
    by_grade: dict[str, float] = {}
    for r in rows:
        if r["period"] in last12:
            by_origin[r["origin"]] = by_origin.get(r["origin"], 0) + r["kbbl"]
            by_grade[r["grade"]] = by_grade.get(r["grade"], 0) + r["kbbl"]
    total = sum(by_origin.values())
    origins = [{"name": name_fr(k), "mbd": round(v / days / 1000, 3), "share": round(100 * v / total, 1)}
               for k, v in sorted(by_origin.items(), key=lambda x: -x[1])]
    grades = [{"name": GRADES_FR.get(k, k), "mbd": round(v / days / 1000, 3), "share": round(100 * v / total, 1)}
              for k, v in sorted(by_grade.items(), key=lambda x: -x[1])]
    top5 = [k for k, _ in sorted(by_origin.items(), key=lambda x: -x[1])[:5]]
    monthly = {}
    for name in top5:
        s = []
        for m in months:
            kb = sum(r["kbbl"] for r in rows if r["period"] == m and r["origin"] == name)
            s.append((m + "-01", round(kb / calendar.monthrange(int(m[:4]), int(m[5:]))[1] / 1000, 3)))
        monthly[name_fr(name)] = s
    return {"from": last12[0], "to": last12[-1], "total_mbd": round(total / days / 1000, 3),
            "origins": origins[:top], "others_mbd": round(sum(o["mbd"] for o in origins[top:]), 3),
            "grades": grades, "monthly": monthly}


def malaysia_check(world: dict, steo_my: list[tuple[str, float]]) -> dict | None:
    """Importations chinoises « de Malaisie » face à toute la production de brut malaisienne (EIA)."""
    cn = world.get("156")
    if not cn or not steo_my:
        return None
    my = next((p for p in cn["partners"] if p.get("iso") == "MYS" or p["name"].lower().startswith(("malaysia", "malaisie"))), None)
    vals = [v for d, v in steo_my if d[:4] == str(cn["year"])]
    if not my or not vals:
        return None
    prod = round(sum(vals) / len(vals), 3)
    return {"year": cn["year"], "imports_mbd": my["mbd"], "production_mbd": prod, "ratio": round(my["mbd"] / prod, 1)}

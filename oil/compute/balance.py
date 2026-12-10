"""Bilan offre-demande mondial à partir du Short-Term Energy Outlook (EIA).

Les séries STEO sont mensuelles, en millions de barils par jour, et vont au-delà d'aujourd'hui :
les mois à partir du mois en cours sont des prévisions de l'EIA. Le solde est production moins
consommation : positif, le monde stocke ; négatif, il puise dans ses stocks.
"""
from __future__ import annotations

from .series import Series

PRODUCERS = {"PAPR_US": "États-Unis", "PAPR_SA": "Arabie saoudite", "PAPR_RS": "Russie", "PAPR_CA": "Canada",
             "PAPR_CH": "Chine", "PAPR_IZ": "Irak", "PAPR_TC": "Émirats arabes unis", "PAPR_BR": "Brésil",
             "PAPR_IR": "Iran", "PAPR_KU": "Koweït", "PAPR_KZ": "Kazakhstan", "PAPR_NO": "Norvège",
             "PAPR_GY": "Guyana"}
OPEC_PLUS_CRUDE = {"COPR_SA": "Arabie saoudite", "COPR_RS": "Russie", "COPR_IZ": "Irak", "COPR_IR": "Iran",
                   "COPR_KU": "Koweït", "COPR_KZ": "Kazakhstan", "COPR_AG": "Algérie", "COPR_LY": "Libye",
                   "COPR_NI": "Nigeria", "COPR_VE": "Venezuela", "COPR_MX": "Mexique", "COPR_MU": "Oman"}
CONSUMERS = {"PATC_US": "États-Unis", "PATC_CH": "Chine", "PATC_IN": "Inde", "PATC_JA": "Japon",
             "PATC_OECD": "OCDE", "PATC_NON_OECD": "Hors OCDE"}


def quarter(ym: str) -> str:
    return f"T{(int(ym[5:7]) - 1) // 3 + 1} {ym[:4]}"


def averages(s: Series, by: str = "quarter") -> list[tuple[str, float, int]]:
    """Moyennes trimestrielles ou annuelles d'une série mensuelle : (période, moyenne, nb de mois)."""
    groups: dict[str, list[float]] = {}
    order: list[str] = []
    for ym, v in s:
        k = quarter(ym) if by == "quarter" else ym[:4]
        if k not in groups:
            groups[k], _ = [], order.append(k)
        groups[k].append(v)
    return [(k, round(sum(groups[k]) / len(groups[k]), 3), len(groups[k])) for k in order]


def at(s: Series, ym: str) -> float | None:
    return next((v for p, v in s if p[:7] == ym), None)


def yoy(s: Series, ym: str) -> float | None:
    """Variation sur un an du mois `ym`."""
    v, p = at(s, ym), at(s, f"{int(ym[:4]) - 1}{ym[4:7]}")
    return None if v is None or p is None else round(v - p, 3)


def build(steo: dict[str, Series], today_ym: str) -> dict:
    prod, cons = steo.get("PAPR_WORLD", []), steo.get("PATC_WORLD", [])
    cons_map = dict(cons)
    bal = [(p, round(v - cons_map[p], 3)) for p, v in prod if p in cons_map]
    months = [p for p, _ in bal]
    hist = [p for p in months if p[:7] < today_ym]
    ref = hist[-1][:7] if hist else (months[-1][:7] if months else None)     # dernier mois non prévu

    q_prod, q_cons = dict((k, v) for k, v, _ in averages(prod)), dict((k, v) for k, v, _ in averages(cons))
    quarters = []
    for k, v, n in averages(bal):
        quarters.append({"q": k, "prod": q_prod.get(k), "cons": q_cons.get(k), "balance": v, "months": n,
                         "forecast": any(quarter(p) == k and p[:7] >= today_ym for p in months)})

    def rank(ids: dict[str, str]) -> list[dict]:
        rows = []
        for sid, name in ids.items():
            s = steo.get(sid, [])
            if not s or ref is None:
                continue
            cur, last_fc = at(s, ref), s[-1]
            rows.append({"id": sid, "name": name, "value": cur, "yoy": yoy(s, ref),
                         "forecast_month": last_fc[0][:7], "forecast": last_fc[1]})
        return sorted([r for r in rows if r["value"] is not None], key=lambda r: -r["value"])

    spare = steo.get("COPS_OPEC", [])
    y_cons = {y: v for y, v, _ in averages(cons, "year")}
    return {
        "ref_month": ref, "forecast_from": today_ym,
        "world": {"prod": prod, "cons": cons, "balance": bal},
        "quarters": quarters,
        "annual": [{"y": y, "prod": p, "cons": y_cons.get(y), "months": n} for y, p, n in averages(prod, "year")],
        "opec": {"crude": steo.get("COPR_OPEC", []), "capacity": steo.get("COPC_OPEC", []), "spare": spare,
                 "opecplus_crude": steo.get("COPR_OPECPLUS", []),
                 "spare_ref": at(spare, ref) if ref else None},
        "producers": rank(PRODUCERS), "opecplus": rank(OPEC_PLUS_CRUDE), "consumers": rank(CONSUMERS),
        "price_forecast": {"brent": steo.get("BREPUUS", []), "wti": steo.get("WTIPUUS", [])},
    }

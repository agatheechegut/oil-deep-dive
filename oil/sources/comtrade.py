"""UN Comtrade, API publique sans clé : importations de brut (SH 2709) par pays d'origine.

L'aperçu public renvoie au plus 500 lignes et limite le rythme des requêtes : une requête par
pays importateur, espacées de quelques secondes. Les données sont annuelles et déclarées par
l'importateur ; on prend la dernière année disponible (année précédente, sinon celle d'avant).
"""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

from ..compute.flows import NAMES_FR
from .base import Fetched, SourceStatus

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def parse(payload: dict) -> list[dict]:
    """Lignes agrégées (tous modes de transport, toutes procédures) par partenaire, hors total monde."""
    out = []
    for r in payload.get("data") or []:
        if r.get("partnerCode") in (0, None):
            continue
        if r.get("motCode", 0) not in (0, None) or str(r.get("customsCode", "C00")) not in ("C00", "None") \
                or r.get("partner2Code", 0) not in (0, None):
            continue
        kg = r.get("netWgt") or r.get("qty")
        out.append({"partner_code": int(r["partnerCode"]), "kg": float(kg) if kg else None,
                    "usd": float(r["primaryValue"]) if r.get("primaryValue") is not None else None,
                    "year": int(r.get("refYear") or r.get("period") or 0)})
    return out


def partner_names(payload: dict) -> dict[int, tuple[str, str]]:
    return {int(p["PartnerCode"]): (p.get("PartnerDesc") or p.get("text") or str(p["PartnerCode"]),
                                    p.get("PartnerCodeIsoAlpha3") or "")
            for p in payload.get("results", []) if p.get("PartnerCode") is not None}


def fetch(cfg: dict, today: date, offline_dir: Path | None = None, client=None, pause: float = 2.5) -> Fetched:
    c = cfg["comtrade"]
    st = SourceStatus(id="comtrade", label="UN Comtrade, importations de brut par pays d'origine (SH 2709)",
                      url=c["page_url"], status="test" if offline_dir else "ok", optional=True)
    out: dict[str, dict] = {}
    missing = []
    try:
        if offline_dir is not None:
            raw = json.loads((offline_dir / "comtrade.json").read_text(encoding="utf-8"))
            names = partner_names(raw["partners"])
            per_rep = {int(k): v for k, v in raw["reporters"].items()}
        else:
            import httpx
            client = client or httpx.Client(timeout=60, headers={"User-Agent": UA})
            try:
                names = partner_names(client.get(c["partners_url"]).json())
            except Exception:
                names = {}
            per_rep = {}
            for code in c["reporters"]:
                for year in (today.year - 1, today.year - 2):
                    time.sleep(pause)
                    pl = None
                    for _ in range(3):     # l'aperçu public renvoie parfois une erreur de rythme : on réessaie
                        try:
                            r = client.get(c["url"], params={"reporterCode": code, "period": year, "flowCode": "M",
                                                            "cmdCode": c["cmd"]})
                            if r.status_code == 200:
                                pl = r.json()
                                break
                        except Exception:
                            pass
                        time.sleep(pause * 2)
                    if pl and parse(pl):
                        per_rep[int(code)] = pl
                        break
        bpt = float(c.get("barrels_per_tonne", 7.33))
        for code, label in c["reporters"].items():
            pl = per_rep.get(int(code))
            rows = parse(pl) if pl else []
            if not rows:
                missing.append(label)
                continue
            year = max(r["year"] for r in rows)
            rows = [r for r in rows if r["year"] == year and r["kg"]]
            total_t = sum(r["kg"] for r in rows) / 1000
            partners = []
            for r in sorted(rows, key=lambda r: -r["kg"]):
                name, iso = names.get(r["partner_code"], (str(r["partner_code"]), ""))
                name = NAMES_FR.get(name, name)
                t_ = r["kg"] / 1000
                partners.append({"name": name, "iso": iso, "code": r["partner_code"], "mt": round(t_ / 1e6, 3),
                                 "mbd": round(t_ * bpt / 365 / 1e6, 3), "share": round(100 * t_ / total_t, 1),
                                 "usd_bn": round(r["usd"] / 1e9, 2) if r["usd"] else None})
            out[str(code)] = {"reporter": label, "year": year, "total_mt": round(total_t / 1e6, 2),
                              "total_mbd": round(total_t * bpt / 365 / 1e6, 2), "partners": partners}
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})
    years = [v["year"] for v in out.values()]
    st.last_period = str(max(years)) if years else None
    if not out:
        st.fail("aucun pays importateur reçu")
    elif missing:
        st.status, st.detail = ("partiel" if st.status != "test" else "test"), f"pays sans données : {', '.join(missing)}"
    return Fetched(st, out)

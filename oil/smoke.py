"""Vérification des sources en conditions réelles, à lancer une fois sur ton PC ou dans GitHub Actions.

    python -m oil.smoke                              # interroge chaque source, écrit smoke-report.txt
    python -m oil.smoke --eia-facets petroleum/pri/fut   # liste les identifiants de séries d'une route EIA
    python -m oil.smoke --eia-facets steo                # idem pour le Short-Term Energy Outlook (facette seriesId)

Le rapport dit, pour chaque source, si elle répond, sa dernière date et un exemple de valeur.
Envoie-le si une ligne est en erreur : il suffit pour corriger la configuration.
"""
from __future__ import annotations

import argparse
import os
from datetime import date

from .paths import ROOT, config
from .sources import carburants, cot, dgec, eia, yahoo


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--eia-facets", metavar="ROUTE")
    a = p.parse_args(argv)
    cfg = config()
    if a.eia_facets:
        for sid, name in eia.list_series(a.eia_facets, cfg):
            print(f"{sid:<28} {name}")
        return
    lines = [f"Rapport de vérification du {date.today().isoformat()}"]

    def note(name, got, sample=""):
        s = got.status
        lines.append(f"{name:<22} {s.status:<8} dernière donnée : {s.last_period or '—':<12} {s.detail} {sample}".rstrip())

    for name, ds in cfg["eia"]["datasets"].items():
        got = eia.fetch_dataset(name, ds, cfg)
        sample = "; ".join(f"{k} = {v[-1][1]:g} ({v[-1][0]}, {len(v)} points)" for k, v in (got.data or {}).items() if v)
        note(f"EIA {name}", got, sample)
    got = yahoo.fetch_front(cfg)
    note("Yahoo premiers mois", got, "; ".join(f"{k} = {v[-1][1]:g}" for k, v in (got.data or {}).items() if v))
    got = yahoo.fetch_markets(cfg)
    note("Yahoo marchés liés", got, "; ".join(f"{k} = {v[-1][1]:g}" for k, v in (got.data or {}).items() if v))
    for label, fn in (("CFTC COT", cot.fetch_cftc), ("ICE COT", cot.fetch_ice)):
        got = fn(cfg, date.today())
        note(label, got, "; ".join(f"{k} : {len(v)} semaines, MM net {v[-1]['mm_long'] - v[-1]['mm_short']:,} au {v[-1]['date']}"
                                   for k, v in (got.data or {}).items() if v))
    got = yahoo.fetch_curves(cfg, date.today())
    note("Yahoo courbes", got, "; ".join(f"{k} : {len(v)} échéances, M1 {v[0]['symbol']} = {v[0]['price']:g}"
                                          for k, v in (got.data or {}).items() if v))
    got = carburants.fetch(cfg)
    note("Prix carburants", got, "; ".join(f"{k} = {v['eur_l']:g} €/L ({v['stations']} stations)" for k, v in (got.data or {}).items()))
    got = dgec.fetch_latest(cfg, date.today(), ROOT / ".cache" / "dgec")
    note("Note DGEC", got, (got.data or {}).get("url", ""))

    from .news.agents import collector
    lines.append(f"GDELT                  {len(collector.gdelt_candidates(cfg['news'], 3))} articles candidats")
    import feedparser
    for f in cfg["news"]["feeds"]:
        d = feedparser.parse(f["url"], agent=collector.UA)
        lines.append(f"Flux {f['name']:<17} HTTP {getattr(d, 'status', '?')}, {len(d.entries)} articles")
    keys = [k for k in ("EIA_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY") if os.environ.get(k)]
    lines.append(f"Clés présentes : {', '.join(keys) or 'aucune'}")
    report = "\n".join(lines)
    print(report)
    (ROOT / "smoke-report.txt").write_text(report + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

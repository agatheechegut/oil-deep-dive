"""Point d'entrée.

    python -m oil.run --offline              # données de test + news rejouées, sans réseau ni clé
    python -m oil.run --offline --to-site    # idem, écrit dans site/data pour prévisualiser le site
    python -m oil.run --data-only            # données de marché réelles, sans LLM (clé EIA_API_KEY)
    python -m oil.run                        # données réelles + news (EIA_API_KEY, GROQ_API_KEY)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import market
from .news import run_news
from .paths import CACHE, SITE_DATA


def main(argv=None) -> dict:
    p = argparse.ArgumentParser(description="Oil Deep Dive : données de marché et news vérifiées")
    p.add_argument("--offline", action="store_true", help="données de test fictives, aucun appel réseau")
    p.add_argument("--to-site", action="store_true", help="avec --offline : écrire dans site/data (aperçu)")
    p.add_argument("--data-only", action="store_true", help="données de marché seules, sans LLM")
    p.add_argument("--days", type=int, default=4)
    p.add_argument("--max-articles", type=int, default=12, help="plafond d'articles par run (quotas gratuits)")
    p.add_argument("--max-calls", type=int, default=None)
    p.add_argument("--max-events", type=int, default=3, help="événements analysés par IA ; les autres en brèves")
    a = p.parse_args(argv)
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass

    out = SITE_DATA if (not a.offline or a.to_site) else CACHE / "offline"
    m = market.build(offline=a.offline)
    alive = [s for s in m["sources"] if s["status"] in ("ok", "partiel", "test")]
    if not alive and (out / "market.json").exists():
        # Garde-fou : un passage où toutes les sources échouent n'efface pas les données publiées.
        print("[run] toutes les sources sont en erreur : market.json précédent conservé")
    else:
        market.write(m, out)
    bad = [s for s in m["sources"] if s["status"] in ("erreur", "partiel")]
    for s in m["sources"]:
        print(f"[source] {s['id']:<18} {s['status']:<8} {s['last_period'] or '':<12} {s['detail']}")
    log = {"updated": m["updated"], "mode": m["mode"], "sources_en_erreur": len(bad), "news": None}
    if not a.data_only and not a.offline and os.environ.get("GITHUB_EVENT_NAME") == "push":
        # Une modification du code republie les données, mais garde les news du dernier passage
        # planifié : les quotas gratuits des modèles sont réservés au passage quotidien.
        print("[run] passage déclenché par une modification du code : news non relancées")
        log["news_skipped"] = "passage déclenché par une modification du code"
        try:   # le journal des news du dernier passage reste lisible
            log["news"] = json.loads((out / "run.json").read_text(encoding="utf-8")).get("news")
        except (OSError, ValueError):
            pass
    elif not a.data_only:
        log["news"] = run_news.run(m["datapoints"], offline=a.offline, days=a.days, max_articles=a.max_articles,
                                   max_calls=a.max_calls, max_events=a.max_events, out=out)
        print("[llm] appels par fournisseur :", log["news"].get("llm_calls"))
        print(json.dumps(log["news"]["trace"], ensure_ascii=False, indent=1))
    (out / "run.json").write_text(json.dumps(log, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return log


if __name__ == "__main__":
    main()

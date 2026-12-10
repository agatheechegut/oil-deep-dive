"""Génère les articles FICTIFS et les réponses enregistrées des agents pour le mode hors ligne.

Le scénario teste les garde-fous : un fait confirmé par deux origines, deux faits en source
unique, une citation inventée (raffinerie « Omega ») qui doit être rejetée, et un calcul
fait par code.

    python tests/fixtures/make_news_fixtures.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

OUT = Path(__file__).parent / "news"


def aid(url: str) -> str:
    return "A" + hashlib.sha1(url.encode()).hexdigest()[:10]


A = {"url": "https://news-a.example/zeta-terminal-fire", "title": "Fire halts loadings at Zeta export terminal (fictional)",
     "published": "2026-12-08T09:00:00+00:00", "feed": "Exemple fictif",
     "text": ("Crude loadings at the Zeta export terminal were halted on Monday after a fire damaged a pipeline, "
              "the operator said. The terminal ships about 450,000 barrels per day of medium sour crude to Asian "
              "refiners. Officials expect repairs to take at least two weeks. Traders said cash premiums for "
              "Middle East grades rose on the news, while refiners in Asia started looking for replacement cargoes. "
              "This article is a fictional example used to test the pipeline.")}
B = {"url": "https://wire-b.example/energy/zeta", "title": "Zeta terminal shut after blaze (fictional)",
     "published": "2026-12-08T12:30:00+00:00", "feed": "Exemple fictif",
     "text": ("Loadings at the Zeta export terminal were halted after the blaze, according to port officials. "
              "The Zeta export terminal, which handles 1,200,000 barrels per day of capacity, is one of the main "
              "outlets for crude in the region. No casualties were reported. Shipping agents said several tankers "
              "were waiting offshore. This article is a fictional example used to test the pipeline.")}
C = {"url": "https://blog-c.example/omega", "title": "Refinery margins in focus (fictional)",
     "published": "2026-12-07T08:00:00+00:00", "feed": "Exemple fictif",
     "text": ("European refining margins stayed firm this week as diesel inventories remained tight. Analysts "
              "pointed to maintenance at several plants and to strong demand for middle distillates ahead of winter. "
              "This article is a fictional example used to test the pipeline and does not mention any closure.")}
EVENT = "E-xx-zeta-export-terminal"


def write(agent: str, key: str, obj) -> None:
    p = OUT / "llm" / agent / f"{key}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "articles.json").write_text(json.dumps([A, B, C], ensure_ascii=False, indent=1), encoding="utf-8")
    a, b, c = aid(A["url"]), aid(B["url"]), aid(C["url"])
    zeta = "Zeta export terminal"
    write("extractor", a, {"facts": [
        {"claim": "Les chargements de brut au terminal d'exportation Zeta sont arrêtés depuis lundi après un incendie.",
         "quote": "Crude loadings at the Zeta export terminal were halted on Monday", "entities": [zeta],
         "modules": ["flux", "offre"], "country_iso": None, "impact": 3},
        {"claim": "Le terminal Zeta expédie environ 450 000 barils par jour de brut moyen soufré vers l'Asie.",
         "quote": "The terminal ships about 450,000 barrels per day of medium sour crude", "entities": [zeta],
         "modules": ["flux"], "country_iso": None, "impact": 2}]})
    write("extractor", b, {"facts": [
        {"claim": "Le terminal Zeta a une capacité de 1 200 000 barils par jour.",
         "quote": "which handles 1,200,000 barrels per day of capacity", "entities": [zeta],
         "modules": ["flux"], "country_iso": None}]})
    write("extractor", c, {"facts": [
        {"claim": "La raffinerie Omega fermera pendant six mois.", "quote": "the Omega refinery will close for six months",
         "entities": ["Omega refinery"], "modules": ["raffinage"], "country_iso": None}]})
    write("verifier", f"VERIF__{b}__0", {"results": [
        {"fact_id": "F1", "supports": True, "quote": "Loadings at the Zeta export terminal were halted after the blaze"},
        {"fact_id": "F2", "supports": False, "quote": None}]})
    write("verifier", f"VERIF__{a}__0", {"results": [{"fact_id": "F3", "supports": False, "quote": None}]})
    write("summarizer", EVENT, {"event_id": EVENT, "title": "Arrêt des chargements au terminal fictif Zeta",
                                "bullets": [
        "Les chargements de brut au terminal Zeta sont arrêtés depuis lundi après un incendie [F1]",
        "Selon une seule source, le terminal expédie environ 450 000 barils par jour vers l'Asie [F2]",
        "Selon une seule source, sa capacité est de 1 200 000 barils par jour [F3]"]})
    write("analyst", EVENT, {"event_id": EVENT, "impact_direction": "haussier", "horizon": "court terme", "confidence": 0.4,
                             "calculations": [{"id": "C1", "label": "Part de la capacité du terminal utilisée par les exportations",
                                               "formula": "450000 / 1200000 * 100", "unit": "%"}],
                             "sections": [
        {"key": "quoi", "title": "Ce qui s'est passé", "text": "Un incendie a arrêté les chargements de brut au terminal Zeta [F1]."},
        {"key": "ampleur", "title": "Ampleur", "text": "Le terminal expédie environ 450 000 b/j [F2], soit {C1} % de sa capacité déclarée [F3] [C1] ; ces deux chiffres viennent d'une seule source chacun."},
        {"key": "duree", "title": "Durée", "text": "Hypothèse : un arrêt de quelques semaines, faute d'information confirmée sur les réparations [F1]."},
        {"key": "substitution", "title": "Substitution", "text": "Hypothèse : les raffineurs asiatiques chercheront d'autres bruts moyens soufrés [F2]."},
        {"key": "prix_risque", "title": "Prix et risque", "text": "Hypothèse : un arrêt prolongé soutiendrait les bruts moyens soufrés. Indicateurs à suivre : la structure de la courbe du Brent [D9] et le crack 3-2-1 [D10]."}]})
    write("controller", EVENT, {"issues": []})
    print("fixtures news écrites dans", OUT)


if __name__ == "__main__":
    main()

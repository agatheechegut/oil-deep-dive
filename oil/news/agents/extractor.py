"""Agent 2 - Extracteur. Transforme un article en faits atomiques, chacun avec une citation exacte
et rattaché aux modules du site (prix, stocks, flux...)."""
from __future__ import annotations

from pydantic import BaseModel

from ..checks import extract_numbers, fix_scale_words, looks_english
from ..llm import LLM, ask
from ..models import Article, Fact

SYSTEM = """Tu es l'agent EXTRACTEUR d'un outil d'analyse du marché du pétrole.
À partir d'un article, liste les faits qui concernent l'offre, la demande, les prix, les stocks,
le transport, le raffinage, la géopolitique ou la régulation du pétrole et des produits pétroliers.
Règles strictes :
- 4 faits AU MAXIMUM, les plus importants pour le marché.
- Un fait = une affirmation atomique, TOUJOURS rédigée en français, neutre.
- `quote` = extrait COPIÉ MOT POUR MOT de l'article (langue d'origine), 5 à 25 mots,
  qui prouve le fait. Pas de paraphrase, pas de points de suspension.
- N'ajoute aucune information absente de l'article, aucun chiffre calculé.
- Unités : « million » se traduit « million », « billion » se traduit « milliard », « thousand » « millier ».
- `modules` = 1 à 3 clés parmi la liste fournie.
- `country_iso` = code ISO numérique à 3 chiffres du pays concerné, sinon null.
- `impact` = effet du fait sur le marché pétrolier dans les jours qui viennent :
  3 = direct (attaque, panne ou fermeture, décision de l'OPEP+, sanction, surprise sur les stocks, mouvement de prix) ;
  2 = notable (flux commerciaux, données publiées, contrat, acquisition d'un actif) ;
  1 = faible ; 0 = contexte : description d'une infrastructure ou d'un fonctionnement, rappel historique,
  article explicatif sans nouvelle. Un fait sans changement récent vaut 0 ou 1, jamais 2 ou 3.
- Si l'article ne concerne pas le marché pétrolier : {"facts": []}.
Format : {"facts":[{"claim":str,"quote":str,"entities":[str],"modules":[str],"country_iso":str|null,"impact":int}]}"""


class _RawFact(BaseModel):
    claim: str
    quote: str
    entities: list[str] = []
    modules: list[str] = []
    country_iso: str | None = None
    impact: int = 1


class _Out(BaseModel):
    facts: list[_RawFact]


def extract(llm: LLM, article: Article, modules: dict[str, str], start_idx: int) -> list[Fact]:
    mod_list = ", ".join(f"{k} ({v})" for k, v in modules.items())
    user = (f"KEY: {article.id}\nModules possibles : {mod_list}\n"
            f"Titre : {article.title}\nURL : {article.url}\n\nTexte :\n{article.text[:5000]}")
    out = ask(llm, "extractor", SYSTEM, user, _Out)
    if out and looks_english(" ".join(f.claim for f in out.facts)):
        out = ask(llm, "extractor", SYSTEM, user + "\n\nTes `claim` étaient en anglais : rédige-les en français "
                  "(les `quote` restent dans la langue de l'article).", _Out) or out
    if not out:
        return []
    facts = []
    for i, rf in enumerate(out.facts[:4]):
        mods = [m for m in rf.modules if m in modules][:3]
        facts.append(Fact(id=f"F{start_idx + i}", claim=fix_scale_words(rf.claim, rf.quote), quote=rf.quote,
                          article_id=article.id,
                          entities=rf.entities, modules=mods, country_iso=rf.country_iso,
                          impact=max(0, min(3, rf.impact)),
                          numbers=[f"{n:g}" for n in extract_numbers(rf.quote)]))
    return facts

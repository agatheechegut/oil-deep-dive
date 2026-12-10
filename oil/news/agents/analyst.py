"""Agent 5 - Analyste. Applique la grille en 5 questions, en s'appuyant sur les faits
vérifiés et sur la couche données. Tout calcul est demandé sous forme de formule et
exécuté par code (calc.safe_eval) : l'analyste ne fait jamais d'arithmétique lui-même."""
from __future__ import annotations

from pydantic import BaseModel

from ..calc import safe_eval
from ..checks import looks_english
from ..llm import LLM, ask
from ..models import Analysis, DataPoint, Event, Fact

SYSTEM = """Tu es l'agent ANALYSTE d'un desk de recherche sur le pétrole (recherche + risk management).
Tu reçois des faits vérifiés [Fx] tirés de l'actualité et des données de marché [Dx] calculées par code
(prix, courbe, spreads, cracks, stocks, prix à la pompe). Réponds à la grille, 1 à 3 phrases par section :
1. quoi — ce qui s'est passé et sur quel maillon (production, transport et détroits, raffinage, stocks,
   demande, politique). Uniquement des faits, chacun avec sa référence [Fx] ; jamais « Hypothèse ».
2. ampleur — les volumes en jeu, comparés à un ordre de grandeur pertinent (exportations du pays, capacité
   du terminal, stocks). Chiffres tirés des faits ou des données ; une comparaison passe par un calcul déclaré.
3. duree — combien de temps : ce que disent les faits, sinon une hypothèse explicite.
4. substitution — ce qui peut compenser le flux touché : stocks, capacité inutilisée, autres routes, autres
   qualités de brut, réserves stratégiques. Écris d'abord dans `flux_touche` ce qui est perturbé (route, origine,
   produit). Une alternative doit être DIFFÉRENTE du flux touché et ne pas être elle-même perturbée, menacée ou
   évitée d'après les faits. Chaque phrase cite le fait ou la donnée qui l'appuie ; sinon elle commence par
   « Hypothèse : ». Si rien ne l'établit, écris que les faits ne précisent pas d'alternative.
5. prix_risque — le canal de transmission vers les prix (Brent, spreads, cracks), qui est exposé,
   et l'indicateur [Dx] à surveiller.
Règles d'écriture :
- Un fait établi s'écrit à l'indicatif, avec sa référence. « Hypothèse : » ou le conditionnel sont réservés
  aux prévisions et aux effets probables (durée, substitution, prix), jamais à un fait.
- Un fait en source unique s'écrit « selon <média> » ; ne le dis jamais confirmé.
- Chaque chiffre vient d'un fait ou d'une donnée et porte sa référence ; recopie-le tel quel (virgule décimale).
  Aucun autre chiffre : ni ordre de grandeur connu, ni pourcentage calculé de tête.
- Les références s'écrivent toujours entre crochets : [F2], [D3].
- Pour un calcul, déclare-le dans `calculations` (formule avec des chiffres des faits ou des données)
  et écris {Cx} dans le texte : il sera exécuté par code. N'écris jamais le résultat toi-même.
Règles de raisonnement, vérifiées par le desk :
- Brut et produits raffinés sont deux marchés. Essence, diesel et kérosène ne vont pas dans les stocks de brut.
  Un problème de raffinerie pèse d'abord sur les cracks et le prix des produits, et réduit la demande de brut.
- Proportion : un événement local de quelques dizaines de milliers de barils par jour est négligeable à l'échelle
  du marché mondial. Dis-le au lieu d'inventer un effet.
- Sens des indicateurs : Brent − WTI s'élargit quand l'offre hors États-Unis se tend ou quand les exportations
  américaines sont contraintes ; une backwardation plus forte signale une tension immédiate ; des cracks
  en hausse signalent des produits rares par rapport au brut.
- Une donnée [Dx] ne se cite que si elle éclaire l'événement ; ne la présente jamais comme causée par lui.
- Un risque sur l'offre (attaques, menaces sur une route maritime, pannes, sanctions) est haussier pour le brut
  exposé, même sans volume chiffré : c'est une prime de risque, à écrire comme telle et au conditionnel.
- Ne réinterprète pas un fait : n'ajoute ni cause ni conséquence qu'il ne contient pas (moins de navires au mouillage
  ne veut pas dire moins de capacité ; un report de livraison n'est pas une perte de volume).
- Une substitution est une vraie alternative au flux touché (autre route, autre origine, stocks, capacité inutilisée).
  Un fait sans lien avec ce flux n'est pas une substitution, et ce que les faits décrivent comme perturbé non plus.
- Nomme chaque donnée par son libellé : la backwardation se lit sur l'écart M1 − M6 de la courbe ; « spot moins
  premier mois à terme » est la prime du physique sur le terme, pas la backwardation.
- Dans « quoi », un incident rapporté par plusieurs faits n'est décrit qu'une fois, avec toutes les références.
- Si l'événement n'a pas d'effet clair sur le marché du pétrole, impact_direction = "neutre" et explique pourquoi.
Format : {"event_id":str,"flux_touche":str,"calculations":[{"id":"C1","label":str,"formula":str,"unit":str}],
"sections":[{"key":str,"title":str,"text":str}],"impact_direction":"haussier|baissier|neutre",
"horizon":"court|moyen|long terme","confidence":float}"""


class Calc(BaseModel):
    id: str
    label: str
    formula: str
    unit: str = ""


class _Out(Analysis):
    calculations: list[Calc] = []


def analyse(llm: LLM, event: Event, facts: list[Fact], data: list[DataPoint],
            allowed: set[float], feedback: str = "",
            previous: Analysis | None = None) -> tuple[Analysis | None, list[DataPoint], list[str]]:
    flines = [f"[{f.id}] ({f.status.value}, {f.evidence[0].domain if f.evidence else '?'}) {f.claim} — « {f.quote} »"
              for f in facts]
    dlines = [f"[{d.id}] {d.label} = {d.value:g} {d.unit}" for d in data]
    user = (f"KEY: {event.id}\nÉvénement : {event.title}\n\nFaits :\n" + "\n".join(flines) +
            "\n\nDonnées :\n" + "\n".join(dlines))
    if feedback and previous:
        # Révision ciblée : réécrire tout l'avis ferait apparaître de nouvelles erreurs.
        prev = f"[flux_touche] {previous.flux_touche}\n" + "\n".join(f"[{s.key}] {s.text}" for s in previous.sections)
        user += (f"\n\nTa version précédente :\n{prev}\n\nLe contrôleur y a relevé :\n{feedback}\n"
                 "Corrige UNIQUEMENT ces passages : supprime la phrase fautive, ou réécris-la avec un appui "
                 "[Fx]/[Dx]. Garde tout le reste mot pour mot, ainsi que les mêmes clés de section.")
    elif feedback:
        user += f"\n\nCorrige ces problèmes relevés par le contrôleur :\n{feedback}"
    out = ask(llm, "analyst", SYSTEM, user, _Out)
    if out and looks_english(" ".join(s.text for s in out.sections)):
        out = ask(llm, "analyst", SYSTEM, user + "\n\nTa réponse précédente était en anglais. Rédige tout en français.",
                  _Out) or out
    if not out:
        return None, [], ["réponse de l'analyste invalide"]

    errors, computed = [], []
    for c in out.calculations:
        try:
            val = safe_eval(c.formula, allowed)
        except (ValueError, ZeroDivisionError, SyntaxError) as e:
            errors.append(f"{c.id} rejeté : {e}")
            continue
        val = round(val, 2)
        computed.append(DataPoint(id=c.id, label=c.label, value=val, unit=c.unit,
                                  source_url="", source_label="Calcul (code)", formula=c.formula))
        for s in out.sections:
            s.text = s.text.replace("{" + c.id + "}", f"{val:g}".replace(".", ","))
    analysis = Analysis(**out.model_dump(exclude={"calculations"}))
    return analysis, computed, errors

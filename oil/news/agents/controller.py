"""Agent 6 - Contrôleur qualité. Relit le résumé et l'analyse avant publication.

Contrôles par code : chaque chiffre existe dans une source autorisée ; chaque référence
[Fx]/[Dx]/[Cx] existe ; aucun fait rejeté n'est cité.
Contrôle LLM (critique, sur une autre famille de modèle que l'analyste) : seules les
« erreurs » (texte faux ou trompeur) bloquent ; les « remarques » sont gardées sans bloquer.
En cas d'échec : une révision est demandée à l'agent fautif, puis l'élément est retiré.
"""
from __future__ import annotations

from pydantic import BaseModel

from ..checks import numbers_grounded, refs_in, unknown_refs
from ..llm import LLM, ask
from ..models import Analysis, ControlReport, Fact, Status, Summary

SYSTEM = """Tu es l'agent CONTRÔLEUR, relecteur d'un desk de recherche matières premières.
On te donne des faits vérifiés [Fx], des données de marché [Dx] calculées par code, des calculs [Cx],
un résumé et une analyse. Les chiffres et les références ont déjà été vérifiés par code : ne les recalcule pas.
Le site affiche à côté de chaque fait son statut (« confirmé » ou « source unique ») : un fait en
source unique cité normalement n'est PAS un problème.

Classe ce que tu relèves en deux listes.
"erreurs" : uniquement ce qui rend le texte FAUX ou TROMPEUR pour un lecteur. Exemples :
- affirmation qu'aucun fait ni donnée cité ne soutient, ou fait réinterprété (cause ou conséquence ajoutée) ;
- prévision présentée comme certaine (sans « hypothèse », « pourrait », conditionnel) ;
- fait en source unique présenté explicitement comme confirmé ;
- erreur de raisonnement de marché : brut et produits raffinés confondus, sens d'un spread ou d'un crack
  inversé, effet sur le Brent sans commune mesure avec les volumes, donnée [Dx] présentée comme causée
  par l'événement ;
- conclusion de prix qui contredit le raisonnement (par exemple « neutre » face à une menace sur l'offre) ;
- « substitution » qui n'est pas une alternative au flux touché.
"remarques" : tout le reste (précision possible, nuance utile, formulation). Elles ne bloquent pas la publication.
Une précision possible, une nuance ou une formulation améliorable est une remarque. Ne relève ni le style
ni la longueur, ni l'écriture des nombres.
Écris chaque point en une phrase qui cite le passage visé.
Format : {"erreurs": [str], "remarques": [str]}  (listes vides si rien à signaler)"""


class _Critic(BaseModel):
    erreurs: list[str] = []
    remarques: list[str] = []
    issues: list[str] = []          # ancien format, accepté


def control(llm: LLM, event_id: str, summary: Summary | None, analysis: Analysis | None,
            facts: list[Fact], allowed_numbers: set[float], known_refs: set[str],
            data_lines: list[str] | None = None) -> ControlReport:
    rep = ControlReport(event_id=event_id, passed=True)
    rejected = {f.id for f in facts if f.status == Status.REJECTED}
    texts = []
    if summary:
        texts += summary.bullets
    if analysis:
        texts += [s.text for s in analysis.sections]

    for t in texts:
        rep.ungrounded_numbers += [f"{n:g}" for n in numbers_grounded(t, allowed_numbers)]
        rep.unknown_refs += unknown_refs(t, known_refs)
        rep.unknown_refs += [r for r in rejected if f"[{r}]" in t]
    if summary and any(not b.rstrip().endswith("]") for b in summary.bullets):
        rep.issues.append("une puce du résumé n'est pas sourcée")

    fl = "\n".join(f"[{f.id}] ({f.status.value}) {f.claim}" for f in facts if f.status != Status.REJECTED)
    body = "\n".join(texts)
    cited = refs_in(body)
    dl = "\n".join(l for l in (data_lines or []) if l[1:l.index("]")] in cited) or "(aucune)"
    critic = ask(llm, "controller", SYSTEM,
                 f"KEY: {event_id}\nFaits :\n{fl}\n\nDonnées et calculs :\n{dl}\n\nTexte à contrôler :\n{body}", _Critic)
    if critic is None:
        rep.issues.append("contrôle critique indisponible")
    else:
        rep.issues += critic.erreurs + critic.issues
        rep.notes += critic.remarques

    rep.ungrounded_numbers = list(dict.fromkeys(rep.ungrounded_numbers))
    rep.unknown_refs = list(dict.fromkeys(rep.unknown_refs))
    rep.passed = not (rep.ungrounded_numbers or rep.unknown_refs or rep.issues)
    rep.needs_human_review = True  # toujours : c'est ton nom sur l'analyse
    return rep


def feedback_text(rep: ControlReport) -> str:
    parts = []
    if rep.ungrounded_numbers:
        parts.append(f"Chiffres sans source : {', '.join(rep.ungrounded_numbers)}")
    if rep.unknown_refs:
        parts.append(f"Références inconnues ou rejetées : {', '.join(rep.unknown_refs)}")
    parts += rep.issues
    return "\n".join(f"- {p}" for p in parts)

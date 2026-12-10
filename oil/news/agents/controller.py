"""Agent 6 - Contrôleur qualité. Relit le résumé et l'analyse avant publication.

Contrôles par code : chaque chiffre existe dans une source autorisée ; chaque référence
[Fx]/[Dx]/[Cx] existe ; aucun fait rejeté n'est cité.
Contrôle LLM (critique) : affirmation non soutenue, extrapolation, ton non neutre,
confusion établi / hypothèse.
En cas d'échec : une révision est demandée à l'agent fautif, puis l'élément est retiré.
"""
from __future__ import annotations

from pydantic import BaseModel

from ..checks import numbers_grounded, refs_in, unknown_refs
from ..llm import LLM, ask
from ..models import Analysis, ControlReport, Fact, Status, Summary

SYSTEM = """Tu es l'agent CONTRÔLEUR, relecteur exigeant d'un desk de recherche.
On te donne des faits vérifiés [Fx], des données de marché [Dx] calculées par code, des calculs [Cx],
un résumé et une analyse. Les chiffres ont déjà été vérifiés par code : ne les recalcule pas.
Le site affiche à côté de chaque fait son statut (« confirmé » ou « source unique ») : un fait en
source unique cité normalement n'est PAS un problème.
Signale uniquement les VRAIS problèmes :
- affirmation non soutenue par les faits ou données cités ;
- prévision ou effet probable présenté comme certain, sans « hypothèse » ni conditionnel ;
- fait en source unique explicitement présenté comme confirmé ou certain ;
- erreur de raisonnement de marché : brut et produits raffinés confondus (des produits stockés comme du brut,
  par exemple), sens d'un spread ou d'un crack inversé, effet sur le Brent sans commune mesure avec les volumes,
  donnée [Dx] présentée comme causée par l'événement ;
- conclusion de prix qui ne découle pas du raisonnement.
Ne signale pas le style, la longueur, ni un fait établi écrit à l'indicatif avec sa référence.
Format : {"issues": [str]}  (liste vide si tout est correct)"""


class _Critic(BaseModel):
    issues: list[str]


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
        rep.issues += critic.issues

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

"""Agent 6 - Contrôleur qualité. Relit le résumé et l'analyse avant publication.

Contrôles par code : chaque chiffre existe dans une source autorisée ; chaque référence
[Fx]/[Dx]/[Cx] existe ; aucun fait rejeté n'est cité.
Contrôle LLM (critique, sur une autre famille de modèle que l'analyste) : seules les
« erreurs » (texte faux ou trompeur) bloquent ; les « remarques » sont gardées sans bloquer.
En cas d'échec : une révision est demandée à l'agent fautif, puis l'élément est retiré.
"""
from __future__ import annotations

import re

from pydantic import BaseModel
from rapidfuzz import fuzz

from ..checks import looks_english, normalize, numbers_grounded, refs_in, sentences, unknown_refs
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
Question SUBSTITUTION, à trancher à part : la section « substitution » propose-t-elle comme alternative
quelque chose que les faits décrivent comme perturbé, menacé ou évité, ou qui n'est pas une alternative au
flux touché ? Si oui : "substitution_ok": false, recopie mot pour mot la phrase fautive dans
"substitution_passage" et explique en une phrase dans "substitution_raison".
"remarques" : tout le reste (précision possible, nuance utile, formulation). Elles ne bloquent pas la publication.
Une précision possible, une nuance ou une formulation améliorable est une remarque. Ne relève ni le style
ni la longueur, ni l'écriture des nombres.
Écris chaque point en français, en une phrase qui cite entre « » le passage visé, recopié mot pour mot.
Format : {"erreurs": [str], "remarques": [str], "substitution_ok": bool, "substitution_passage": str,
"substitution_raison": str}  (listes vides si rien à signaler)"""


class _Critic(BaseModel):
    erreurs: list[str] = []
    remarques: list[str] = []
    substitution_ok: bool = True
    substitution_passage: str = ""
    substitution_raison: str = ""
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
        rep.issues.append(UNSOURCED)
    if analysis and looks_english(" ".join(s.text for s in analysis.sections)):
        rep.issues.append(ENGLISH)

    if analysis:
        rep.issues += [f"{SUBST_PREFIX}« {s} » : ni fait, ni donnée, ni hypothèse annoncée"
                       for s in unsupported_substitution(analysis)]
        rep.issues += [f"« {s} » : « spot moins premier mois » est la prime du physique, pas la pente de la courbe"
                       for s in misnamed_curve(analysis, data_lines or [])]
    fl = "\n".join(f"[{f.id}] ({f.status.value}) {f.claim}" for f in facts if f.status != Status.REJECTED)
    body = "\n".join(texts)
    if analysis and analysis.flux_touche:
        body = f"Flux touché selon l'analyste : {analysis.flux_touche}\n{body}"
    cited = refs_in(body)
    dl = "\n".join(l for l in (data_lines or []) if l[1:l.index("]")] in cited) or "(aucune)"
    critic = ask(llm, "controller", SYSTEM,
                 f"KEY: {event_id}\nFaits :\n{fl}\n\nDonnées et calculs :\n{dl}\n\nTexte à contrôler :\n{body}", _Critic)
    if critic is None:
        rep.issues.append(UNAVAILABLE)
    else:
        rep.issues += critic.erreurs + critic.issues
        rep.notes += critic.remarques
        if not critic.substitution_ok:
            q = critic.substitution_passage.strip()
            rep.issues.append(f"{SUBST_PREFIX}« {q} » : {critic.substitution_raison}" if q
                              else f"{SUBST_PREFIX}{critic.substitution_raison or 'alternative non valable'}")

    rep.ungrounded_numbers = list(dict.fromkeys(rep.ungrounded_numbers))
    rep.unknown_refs = list(dict.fromkeys(rep.unknown_refs))
    rep.passed = not (rep.ungrounded_numbers or rep.unknown_refs or rep.issues)
    rep.needs_human_review = True  # toujours : c'est ton nom sur l'analyse
    return rep


SUBST_PREFIX = "substitution invalide : "
NO_SUBSTITUTE = "Les faits disponibles n'établissent pas d'alternative au flux touché."
_HYPOTHETICAL = re.compile(r"hypoth[eè]se|pourr(?:ait|aient)|devr(?:ait|aient)|ser(?:ait|aient)|"
                           r"permettr(?:ait|aient)|compenser(?:ait|aient)|\bsi\b|ne pr[ée]cisent pas|aucun", re.I)


def unsupported_substitution(analysis: Analysis) -> list[str]:
    """Phrases de la section substitution qui affirment une alternative sans fait, sans donnée et sans
    la présenter comme une hypothèse : c'est là que le modèle invente le plus volontiers."""
    out = []
    for sec in analysis.sections:
        if sec.key != "substitution":
            continue
        out += [s for s in sentences(sec.text) if not refs_in(s) and not _HYPOTHETICAL.search(s)
                and s.strip() != NO_SUBSTITUTE]
    return out


def misnamed_curve(analysis: Analysis, data_lines: list[str]) -> list[str]:
    """Phrases qui appellent « backwardation » ou « contango » l'écart entre le Brent spot et le premier mois :
    cet écart mesure la prime du physique ; la pente de la courbe se lit sur M1 − M6."""
    premium = {l[1:l.index("]")] for l in data_lines if l.startswith("[") and "spot moins" in l.lower()}
    out = []
    for sec in analysis.sections:
        out += [s for s in sentences(sec.text)
                if re.search(r"backwardation|contango", s, re.I) and refs_in(s) & premium]
    return out


UNSOURCED = "une puce du résumé n'est pas sourcée"
ENGLISH = "analyse rédigée en anglais : elle doit être en français"
UNAVAILABLE = "contrôle critique indisponible"
_QUOTED = re.compile(r"«\s*(.+?)\s*»|“(.+?)”|\"(.+?)\"")
_REQUIRED = {"quoi"}


def _clean(s: str) -> str:
    return normalize(re.sub(r"\[[FDC]\d+\]", " ", s))


def prune(rep: ControlReport, summary: Summary | None, analysis: Analysis | None,
          allowed_numbers: set[float], known_refs: set[str]) -> bool:
    """Retire les phrases fautives plutôt que toute l'analyse.

    Une erreur du relecteur doit citer son passage entre « » : la phrase qui le contient est retirée.
    Les phrases avec un chiffre sans source, une référence inconnue ou un calcul refusé sont retirées par code.
    L'analyse n'est publiée que si toutes les erreurs ont été localisées, et s'il en reste l'essentiel.
    Une erreur introuvable, un texte en anglais ou un contrôle indisponible : l'analyse reste retirée."""
    if not analysis or not summary:
        return False
    removed, unresolved = [], []

    def drop(pred) -> bool:
        hit = False
        for sec in analysis.sections:
            keep = []
            for s in sentences(sec.text):
                if pred(s):
                    removed.append(s)
                    hit = True
                else:
                    keep.append(s)
            sec.text = " ".join(keep)
        kept_b = [b for b in summary.bullets if not pred(b)]
        if len(kept_b) != len(summary.bullets):
            removed.extend(b for b in summary.bullets if pred(b))
            summary.bullets, hit = kept_b, True
        return hit

    bad_substitution = False
    for issue in rep.issues:
        if issue.startswith(SUBST_PREFIX):
            bad_substitution = True
            continue
        if issue == UNSOURCED:
            summary.bullets = [b for b in summary.bullets if b.rstrip().endswith("]")]
            continue
        if issue in (ENGLISH, UNAVAILABLE):
            unresolved.append(issue)
            continue
        if re.match(r"C\d+ rejeté", issue):          # calcul refusé : sa phrase garde un {Cx} non remplacé
            continue
        quotes = [g for m in _QUOTED.finditer(issue) for g in m.groups() if g and len(g.strip()) >= 15]
        found = False
        for q in quotes:
            cq = _clean(q)
            found |= drop(lambda s, cq=cq: len(_clean(s)) > 0 and fuzz.partial_ratio(cq, _clean(s)) >= 90)
        if not found:
            unresolved.append(issue)
    if bad_substitution:   # toute la section : une phrase gardée reposerait sur la même prémisse
        for sec in analysis.sections:
            if sec.key == "substitution":
                removed.extend(sentences(sec.text))
                sec.text = NO_SUBSTITUTE
    drop(lambda s: "{C" in s)
    drop(lambda s: bool(numbers_grounded(s, allowed_numbers) or unknown_refs(s, known_refs)))
    analysis.sections = [s for s in analysis.sections if s.text.strip()]
    keys = {s.key for s in analysis.sections}
    if unresolved or not _REQUIRED <= keys or len(analysis.sections) < 3 or not summary.bullets:
        rep.issues = unresolved or rep.issues
        rep.passed = False
        return False
    rep.notes = [f"corrigé : {i}" for i in rep.issues] + rep.notes
    rep.issues, rep.ungrounded_numbers, rep.unknown_refs = [], [], []
    rep.pruned = removed
    rep.passed = True
    return True


def feedback_text(rep: ControlReport) -> str:
    parts = []
    if rep.ungrounded_numbers:
        parts.append(f"Chiffres sans source : {', '.join(rep.ungrounded_numbers)}")
    if rep.unknown_refs:
        parts.append(f"Références inconnues ou rejetées : {', '.join(rep.unknown_refs)}")
    parts += rep.issues
    return "\n".join(f"- {p}" for p in parts)

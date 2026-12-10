"""Chaîne des news : six agents, des contrôles par code, et les chiffres de marché comme seules données.

Les agents ne produisent aucun chiffre de marché : l'analyste reçoit les données [Dx]
calculées par oil.market et ne peut citer que celles-ci ou les faits vérifiés.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from ..paths import CACHE, FIXTURES, SITE_DATA, config, ensure_fixtures
from ..sources.base import now_iso
from .agents import analyst, collector, controller, extractor, summarizer, verifier
from .checks import extract_numbers, fr_decimals, normalize, refs_in
from .llm import ReplayLLM, make_llm
from .models import DataPoint, Event, Status, Summary

# Entités trop générales pour relier deux faits entre eux
_GENERIC = {"oil", "crude", "crude oil", "pétrole", "brut", "brent", "wti", "opec", "opep", "opec+", "opep+",
            "oil prices", "prix du pétrole", "us", "usa", "united states", "états-unis", "china", "chine",
            "russia", "russie", "europe", "asia", "asie", "eia", "iea", "aie", "government", "gouvernement",
            "middle east", "moyen-orient", "market", "marché",
            # Un pays relie trop d'histoires différentes (prix en Inde et attaques dans le Golfe, par exemple)
            "india", "inde", "iran", "iraq", "irak", "saudi arabia", "arabie saoudite", "uae", "émirats arabes unis",
            "qatar", "kuwait", "koweït", "libya", "libye", "nigeria", "venezuela", "canada", "mexico", "mexique",
            "norway", "norvège", "brazil", "brésil", "kazakhstan", "japan", "japon", "south korea", "corée du sud",
            "germany", "allemagne", "france", "united kingdom", "royaume-uni", "uk", "israel", "israël", "ukraine"}

MIN_IMPACT_TO_ANALYSE = 2     # un événement à faible effet reste une brève : pas d'analyse creuse
CARRY_DAYS = 3                # une analyse validée reste en ligne 3 jours si le passage suivant n'en produit pas
_PAREN_REF = re.compile(r"\(([FDC]\d{1,3})\)")
_BARE_REF = re.compile(r"(?<![\[\w])([FDC]\d{1,3})(?![\]\w])")


def _fix_refs(text: str, known: set[str]) -> str:
    """« (D1) » ou « D1 » deviennent « [D1] » quand D1 existe : le contrôle et le site retrouvent la source."""
    text = _PAREN_REF.sub(lambda m: f"[{m.group(1)}]" if m.group(1) in known else m.group(0), text)
    return _BARE_REF.sub(lambda m: f"[{m.group(1)}]" if m.group(1) in known else m.group(0), text)


def _same_passage(a: str, b: str) -> bool:
    from rapidfuzz import fuzz
    a, b = normalize(a), normalize(b)
    return bool(a and b) and fuzz.partial_ratio(a, b) >= 90


def _same_fact(k, f) -> bool:
    """Deux faits de deux articles disent la même chose si le vérificateur a retrouvé l'un dans l'article
    de l'autre, sur le même passage. La ressemblance des phrases ne suffit pas : « les prix ont baissé » et
    « les prix ont augmenté » se ressemblent à plus de 90 %."""
    if k.article_id == f.article_id:
        return False
    if any(e.article_id == f.article_id and _same_passage(e.quote, f.quote) for e in k.evidence):
        return True
    if any(e.article_id == k.article_id and _same_passage(e.quote, k.quote) for e in f.evidence):
        return True
    return normalize(k.claim) == normalize(f.claim)


def _dedupe_facts(facts) -> tuple[list, int]:
    """Le même fait tiré de deux articles n'apparaît qu'une fois ; ses preuves sont réunies, et deux origines
    différentes en font un fait confirmé (chaque citation a déjà été retrouvée par le code)."""
    kept, merged = [], 0
    for f in facts:
        dup = None
        if f.status != Status.REJECTED:
            dup = next((k for k in kept if k.status != Status.REJECTED and _same_fact(k, f)), None)
        if dup is None:
            kept.append(f)
            continue
        merged += 1
        seen = {(e.article_id, e.url) for e in dup.evidence}
        dup.evidence += [e for e in f.evidence if (e.article_id, e.url) not in seen]
        if f.status == Status.CONFIRMED or len({e.origin for e in dup.evidence}) >= 2:
            dup.status = Status.CONFIRMED
        dup.impact = max(dup.impact, f.impact)
        dup.modules = list(dict.fromkeys(dup.modules + f.modules))[:3]
    return kept, merged


def _carry_over(news_path: Path, published: list[dict], today: date) -> list[dict]:
    """Analyses validées du passage précédent, encore récentes, pour des événements sans analyse aujourd'hui."""
    try:
        prev = json.loads(news_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    analysed_now = {p["event"]["id"] for p in published if p.get("analysis")}
    subjects_now = {k for p in published for f in p.get("facts", [])
                    for k in (_norm_entity(e) for e in f.get("entities", [])) if len(k) > 3 and k not in _GENERIC_N}
    out = []
    for e in prev.get("events", []):
        d = e.get("event", {}).get("date")
        if not e.get("analysis") or not d or e["event"]["id"] in analysed_now:
            continue
        subjects = {k for f in e.get("facts", []) for k in (_norm_entity(x) for x in f.get("entities", []))
                    if len(k) > 3 and k not in _GENERIC_N}
        if subjects & subjects_now:      # même sujet que des news du jour : pas de doublon
            continue
        try:
            if (today - date.fromisoformat(d)).days > CARRY_DAYS:
                continue
        except ValueError:
            continue
        e.setdefault("carried_over", prev.get("updated"))
        out.append(e)
    return out[:3]


def _slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "divers"


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().replace("\u2019", "'")


# « Strait of Hormuz », « détroit d'Ormuz » et « Hormuz » désignent le même lieu : on garde le nom propre.
_ENT_PREFIX = re.compile(r"^(?:the |le |la |les |l'|strait of |straits of |gulf of |port of |bay of |"
                         r"detroit d'|detroit de |detroit du |golfe d'|golfe de |golfe du |port de |port d'|baie de )+")
_ENT_SUFFIX = re.compile(r" (?:port|anchorage|strait|region|area|zone)$")
_ENT_ALIAS = {"ormuz": "hormuz", "hormoz": "hormuz", "fujaira": "fujairah", "emirats arabes unis": "uae",
              "united arab emirates": "uae", "etats-unis": "us", "united states": "us"}
_GENERIC_N = {_ascii(g) for g in _GENERIC}


def _norm_entity(e: str) -> str:
    t = re.sub(r"\s+", " ", _ascii(e)).strip(" .,'\"")
    t = _ENT_SUFFIX.sub("", _ENT_PREFIX.sub("", t))
    return _ENT_ALIAS.get(t, t)


def _keys(f) -> set[str]:
    """Entités spécifiques d'un fait, normalisées (les entités générales et les pays ne relient pas)."""
    return {n for n in (_norm_entity(e) for e in f.entities) if len(n) > 3 and n not in _GENERIC_N}


def _cluster(facts) -> list[Event]:
    """Regroupe les faits en événements : même article, ou même entité spécifique normalisée
    (lieu, société, terminal, champ, pipeline). Les entités générales ne relient pas."""
    fs = [f for f in facts if f.status != Status.REJECTED]
    parent = list(range(len(fs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # Deux articles qui se confirment l'un l'autre sur au moins deux faits racontent la même histoire.
    # Un seul fait commun (« la guerre a fait monter les prix ») ne suffit pas à relier deux sujets.
    links: dict[tuple[str, str], int] = defaultdict(int)
    for f in fs:
        for a in {e.article_id for e in f.evidence if e.article_id != f.article_id}:
            links[tuple(sorted((f.article_id, a)))] += 1
    same_story = {a: b for (a, b), n in links.items() if n >= 2}

    first_by = {}
    for i, f in enumerate(fs):
        keys = [f"a:{f.article_id}"] + [f"e:{k}" for k in sorted(_keys(f))]
        keys += [f"a:{b}" for a, b in same_story.items() if a == f.article_id]
        keys += [f"a:{a}" for a, b in same_story.items() if b == f.article_id]
        for k in keys:
            if k in first_by:
                parent[find(i)] = find(first_by[k])
            else:
                first_by[k] = i
    groups = defaultdict(list)
    for i, f in enumerate(fs):
        groups[find(i)].append(f)
    events, used = [], set()
    for g in groups.values():
        ents = [k for f in g for k in sorted(_keys(f))]
        main = max(ents, key=ents.count) if ents else " ".join(g[0].claim.split()[:5])
        country = next((f.country_iso for f in g if f.country_iso), None)
        mods = sorted({m for f in g for m in f.modules})
        status = Status.CONFIRMED if any(f.status == Status.CONFIRMED for f in g) else Status.SINGLE
        eid = base = f"E-{country or 'xx'}-{_slug(main)}"
        n = 2
        while eid in used:            # deux sujets différents ne partagent jamais un identifiant
            eid, n = f"{base}-{n}", n + 1
        used.add(eid)
        events.append(Event(id=eid, commodity="oil", title=main,
                            country_iso=country, fact_ids=[f.id for f in g], modules=mods, status=status))
    return events


# Poids des modules pour classer les événements : ce qui touche l'offre, les prix et la géopolitique d'abord.
MODULE_WEIGHT = {"prix": 3, "offre": 3, "geopolitique": 3, "stocks": 2, "spreads": 2, "raffinage": 2,
                 "flux": 2, "demande": 2, "politique": 1}


def _top_impact(ev: Event, by_id) -> int:
    return max((by_id[i].impact for i in ev.fact_ids), default=0)


def _score(ev: Event, by_id, today: date | None = None) -> float:
    """Priorité d'analyse : effet sur le marché d'abord, puis modules, confirmations et fraîcheur.
    Un long article explicatif donne beaucoup de faits mais peu d'impact : il ne passe plus devant."""
    fs = [by_id[i] for i in ev.fact_ids]
    impacts = sorted((f.impact for f in fs), reverse=True)
    score = 10 * (impacts[0] if impacts else 0) + 2 * sum(impacts[1:3])
    score += max((MODULE_WEIGHT.get(m, 1) for m in ev.modules), default=0)
    score += 3 * sum(f.status == Status.CONFIRMED for f in fs) + len({e.origin for f in fs for e in f.evidence})
    if ev.date and today:
        age = (today - date.fromisoformat(ev.date)).days
        score += 4 if age <= 1 else 2 if age <= 3 else 0
    return score


def _brief(ev: Event, efacts) -> Summary:
    title = efacts[0].claim if len(efacts[0].claim) <= 90 else efacts[0].claim[:87].rsplit(" ", 1)[0] + "…"
    return Summary(event_id=ev.id, title=title, bullets=[f"{f.claim} [{f.id}]" for f in efacts[:5]])


def _has_analyses(path: Path) -> bool:
    try:
        return any(e.get("analysis") for e in json.loads(path.read_text(encoding="utf-8")).get("events", []))
    except (OSError, ValueError):
        return False


def _lead_facts(efacts, n: int = 8):
    order = {Status.CONFIRMED: 0, Status.SINGLE: 1}
    return sorted(efacts, key=lambda f: order.get(f.status, 2))[:n]


def _try_prune(summ, ana, rep, allowed, known):
    """Essaie de retirer les phrases fautives sur une copie : en cas d'échec, rien n'est modifié."""
    if not (summ and ana):
        return summ, ana, rep
    s, a, r = summ.model_copy(deep=True), ana.model_copy(deep=True), rep.model_copy(deep=True)
    if controller.prune(r, s, a, allowed, known):
        return s, a, r
    return summ, ana, rep


def _normalize(summ, ana, known: set[str]) -> None:
    """Références entre crochets et virgule décimale, avant le contrôle et la publication."""
    if summ:
        summ.bullets = [fr_decimals(_fix_refs(b, known)) for b in summ.bullets]
    if ana:
        for sec in ana.sections:
            sec.text = fr_decimals(_fix_refs(sec.text, known))


def _data_lines(data, computed) -> list[str]:
    return ([f"[{d.id}] {d.label} = {d.value:g} {d.unit}" for d in data] +
            [f"[{c.id}] {c.label} = {c.value:g} {c.unit} (formule : {c.formula})" for c in computed])


def run(datapoints: list[dict], offline: bool = False, days: int = 4, max_articles: int = 12,
        max_calls: int | None = None, max_events: int = 5, out: Path | None = None) -> dict:
    cfg = config()
    ncfg = cfg["news"]
    out = out or (CACHE / "offline" if offline else SITE_DATA)
    out.mkdir(parents=True, exist_ok=True)
    data = [DataPoint(**d) for d in datapoints]
    now = now_iso()
    trace = []

    # 1. Collecteur
    if offline:
        ensure_fixtures()
        fx = FIXTURES / "news"
        arts = collector.load_fixture_articles(fx / "articles.json", ncfg["syndication_groups"])
        llm = ReplayLLM(fx / "llm")
    else:
        arts = collector.collect(ncfg, CACHE / "pages", days=days,
                                 limit=min(max_articles, ncfg.get("max_articles", max_articles)))
        llm = make_llm(max_calls=max_calls)
    articles = {a.id: a for a in arts}
    trace.append({"agent": "collecteur", "out": len(arts)})

    # 2. Extracteur
    facts = []
    for a in arts:
        facts += extractor.extract(llm, a, cfg["modules"], start_idx=len(facts) + 1)
    trace.append({"agent": "extracteur", "out": len(facts)})
    print(f"[news] extraction : {len(facts)} faits")

    # 3. Vérificateur
    facts = verifier.verify(llm, facts, articles)
    facts, n_merged = _dedupe_facts(facts)
    n_conf = sum(f.status == Status.CONFIRMED for f in facts)
    n_rej = sum(f.status == Status.REJECTED for f in facts)
    trace.append({"agent": "verificateur", "confirmes": n_conf, "source_unique": len(facts) - n_conf - n_rej,
                  "rejetes": n_rej, "doublons_fusionnes": n_merged})
    print(f"[news] vérification : {n_conf} confirmés, {n_rej} rejetés")

    by_id = {f.id: f for f in facts}
    events = _cluster(facts)
    for ev in events:
        dates = [articles[by_id[i].article_id].published for i in ev.fact_ids if articles[by_id[i].article_id].published]
        ev.date = max(dates).date().isoformat() if dates else None
    today = datetime.now(timezone.utc).date()
    events.sort(key=lambda e: -_score(e, by_id, today))
    published, n_analysed, n_briefs = [], 0, 0
    data_allowed = {d.value for d in data}
    for d in data:
        data_allowed |= set(extract_numbers(d.label))
    controls: list[dict] = []
    for ev in events:
        efacts = [by_id[i] for i in ev.fact_ids]
        allowed = set(data_allowed)
        for f in efacts:
            allowed |= set(extract_numbers(f.quote))
        known = {f.id for f in efacts} | {d.id for d in data}
        record = {"event": ev.model_dump(), "facts": [f.model_dump(mode="json") for f in efacts]}

        top = _top_impact(ev, by_id)
        if n_analysed >= max_events or top < MIN_IMPACT_TO_ANALYSE:   # brève sans IA : économise le quota
            br = _brief(ev, efacts)
            n_briefs += 1
            reason = ("Brève : article de contexte, sans effet direct sur le marché." if top == 0
                      else "Brève : effet limité sur le marché, faits vérifiés seulement." if top < MIN_IMPACT_TO_ANALYSE
                      else "Brève : faits vérifiés seulement (priorité plus faible ce jour-là).")
            record.update({"brief": True, "summary": br.model_dump(), "analysis": None, "computed": [],
                           "analysis_withheld_reason": reason,
                           "control": {"passed": True, "issues": [], "ungrounded_numbers": [], "unknown_refs": [],
                                       "needs_human_review": True}})
            record["event"]["title"] = br.title
            published.append(record)
            continue

        # 4. Résumeur → 5. Analyste → 6. Contrôleur (une révision au plus)
        n_analysed += 1
        lf = _lead_facts(efacts)            # les faits les plus solides : prompts plus courts
        summ = summarizer.summarize(llm, ev, lf)
        ana, computed, calc_err = analyst.analyse(llm, ev, lf, data, allowed)
        allowed |= {c.value for c in computed}
        known |= {c.id for c in computed}
        _normalize(summ, ana, known)
        rep = controller.control(llm, ev.id, summ, ana, lf, allowed, known, _data_lines(data, computed))
        rep.issues += calc_err
        if not rep.passed:
            summ, ana, rep = _try_prune(summ, ana, rep, allowed, known)   # phrases fautives retirées
        if not rep.passed:
            fb = controller.feedback_text(rep)
            summ = summarizer.summarize(llm, ev, lf, feedback=fb) or summ
            ana, computed, calc_err = analyst.analyse(llm, ev, lf, data, allowed, feedback=fb, previous=ana)
            allowed |= {c.value for c in computed}
            known |= {c.id for c in computed}
            _normalize(summ, ana, known)
            rep = controller.control(llm, ev.id, summ, ana, lf, allowed, known, _data_lines(data, computed))
            rep.issues += calc_err
            if not rep.passed:
                summ, ana, rep = _try_prune(summ, ana, rep, allowed, known)
        brief = summ is None
        if brief:
            summ = _brief(ev, efacts)
        cited = refs_in(" ".join(summ.bullets + ([s.text for s in ana.sections] if ana else [])))
        if summ.title:
            record["event"]["title"] = summ.title
        withheld = None
        if not (ana and rep.passed):
            withheld = ("Analyse indisponible : le modèle n'a pas répondu (quota atteint ou réponse invalide)."
                        if ana is None else "Analyse retirée par le contrôleur : " + controller.feedback_text(rep))
        controls.append({"evenement": (summ.title or ev.id)[:90], "valide": bool(ana and rep.passed),
                         "erreurs": (rep.issues + [f"chiffre sans source {n}" for n in rep.ungrounded_numbers]
                                     + [f"référence inconnue {r}" for r in rep.unknown_refs])[:6],
                         "remarques": rep.notes[:4]})
        record.update({"brief": brief, "summary": summ.model_dump(),
                       "analysis": ana.model_dump() if (ana and rep.passed) else None,
                       "analysis_withheld_reason": withheld, "computed": [c.model_dump() for c in computed],
                       # données citées, figées : l'analyse reste juste si elle est encore affichée demain
                       "data_snapshot": [d.model_dump() for d in data if d.id in cited],
                       "control": rep.model_dump(mode="json")})
        published.append(record)
        print(f"[news] analyse « {controls[-1]['evenement']} » : "
              + ("validée" if controls[-1]["valide"] else "retirée " + "; ".join(controls[-1]["erreurs"])[:300]))
    trace.append({"agent": "resumeur+analyste", "evenements": len(published), "analyses": n_analysed, "breves": n_briefs})
    trace.append({"agent": "controleur", "analyses_validees": sum(1 for p in published if p.get("analysis")),
                  "detail": controls})

    news_path = out / "news.json"
    if not offline:
        carried = _carry_over(news_path, published, today)
        if carried:
            ids = {c["event"]["id"] for c in carried}
            published = [p for p in published if p["event"]["id"] not in ids] + carried
            trace.append({"agent": "publication", "analyses_conservees": len(carried)})
    starved = (not offline and not any(p.get("analysis") for p in published)
               and any("quota" in i for i in getattr(llm, "log", [])) and _has_analyses(news_path))
    if starved:   # quota épuisé : on garde les analyses déjà publiées plutôt que des brèves
        trace.append({"agent": "publication", "note": "quota épuisé, aucune analyse : news précédentes conservées"})
    elif published or not news_path.exists():
        news_path.write_text(json.dumps({"updated": now, "mode": "test" if offline else "live", "events": published,
                                         "datapoints": [d.model_dump() for d in data]},
                                        ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    else:   # un run vide n'efface jamais les news déjà publiées
        trace.append({"agent": "publication", "note": "aucun nouvel événement : news précédentes conservées"})
    return {"updated": now, "offline": offline, "trace": trace, "llm_calls": getattr(llm, "used", {}),
            "llm_incidents": getattr(llm, "log", []),
            "rejected": [{"id": f.id, "url": articles[f.article_id].url, "claim": f.claim, "reason": f.reject_reason}
                         for f in facts if f.status == Status.REJECTED]}

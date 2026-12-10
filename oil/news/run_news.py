"""Chaîne des news : six agents, des contrôles par code, et les chiffres de marché comme seules données.

Les agents ne produisent aucun chiffre de marché : l'analyste reçoit les données [Dx]
calculées par oil.market et ne peut citer que celles-ci ou les faits vérifiés.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from ..paths import CACHE, FIXTURES, SITE_DATA, config, ensure_fixtures
from ..sources.base import now_iso
from .agents import analyst, collector, controller, extractor, summarizer, verifier
from .checks import extract_numbers
from .llm import ReplayLLM, make_llm
from .models import DataPoint, Event, Status, Summary

# Entités trop générales pour relier deux faits entre eux
_GENERIC = {"oil", "crude", "crude oil", "pétrole", "brut", "brent", "wti", "opec", "opep", "opec+", "opep+",
            "oil prices", "prix du pétrole", "us", "usa", "united states", "états-unis", "china", "chine",
            "russia", "russie", "europe", "asia", "asie", "eia", "iea", "aie", "government", "gouvernement",
            "middle east", "moyen-orient", "market", "marché"}


def _slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "divers"


def _cluster(facts) -> list[Event]:
    """Regroupe les faits en événements : même article, ou même entité spécifique
    (société, terminal, champ, pipeline). Les entités générales ne relient pas."""
    fs = [f for f in facts if f.status != Status.REJECTED]
    parent = list(range(len(fs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first_by = {}
    for i, f in enumerate(fs):
        keys = [f"a:{f.article_id}"] + [f"e:{e.lower()}" for e in f.entities if len(e) > 3 and e.lower() not in _GENERIC]
        for k in keys:
            if k in first_by:
                parent[find(i)] = find(first_by[k])
            else:
                first_by[k] = i
    groups = defaultdict(list)
    for i, f in enumerate(fs):
        groups[find(i)].append(f)
    events = []
    for g in groups.values():
        ents = [e for f in g for e in f.entities if e.lower() not in _GENERIC and len(e) > 3]
        main = max(ents, key=ents.count) if ents else "divers"
        country = next((f.country_iso for f in g if f.country_iso), None)
        mods = sorted({m for f in g for m in f.modules})
        status = Status.CONFIRMED if any(f.status == Status.CONFIRMED for f in g) else Status.SINGLE
        events.append(Event(id=f"E-{country or 'xx'}-{_slug(main)}", commodity="oil", title=main,
                            country_iso=country, fact_ids=[f.id for f in g], modules=mods, status=status))
    return events


def _score(ev: Event, by_id) -> float:
    fs = [by_id[i] for i in ev.fact_ids]
    origins = {e.origin for f in fs for e in f.evidence}
    return 3 * sum(f.status == Status.CONFIRMED for f in fs) + len(fs) + len(origins)


def _brief(ev: Event, efacts) -> Summary:
    title = efacts[0].claim if len(efacts[0].claim) <= 90 else efacts[0].claim[:87].rsplit(" ", 1)[0] + "…"
    return Summary(event_id=ev.id, title=title, bullets=[f"{f.claim} [{f.id}]" for f in efacts[:5]])


def _lead_facts(efacts, n: int = 8):
    order = {Status.CONFIRMED: 0, Status.SINGLE: 1}
    return sorted(efacts, key=lambda f: order.get(f.status, 2))[:n]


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

    # 3. Vérificateur
    facts = verifier.verify(llm, facts, articles)
    n_conf = sum(f.status == Status.CONFIRMED for f in facts)
    n_rej = sum(f.status == Status.REJECTED for f in facts)
    trace.append({"agent": "verificateur", "confirmes": n_conf, "source_unique": len(facts) - n_conf - n_rej,
                  "rejetes": n_rej})

    by_id = {f.id: f for f in facts}
    events = sorted(_cluster(facts), key=lambda e: -_score(e, by_id))
    published, n_analysed, n_briefs = [], 0, 0
    data_allowed = {d.value for d in data}
    for d in data:
        data_allowed |= set(extract_numbers(d.label))
    for rank, ev in enumerate(events):
        efacts = [by_id[i] for i in ev.fact_ids]
        dates = [articles[f.article_id].published for f in efacts if articles[f.article_id].published]
        ev.date = max(dates).date().isoformat() if dates else None
        allowed = set(data_allowed)
        for f in efacts:
            allowed |= set(extract_numbers(f.quote))
        known = {f.id for f in efacts} | {d.id for d in data}
        record = {"event": ev.model_dump(), "facts": [f.model_dump(mode="json") for f in efacts]}

        if rank >= max_events:   # brève sans IA : économise le quota
            br = _brief(ev, efacts)
            n_briefs += 1
            record.update({"brief": True, "summary": br.model_dump(), "analysis": None, "computed": [],
                           "analysis_withheld_reason": "Brève : faits vérifiés seulement (priorité plus faible ce jour-là).",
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
        rep = controller.control(llm, ev.id, summ, ana, lf, allowed, known, _data_lines(data, computed))
        rep.issues += calc_err
        if not rep.passed:
            fb = controller.feedback_text(rep)
            summ = summarizer.summarize(llm, ev, lf, feedback=fb) or summ
            ana, computed, calc_err = analyst.analyse(llm, ev, lf, data, allowed, feedback=fb)
            allowed |= {c.value for c in computed}
            known |= {c.id for c in computed}
            rep = controller.control(llm, ev.id, summ, ana, lf, allowed, known, _data_lines(data, computed))
            rep.issues += calc_err
        brief = summ is None
        if brief:
            summ = _brief(ev, efacts)
        if summ.title:
            record["event"]["title"] = summ.title
        withheld = None
        if not (ana and rep.passed):
            withheld = ("Analyse indisponible : le modèle n'a pas répondu (quota atteint ou réponse invalide)."
                        if ana is None else "Analyse retirée par le contrôleur : " + controller.feedback_text(rep))
        record.update({"brief": brief, "summary": summ.model_dump(),
                       "analysis": ana.model_dump() if (ana and rep.passed) else None,
                       "analysis_withheld_reason": withheld, "computed": [c.model_dump() for c in computed],
                       "control": rep.model_dump(mode="json")})
        published.append(record)
    trace.append({"agent": "resumeur+analyste", "evenements": len(published), "analyses": n_analysed, "breves": n_briefs})
    trace.append({"agent": "controleur", "analyses_validees": sum(1 for p in published if p.get("analysis"))})

    news_path = out / "news.json"
    if published or not news_path.exists():
        news_path.write_text(json.dumps({"updated": now, "mode": "test" if offline else "live", "events": published,
                                         "datapoints": [d.model_dump() for d in data]},
                                        ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    else:   # un run vide n'efface jamais les news déjà publiées
        trace.append({"agent": "publication", "note": "aucun nouvel événement : news précédentes conservées"})
    return {"updated": now, "offline": offline, "trace": trace, "llm_calls": getattr(llm, "used", {}),
            "llm_incidents": getattr(llm, "log", []),
            "rejected": [{"id": f.id, "url": articles[f.article_id].url, "claim": f.claim, "reason": f.reject_reason}
                         for f in facts if f.status == Status.REJECTED]}

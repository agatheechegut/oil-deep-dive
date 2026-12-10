"""Chaîne complète hors ligne : données de test + réponses d'agents enregistrées."""
import json
import re

from oil import market
from oil.news import run_news
from oil.news.agents.controller import control
from oil.news.llm import ReplayLLM
from oil.news.models import Analysis, AnalysisSection, Fact, Status, Summary
from oil.paths import CACHE

OUT = CACHE / "offline"


def test_market_offline_every_number_has_a_source():
    m = market.build(offline=True)
    assert m["mode"] == "test" and all(s["status"] == "test" for s in m["sources"] if s["id"] != "dgec")
    assert m["curves"]["brent"]["metrics"]["shape"] in ("backwardation", "contango", "plate")
    assert len(m["curves"]["wti"]["points"]) == 24                       # l'échéance absente est sautée
    assert m["stocks"]["crude"]["latest"]["n5"] == 5
    assert m["pump"]["fuels"]["gazole"]["steps"][2]["eur_l"] == 0.6075
    for d in m["datapoints"]:
        assert d["source_url"].startswith("https://") and d["source_label"]
    assert m["highlights"] and all(any(c.isdigit() for c in h) for h in m["highlights"])


def test_highlight_numbers_come_from_computed_values():
    m = market.build(offline=True)
    b = m["prices"]["brent_spot"][-1][1]
    assert any(market.fr(b) in h for h in m["highlights"])


def test_news_offline_end_to_end():
    m = market.build(offline=True)
    log = run_news.run(m["datapoints"], offline=True, out=OUT)
    ev = json.loads((OUT / "news.json").read_text(encoding="utf-8"))["events"]
    assert len(ev) == 1
    e = ev[0]
    assert any("Omega" in r["claim"] for r in log["rejected"])           # citation inventée → rejetée
    st = {f["id"]: f["status"] for f in e["facts"]}
    assert st == {"F1": "confirme", "F2": "source_unique", "F3": "source_unique"}
    assert e["control"]["passed"] and e["computed"][0]["value"] == 37.5
    assert "37,5 %" in e["analysis"]["sections"][1]["text"]
    assert {"flux", "offre"} <= set(e["event"]["modules"])
    refs = set(re.findall(r"\[(D\d+)\]", json.dumps(e["analysis"])))
    known = {d["id"] for d in m["datapoints"]}
    assert refs and refs <= known                                         # l'analyste ne cite que des données existantes


def test_controller_blocks_invented_number():
    f = Fact(id="F1", claim="x", quote="exports of 450,000 barrels per day", article_id="A1", status=Status.CONFIRMED)
    ana = Analysis(event_id="E", impact_direction="haussier", horizon="court terme", confidence=0.5,
                   sections=[AnalysisSection(key="ampleur", title="t", text="Perte de 900 000 b/j [F1] [F7]")])
    rep = control(ReplayLLM(OUT / "none"), "E", Summary(event_id="E", bullets=["a [F1]"]), ana, [f], {450000.0}, {"F1"})
    assert not rep.passed and "900000" in rep.ungrounded_numbers and "F7" in rep.unknown_refs


def test_empty_run_keeps_previous_news(monkeypatch):
    m = market.build(offline=True)
    run_news.run(m["datapoints"], offline=True, out=OUT)
    before = (OUT / "news.json").read_text(encoding="utf-8")
    import oil.news.agents.collector as C
    monkeypatch.setattr(C, "load_fixture_articles", lambda path, groups: [])
    log = run_news.run(m["datapoints"], offline=True, out=OUT)
    assert (OUT / "news.json").read_text(encoding="utf-8") == before
    assert any(t.get("agent") == "publication" for t in log["trace"])


def test_low_priority_events_become_briefs_without_llm():
    m = market.build(offline=True)
    run_news.run(m["datapoints"], offline=True, out=OUT, max_events=0)
    e = json.loads((OUT / "news.json").read_text(encoding="utf-8"))["events"][0]
    assert e["brief"] is True and e["analysis"] is None
    assert all(b.rstrip().endswith("]") for b in e["summary"]["bullets"])


def test_verifier_call_budget():
    from oil.news.agents import verifier
    from oil.news.agents.collector import load_fixture_articles
    from oil.news.agents.extractor import extract
    from oil.paths import FIXTURES, config
    cfg = config()
    arts = {a.id: a for a in load_fixture_articles(FIXTURES / "news" / "articles.json", cfg["news"]["syndication_groups"])}
    llm = ReplayLLM(FIXTURES / "news" / "llm")
    facts = []
    for a in arts.values():
        facts += extract(llm, a, cfg["modules"], start_idx=len(facts) + 1)
    out = verifier.verify(llm, facts, arts, max_calls=0)
    assert not any(f.status == Status.CONFIRMED for f in out)       # aucun appel : rien n'est confirmé


def test_push_run_keeps_published_news(monkeypatch, tmp_path):
    import oil.run as R
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setattr(R, "SITE_DATA", tmp_path)
    called = []
    monkeypatch.setattr(R.run_news, "run", lambda *a, **k: called.append(1))
    real_build = market.build
    monkeypatch.setattr(R.market, "build", lambda offline=False: real_build(offline=True))
    log = R.main([])
    assert not called and "news_skipped" in log


def test_market_moving_event_ranks_before_long_background_article():
    from datetime import date
    from oil.news.models import Event, Evidence
    def fact(i, impact, mods):
        return Fact(id=f"F{i}", claim="x", quote="q", article_id="A", impact=impact, modules=mods, status=Status.SINGLE,
                    evidence=[Evidence(article_id="A", url="u", domain="d", origin="o", quote="q")])
    background = [fact(i, 0, ["demande", "flux"]) for i in range(1, 5)]       # 4 faits d'un article explicatif
    attack = [fact(9, 3, ["geopolitique", "flux"])]                          # 1 fait qui bouge le marché
    by_id = {f.id: f for f in background + attack}
    ev_bg = Event(id="E1", commodity="oil", title="bg", fact_ids=[f.id for f in background], modules=["demande", "flux"], date="2026-12-07")
    ev_at = Event(id="E2", commodity="oil", title="at", fact_ids=["F9"], modules=["geopolitique", "flux"], date="2026-12-10")
    today = date(2026, 12, 10)
    assert run_news._score(ev_at, by_id, today) > run_news._score(ev_bg, by_id, today)
    assert run_news._top_impact(ev_bg, by_id) == 0                           # → brève, jamais analysé


def test_stories_covered_by_several_outlets_come_first():
    from oil.news.agents.collector import by_coverage
    cands = [{"title": "Alaska fuel supply explained", "link": "https://eia.gov/a"},
             {"title": "Tankers attacked near Fujairah in Gulf of Oman", "link": "https://reuters.com/x"},
             {"title": "Refinery margins in focus", "link": "https://blog.example/b"},
             {"title": "Gulf of Oman: tankers attacked off Fujairah", "link": "https://apnews.com/y"}]
    out = [c["link"] for c in by_coverage(cands, {})]
    assert set(out[:2]) == {"https://reuters.com/x", "https://apnews.com/y"}


def test_quota_starved_run_keeps_previous_analyses(monkeypatch, tmp_path):
    from oil.news import llm as L
    from oil.news.agents import collector as C
    from oil.paths import FIXTURES, config
    previous = {"updated": "x", "events": [{"analysis": {"sections": []}}]}
    (tmp_path / "news.json").write_text(json.dumps(previous), encoding="utf-8")
    arts = C.load_fixture_articles(FIXTURES / "news" / "articles.json", config()["news"]["syndication_groups"])
    monkeypatch.setattr(run_news.collector, "collect", lambda *a, **k: arts)

    class Starved:
        name, exhausted = "groq", False
        def complete_json(self, agent, system, user):
            self.exhausted = True
            raise L.LLMUnavailable("groq (m) : quota atteint (429, retry-after 86400 s)")
    monkeypatch.setattr(run_news, "make_llm", lambda max_calls=None: L.FallbackLLM([Starved()]))
    log = run_news.run(market.build(offline=True)["datapoints"], offline=False, out=tmp_path)
    assert json.loads((tmp_path / "news.json").read_text(encoding="utf-8")) == previous
    assert any("quota épuisé" in t.get("note", "") for t in log["trace"])


class _CriticLLM:
    """Faux modèle : renvoie la critique donnée au contrôleur."""
    def __init__(self, answer):
        self.answer = answer

    def complete_json(self, agent, system, user):
        return json.dumps(self.answer)


def _ctl(answer):
    f = Fact(id="F1", claim="x", quote="exports of 450,000 barrels per day", article_id="A1", status=Status.CONFIRMED)
    ana = Analysis(event_id="E", impact_direction="haussier", horizon="court terme", confidence=0.5,
                   sections=[AnalysisSection(key="ampleur", title="t", text="Perte de 450 000 b/j [F1]")])
    return control(_CriticLLM(answer), "E", Summary(event_id="E", bullets=["a [F1]"]), ana, [f], {450000.0}, {"F1"})


def test_controller_remarks_do_not_block_but_errors_do():
    ok = _ctl({"erreurs": [], "remarques": ["préciser l'horizon"]})
    assert ok.passed and ok.notes == ["préciser l'horizon"]
    ko = _ctl({"erreurs": ["« stocks de brut » : il s'agit de produits raffinés"], "remarques": []})
    assert not ko.passed and ko.issues
    assert _ctl({"issues": []}).passed                                   # ancien format accepté


def test_collector_alternates_feeds_and_skips_unreadable_pages(monkeypatch, tmp_path):
    from datetime import datetime, timezone
    import feedparser
    import oil.news.agents.collector as C

    now = datetime.now(timezone.utc).timetuple()
    topics = ["Saudi output cut", "Libya port strike", "Hormuz tanker attack", "Shale rig count", "Refinery outage Texas",
              "China import quotas"]
    def feed(prefix, n):
        return type("P", (), {"entries": [feedparser.FeedParserDict(
            title=f"Crude: {topics[i if prefix == 'a' else 5 - i]}", summary="", link=f"https://{prefix}.com/{i}", published_parsed=now)
            for i in range(n)], "status": 200, "bozo": 0})()
    feeds = {"https://a.com/rss": feed("a", 6), "https://b.com/rss": feed("b", 6)}
    monkeypatch.setattr(feedparser, "parse", lambda url, agent=None: feeds[url])
    monkeypatch.setattr(C, "gdelt_candidates", lambda cfg, days: [])
    import hashlib
    monkeypatch.setattr(C, "fetch_text", lambda url, cache: "" if url.endswith("/0")
                        else hashlib.sha256(url.encode()).hexdigest() * 10)        # textes tous différents
    cfg = {"keywords": ["crude"], "feeds": [{"name": "A", "url": "https://a.com/rss"},
                                             {"name": "B", "url": "https://b.com/rss"}]}
    arts = C.collect(cfg, tmp_path, days=3, limit=4)
    assert [a.url for a in arts] == ["https://a.com/1", "https://b.com/1", "https://a.com/2", "https://b.com/2"]
    assert all(a.text for a in arts)


def test_wire_copies_on_several_sites_count_once(monkeypatch, tmp_path):
    """Une dépêche reprise mot pour mot par plusieurs journaux locaux n'est lue qu'une fois
    et ne passe pas devant une histoire couverte par des rédactions différentes."""
    import oil.news.agents.collector as C
    wire = "Oil prices rise as Opec+ agrees to extend output cuts into 2027"
    cands = [{"title": wire, "link": f"https://paper{i}.co.uk/news/1", "published": None} for i in range(4)]
    cands += [{"title": "Tankers attacked near Fujairah in Gulf of Oman", "link": "https://reuters.com/x", "published": None},
              {"title": "Gulf of Oman: tankers attacked off Fujairah", "link": "https://apnews.com/y", "published": None}]
    ranked = C.by_coverage(cands, {})
    assert {c["link"] for c in ranked[:2]} == {"https://reuters.com/x", "https://apnews.com/y"}

    import feedparser
    monkeypatch.setattr(feedparser, "parse", lambda url, agent=None: type("P", (), {"entries": [], "status": 200, "bozo": 0})())
    monkeypatch.setattr(C, "gdelt_candidates", lambda cfg, days: cands)
    texts = {"reuters.com": "Tankers were attacked near Fujairah on Tuesday. " * 20,
             "apnews.com": "Two vessels came under fire off the UAE port of Fujairah, officials said. " * 20}
    monkeypatch.setattr(C, "fetch_text", lambda url, cache: next((t for d, t in texts.items() if d in url),
                                                                 "OPEC+ ministers agreed on Sunday to extend cuts. " * 20))
    arts = C.collect({"keywords": ["oil"], "feeds": [{"name": "X", "url": "x"}]}, tmp_path, days=3, limit=8)
    assert len([a for a in arts if "paper" in a.url]) == 1 and len(arts) == 3


def test_revision_fixes_only_the_flagged_passages():
    from oil.news.agents import analyst
    from oil.news.models import Event
    prompts = []

    class Capture:
        def complete_json(self, agent, system, user):
            prompts.append(user)
            return json.dumps({"event_id": "E", "sections": [{"key": "quoi", "title": "Quoi", "text": "ok [F1]"}],
                               "impact_direction": "neutre", "horizon": "court terme", "confidence": 0.5})
    prev = Analysis(event_id="E", impact_direction="haussier", horizon="court terme", confidence=0.5,
                    sections=[AnalysisSection(key="quoi", title="Quoi", text="Phrase gardée [F1]. Phrase fautive.")])
    f = Fact(id="F1", claim="x", quote="q", article_id="A1")
    analyst.analyse(Capture(), Event(id="E", commodity="oil", title="t"), [f], [], set(),
                    feedback="- « Phrase fautive » : non soutenue", previous=prev)
    assert "Phrase gardée [F1]. Phrase fautive." in prompts[0] and "UNIQUEMENT" in prompts[0]


def test_same_fact_from_two_outlets_is_merged_and_confirmed():
    from oil.news.models import Evidence
    def fact(i, art, origin):
        return Fact(id=f"F{i}", claim="Le Brent a eu du mal à rester sous 90 dollars le baril.", quote="q",
                    article_id=art, impact=3, status=Status.SINGLE,
                    evidence=[Evidence(article_id=art, url=f"https://{origin}/x", domain=origin, origin=origin, quote="q")])
    kept, merged = run_news._dedupe_facts([fact(1, "A1", "economictimes.com"), fact(2, "A2", "thehindubusinessline.com")])
    assert merged == 1 and len(kept) == 1 and kept[0].status == Status.CONFIRMED and len(kept[0].evidence) == 2


def test_references_are_put_back_in_brackets():
    assert run_news._fix_refs("Brent spot (D1) et écart D3, voir [F2] ; D99 inconnu", {"D1", "D3", "F2"}) == \
        "Brent spot [D1] et écart [D3], voir [F2] ; D99 inconnu"


def test_recent_analysis_stays_online_when_new_run_has_none(tmp_path):
    from datetime import date
    prev = {"updated": "2026-12-09T21:50:00+00:00", "events": [
        {"event": {"id": "E-a", "date": "2026-12-09"}, "analysis": {"sections": []}},
        {"event": {"id": "E-old", "date": "2026-12-01"}, "analysis": {"sections": []}},
        {"event": {"id": "E-brief", "date": "2026-12-09"}, "analysis": None}]}
    (tmp_path / "news.json").write_text(json.dumps(prev), encoding="utf-8")
    new = [{"event": {"id": "E-a"}, "analysis": None}, {"event": {"id": "E-b"}, "analysis": {"sections": []}}]
    carried = run_news._carry_over(tmp_path / "news.json", new, date(2026, 12, 10))
    assert [c["event"]["id"] for c in carried] == ["E-a"] and carried[0]["carried_over"] == prev["updated"]


def test_low_impact_event_is_a_brief():
    m = market.build(offline=True)
    from oil.news.agents import collector as C
    import oil.news.agents.extractor as X
    real = X.extract
    def low(llm, a, modules, start_idx):
        fs = real(llm, a, modules, start_idx)
        for f in fs:
            f.impact = 1
        return fs
    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(run_news.extractor, "extract", low)
    try:
        run_news.run(m["datapoints"], offline=True, out=OUT)
    finally:
        mp.undo()
    e = json.loads((OUT / "news.json").read_text(encoding="utf-8"))["events"][0]
    assert e["brief"] and e["analysis"] is None and "effet limité" in e["analysis_withheld_reason"]


def _ana_for_prune():
    secs = [AnalysisSection(key="quoi", title="Quoi", text="Des pétroliers évitent Fujairah [F1]. Six navires attendent [F1]."),
            AnalysisSection(key="ampleur", title="Ampleur", text="Les stocks mondiaux de brut sont de 424,6 Mb [D1]. "
                            "Le volume en jeu n'est pas chiffré [F1]."),
            AnalysisSection(key="duree", title="Durée", text="Hypothèse : quelques semaines [F1]."),
            AnalysisSection(key="prix_risque", title="Prix", text="Prime de risque possible sur le Brent [D1]. Soit 12,6 % de plus.")]
    return (Summary(event_id="E", bullets=["Des pétroliers évitent Fujairah [F1]"]),
            Analysis(event_id="E", impact_direction="haussier", horizon="court terme", confidence=0.5, sections=secs))


def test_flagged_sentence_is_removed_not_the_whole_analysis():
    from oil.news.agents import controller
    from oil.news.models import ControlReport
    summ, ana = _ana_for_prune()
    rep = ControlReport(event_id="E", passed=False, issues=[
        "« Les stocks mondiaux de brut sont de 424,6 Mb » : ce sont les stocks commerciaux américains, pas mondiaux."],
        ungrounded_numbers=["12.6"])
    assert controller.prune(rep, summ, ana, {424.6}, {"F1", "D1"})
    text = " ".join(s.text for s in ana.sections)
    assert "mondiaux" not in text and "12,6" not in text and "Prime de risque possible" in text
    assert rep.passed and len(rep.pruned) == 2 and rep.notes[0].startswith("corrigé")


def test_unlocatable_or_english_error_keeps_the_analysis_withheld():
    from oil.news.agents import controller
    from oil.news.models import ControlReport
    summ, ana = _ana_for_prune()
    rep = ControlReport(event_id="E", passed=False, issues=["le raisonnement est faux dans l'ensemble"])
    assert not controller.prune(rep, summ, ana, {424.6}, {"F1", "D1"}) and not rep.passed
    rep = ControlReport(event_id="E", passed=False, issues=[controller.ENGLISH])
    assert not controller.prune(rep, *_ana_for_prune(), {424.6}, {"F1", "D1"})


def test_english_text_is_detected():
    from oil.news.checks import looks_english
    assert looks_english("Six tankers idling near Fujairah and Sohar avoid transfers outside the Strait of Hormuz.")
    assert not looks_english("Des pétroliers évitent la zone de Fujairah et attendent dans le golfe d'Oman.")


def test_same_place_named_differently_is_one_event():
    from oil.news.models import Evidence
    def fact(i, art, ents):
        return Fact(id=f"F{i}", claim="c", quote="q", article_id=art, entities=ents, impact=3,
                    evidence=[Evidence(article_id=art, url=f"https://{art}.com", domain="d", origin=art, quote="q")])
    facts = [fact(1, "A1", ["Oman", "UAE", "Hormuz"]), fact(2, "A2", ["Strait of Hormuz"]),
             fact(3, "A3", ["détroit d'Ormuz", "Fujairah"]), fact(4, "A4", ["Novorossiysk", "Russia"])]
    events = run_news._cluster(facts)
    assert sorted(len(e.fact_ids) for e in events) == [1, 3]
    assert any(e.id.endswith("hormuz") for e in events)


def test_old_analysis_on_a_subject_covered_today_is_not_repeated(tmp_path):
    from datetime import date
    prev = {"updated": "2026-12-09T21:50:00+00:00", "events": [
        {"event": {"id": "E-784-oman", "date": "2026-12-09"}, "analysis": {"sections": []},
         "facts": [{"entities": ["Gulf of Oman", "Hormuz"]}]}]}
    (tmp_path / "news.json").write_text(json.dumps(prev), encoding="utf-8")
    new = [{"event": {"id": "E-784-hormuz"}, "analysis": {"sections": []},
            "facts": [{"entities": ["Strait of Hormuz"]}]}]
    assert run_news._carry_over(tmp_path / "news.json", new, date(2026, 12, 10)) == []


def _hormuz_analysis(subst):
    secs = [AnalysisSection(key="quoi", title="Quoi", text="Des pétroliers évitent les transferts STS hors d'Hormuz [F1]."),
            AnalysisSection(key="ampleur", title="Ampleur", text="Six navires sont concernés [F1]."),
            AnalysisSection(key="substitution", title="Substitution", text=subst),
            AnalysisSection(key="prix_risque", title="Prix", text="Hypothèse : prime de risque sur le Brent [D1].")]
    return (Summary(event_id="E", bullets=["Des pétroliers évitent la zone [F1]"]),
            Analysis(event_id="E", flux_touche="transferts STS dans le golfe d'Oman", impact_direction="haussier",
                     horizon="court terme", confidence=0.5, sections=secs))


# phrase publiée par le run #16 : elle propose comme alternative ce que les faits disent évité
RUN16 = ("Les exportations peuvent être maintenues via les transferts STS déjà en place dans le golfe d'Oman, qui offrent "
         "une capacité de contournement du détroit d'Hormuz, et les stocks de brut disponibles dans les terminaux "
         "régionaux peuvent compenser temporairement la réduction du flux maritime.")


def test_substitution_without_support_is_caught_by_code():
    from oil.news.agents import controller
    from oil.news.models import ControlReport
    summ, ana = _hormuz_analysis(RUN16)
    assert controller.unsupported_substitution(ana) == [RUN16]
    _, ok = _hormuz_analysis("Hypothèse : l'Arabie saoudite pourrait rediriger des volumes via Yanbu.")
    assert controller.unsupported_substitution(ok) == []
    rep = controller.control(_CriticLLM({"erreurs": [], "remarques": []}), "E", summ, ana,
                             [Fact(id="F1", claim="x", quote="q", article_id="A")], set(), {"F1", "D1"})
    assert not rep.passed and controller.prune(rep, summ, ana, set(), {"F1", "D1"})
    sub = next(s for s in ana.sections if s.key == "substitution")
    assert sub.text == controller.NO_SUBSTITUTE and RUN16 in rep.pruned


def test_substitution_flagged_by_reviewer_replaces_the_section():
    from oil.news.agents import controller
    summ, ana = _hormuz_analysis("Les transferts STS du golfe d'Oman restent disponibles [F1].")
    critic = {"erreurs": [], "remarques": [], "substitution_ok": False,
              "substitution_passage": "Les transferts STS du golfe d'Oman restent disponibles",
              "substitution_raison": "les faits disent que ces transferts sont évités"}
    rep = controller.control(_CriticLLM(critic), "E", summ, ana, [Fact(id="F1", claim="x", quote="q", article_id="A")],
                             set(), {"F1", "D1"})
    assert not rep.passed and controller.prune(rep, summ, ana, set(), {"F1", "D1"})
    assert next(s for s in ana.sections if s.key == "substitution").text == controller.NO_SUBSTITUTE


def _f(i, art, claim, quote, confirmed_by=None, ents=()):
    from oil.news.models import Evidence
    ev = [Evidence(article_id=art, url=f"https://{art}.com", domain=f"{art}.com", origin=art, quote=quote)]
    if confirmed_by:
        other, q = confirmed_by
        ev.append(Evidence(article_id=other, url=f"https://{other}.com", domain=f"{other}.com", origin=other, quote=q))
    return Fact(id=f"F{i}", claim=claim, quote=quote, article_id=art, entities=list(ents), impact=2, evidence=ev,
                status=Status.CONFIRMED if confirmed_by else Status.SINGLE)


def test_two_articles_on_the_same_story_make_one_event_without_repeated_facts():
    # cas du run #18 : deux journaux indiens, trois faits communs, publiés en deux brèves presque identiques
    q1, q2 = "India is the third-largest oil importer", "Brent struggled to stay below $90 a barrel"
    facts = [_f(1, "ET", "L'Inde est le troisième importateur mondial de pétrole.", q1, ("HBL", q1)),
             _f(2, "ET", "Le Brent a eu du mal à rester sous 90 dollars le baril.", q2, ("HBL", q2)),
             _f(3, "HBL", "L'Inde, troisième importateur mondial de pétrole, est vulnérable.", q1 + " and is vulnerable"),
             _f(4, "HBL", "Les prix du Brent ont eu du mal à rester sous 90 dollars.", q2),
             _f(5, "HBL", "La roupie a reculé face au dollar.", "the rupee fell against the dollar")]
    kept, merged = run_news._dedupe_facts(facts)
    assert merged == 2 and {f.id for f in kept} == {"F1", "F2", "F5"}
    events = run_news._cluster(kept)
    assert len(events) == 1 and sorted(events[0].fact_ids) == ["F1", "F2", "F5"]


def test_one_shared_generic_fact_does_not_join_two_stories():
    q = "the war pushed oil prices higher"
    facts = [_f(1, "IN", "La guerre a fait monter les prix du pétrole.", q, ("US", q)),
             _f(2, "IN", "La roupie a reculé.", "the rupee fell"),
             _f(3, "US", "L'inflation américaine a ralenti.", "US inflation slowed")]
    events = run_news._cluster(facts)
    assert len(events) == 2 and len({e.id for e in events}) == 2


def test_lookalike_sentences_with_opposite_meaning_are_not_merged():
    a = Fact(id="F1", claim="Les prix du pétrole ont baissé en novembre.", quote="oil prices fell in November", article_id="A")
    b = Fact(id="F2", claim="Les prix du pétrole ont augmenté en novembre.", quote="oil prices rose in November", article_id="B")
    assert run_news._dedupe_facts([a, b])[1] == 0


def test_spot_premium_called_backwardation_is_removed():
    from oil.news.agents import controller
    secs = [AnalysisSection(key="quoi", title="Quoi", text="Des pétroliers évitent la zone [F1]."),
            AnalysisSection(key="duree", title="Durée", text="Hypothèse : quelques semaines [F1]."),
            AnalysisSection(key="prix_risque", title="Prix", text="Le Brent spot est en backwardation de 10,61 $/b [D5]. "
                            "L'écart M1 − M6 du Brent est de 7,05 $/b [D9].")]
    ana = Analysis(event_id="E", impact_direction="haussier", horizon="court terme", confidence=0.5, sections=secs)
    lines = ["[D5] Brent spot moins Brent premier mois à terme, au 8 décembre 2026 = 10.61 $/b",
             "[D9] Brent (NYMEX, financier) : écart M1 − M6 = 7.05 $/b"]
    assert controller.misnamed_curve(ana, lines) == ["Le Brent spot est en backwardation de 10,61 $/b [D5]."]

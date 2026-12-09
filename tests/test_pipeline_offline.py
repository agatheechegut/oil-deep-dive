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

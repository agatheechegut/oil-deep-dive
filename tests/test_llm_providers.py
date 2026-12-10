"""Bascule entre fournisseurs gratuits, sans réseau (transport httpx simulé)."""
import json

import httpx
import pytest

import oil.news.llm as L
from oil.news.llm import FallbackLLM, LLMUnavailable, OpenAICompatLLM, ask
from pydantic import BaseModel


class Out(BaseModel):
    ok: bool


def provider(name, handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatLLM(name, f"https://{name}.test/v1/chat/completions", "k",
                           {"default": "m-small", "analyst": "m-big"}, min_interval=0, client=client, **kw)


def answer(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_quota_exhausted_falls_back(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    gh = provider("groq", lambda r: httpx.Response(429, headers={"retry-after": "86400"}))
    groq = provider("gemini", lambda r: answer('{"ok": true}'))
    llm = FallbackLLM([gh, groq])
    assert ask(llm, "extractor", "s", "u", Out).ok
    assert "m-small" in gh.dead_models and llm.used == {"gemini": 1}
    ask(llm, "extractor", "s", "u", Out)          # github n'est plus retenté
    assert llm.used == {"gemini": 2}


def test_model_per_agent():
    seen = []
    def h(r):
        seen.append(json.loads(r.content)["model"])
        return answer('{"ok": true}')
    p = provider("github", h)
    p.complete_json("extractor", "s", "u"); p.complete_json("analyst", "s", "u")
    assert seen == ["m-small", "m-big"]


def test_retry_without_json_mode():
    calls = []
    def h(r):
        body = json.loads(r.content); calls.append("response_format" in body)
        if "response_format" in body:
            return httpx.Response(400, text="response_format not supported")
        return answer('{"ok": true}')
    assert provider("groq", h).complete_json("x", "s", "u") == '{"ok": true}'
    assert calls == [True, False]


def test_run_budget_and_all_exhausted_returns_none():
    p = provider("github", lambda r: answer('{"ok": true}'), max_calls=1)
    llm = FallbackLLM([p])
    assert ask(llm, "a", "s", "u", Out).ok
    assert ask(llm, "a", "s", "u", Out) is None    # budget épuisé : abandon propre, pas de crash


def test_no_provider_configured(monkeypatch):
    for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "LLM_PROVIDERS"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(LLMUnavailable):
        L.make_llm()


def test_empty_or_html_response_does_not_crash():
    """Réponse 200 vide ou page HTML : l'élément est abandonné, le run continue."""
    p = provider("github", lambda r: httpx.Response(200, text="", headers={"content-type": "text/html"}))
    llm = FallbackLLM([p])
    for _ in range(3):
        assert ask(llm, "extractor", "s", "u", Out) is None
    assert p.exhausted                       # après 3 échecs, on arrête d'insister


def test_network_error_does_not_crash(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    def boom(r):
        raise httpx.ConnectTimeout("timeout")
    assert ask(FallbackLLM([provider("github", boom)]), "a", "s", "u", Out) is None


def test_presets_are_live_providers():
    assert "github" not in L.PRESETS            # GitHub Models fermé le 30/07/2026
    assert L.PRESETS["groq"]["models"]["verifier"] != L.PRESETS["groq"]["models"]["default"]


def test_retired_provider_is_skipped(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDERS", "github,groq")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    assert [p.name for p in L.make_llm().providers] == ["groq"]


def test_reasoning_effort_sent_then_dropped_if_refused():
    bodies = []
    def h(r):
        body = json.loads(r.content); bodies.append(body)
        if "reasoning_effort" in body:
            return httpx.Response(400, text='{"error": "reasoning_effort is not supported"}')
        return answer('{"ok": true}')
    client = httpx.Client(transport=httpx.MockTransport(h))
    p = OpenAICompatLLM("groq", "https://groq.test/v1/chat/completions", "k", {"default": "m"}, min_interval=0,
                        client=client, extra={"m": {"reasoning_effort": "low"}})
    assert p.complete_json("x", "s", "u") == '{"ok": true}'
    assert bodies[0]["reasoning_effort"] == "low" and "reasoning_effort" not in bodies[1]


def test_agents_spread_over_models_with_separate_quotas():
    m = L.PRESETS["groq"]["models"]
    assert len({m["default"], m["extractor"], m["verifier"]}) == 3


def test_exhausted_provider_is_logged_once(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    p = provider("groq", lambda r: httpx.Response(429, headers={"retry-after": "86400"}, text="tokens per day"))
    llm = FallbackLLM([p])
    for _ in range(3):
        ask(llm, "extractor", "s", "u", Out)
    assert any("quota atteint" in x and "tokens per day" in x for x in llm.log)


def test_reasoning_shown_in_content_is_ignored():
    assert json.loads(L._extract_json('<think>je réfléchis {"x": 1}</think>\n{"ok": true}')) == {"ok": True}


def test_overloaded_model_hands_over_to_its_fallback(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    seen = []
    def h(r):
        m = json.loads(r.content)["model"]; seen.append(m)
        return httpx.Response(503, text="over capacity") if m == "qwen" else answer('{"ok": true}')
    client = httpx.Client(transport=httpx.MockTransport(h))
    p = OpenAICompatLLM("groq", "https://groq.test/v1/chat/completions", "k", {"default": "big", "controller": "qwen"},
                        min_interval=0, client=client, fallback={"qwen": "big"})
    assert ask(FallbackLLM([p]), "controller", "s", "u", Out).ok
    assert seen.count("qwen") == 3 and seen[-1] == "big"          # trois essais au plus, puis l'autre modèle


def test_daily_quota_on_one_model_keeps_the_others(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    def h(r):
        m = json.loads(r.content)["model"]
        if m == "qwen":
            return httpx.Response(429, headers={"retry-after": "60"}, text="Rate limit reached on tokens per day (TPD)")
        return answer('{"ok": true}')
    client = httpx.Client(transport=httpx.MockTransport(h))
    p = OpenAICompatLLM("groq", "https://groq.test/v1/chat/completions", "k", {"default": "big", "verifier": "qwen"},
                        min_interval=0, client=client, fallback={"qwen": "big"})
    llm = FallbackLLM([p])
    assert ask(llm, "verifier", "s", "u", Out).ok and "qwen" in p.dead_models and not p.exhausted
    assert ask(llm, "extractor", "s", "u", Out).ok


def test_request_too_large_shrinks_the_answer_budget(monkeypatch):
    slept = []
    monkeypatch.setattr(L.time, "sleep", lambda s: slept.append(s))
    budgets = []
    def h(r):
        b = json.loads(r.content); budgets.append(b["max_tokens"])
        if b["max_tokens"] > 3000:
            return httpx.Response(429, headers={"retry-after": "2"}, text=(
                "Request too large for model `qwen` in organization `org_secret123` service tier `on_demand` "
                "on tokens per minute (TPM): Limit 6000, Requested 6900, please reduce your message size"))
        return answer('{"ok": true}')
    client = httpx.Client(transport=httpx.MockTransport(h))
    p = OpenAICompatLLM("groq", "https://groq.test/v1/chat/completions", "k", {"default": "qwen"}, min_interval=0,
                        client=client, extra={"qwen": {"max_tokens": 4000}})
    assert p.complete_json("x", "s", "u") == '{"ok": true}'
    assert budgets == [4000, 2800] and not slept                 # réduit tout de suite, sans attendre


def test_account_id_never_reaches_the_public_log():
    assert "org_secret" not in L._scrub("Rate limit in organization `org_secret123` service tier")

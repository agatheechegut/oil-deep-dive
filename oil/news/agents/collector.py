"""Agent 1 - Collecteur (sans LLM). Découvre les articles (GDELT et flux RSS), filtre, déduplique,
récupère le texte intégral en respectant robots.txt."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rapidfuzz import fuzz

from ..checks import domain_of, origin_of
from ..models import Article

UA = "Mozilla/5.0 (compatible; OilDeepDive/0.1; +https://github.com/agatheechegut/oil-deep-dive)"
_robots: dict = {}


def allowed_by_robots(url: str) -> bool:
    """Respecte robots.txt : un site qui interdit les robots n'est pas lu."""
    from urllib.parse import urlparse
    from urllib.robotparser import RobotFileParser
    import httpx
    u = urlparse(url)
    base = f"{u.scheme}://{u.netloc}"
    if base not in _robots:
        rp = RobotFileParser()
        try:
            r = httpx.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=10, follow_redirects=True)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:
            rp.parse([])
        _robots[base] = rp
    return _robots[base].can_fetch(UA, url)


def _id(url: str) -> str:
    return "A" + hashlib.sha1(url.encode()).hexdigest()[:10]


def fetch_text(url: str, cache_dir: Path) -> str:
    """Texte principal de la page (trafilatura). Mis en cache : la vérification
    relit exactement le même texte que l'extraction."""
    import httpx
    import trafilatura

    cache_dir.mkdir(parents=True, exist_ok=True)
    cp = cache_dir / (hashlib.sha1(url.encode()).hexdigest() + ".txt")
    if cp.exists():
        return cp.read_text(encoding="utf-8")
    if not allowed_by_robots(url):
        raise PermissionError("interdit par robots.txt")
    r = httpx.get(url, headers={"User-Agent": UA}, timeout=20, follow_redirects=True)
    r.raise_for_status()
    text = trafilatura.extract(r.text, include_comments=False, favor_precision=True) or ""
    cp.write_text(text, encoding="utf-8")
    return text


def gdelt_candidates(ncfg: dict, days: int) -> list[dict]:
    """Articles récents trouvés par l'API DOC 2.0 de GDELT (gratuite, sans clé)."""
    import httpx
    g = ncfg.get("gdelt")
    if not g:
        return []
    try:
        r = httpx.get(g["url"], params={"query": g["query"], "mode": "ArtList", "format": "json",
                                        "maxrecords": str(g.get("max_records", 40)), "timespan": f"{days}d",
                                        "sort": "DateDesc"}, headers={"User-Agent": UA}, timeout=30)
        r.raise_for_status()
        arts = r.json().get("articles", [])
    except Exception as e:
        print(f"[collector] GDELT indisponible : {type(e).__name__} {e}")
        return []
    out = []
    for a in arts:
        pub = None
        try:
            pub = datetime.strptime(a.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            pass
        out.append({"title": a.get("title", ""), "summary": "", "link": a.get("url", ""), "published": pub})
    print(f"[collector] GDELT : {len(out)} articles candidats")
    return out


_STOP = {"oil", "crude", "prices", "price", "brent", "says", "said", "after", "amid", "with", "from", "will",
         "that", "this", "their", "over", "into", "more", "than", "as", "about", "could", "would", "market",
         "markets", "barrel", "barrels", "week", "year", "new"}


def _words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) >= 4 and w not in _STOP}


def by_coverage(cands: list[dict], groups: dict) -> list[dict]:
    """Les histoires reprises par plusieurs médias passent en premier : elles comptent pour le marché,
    et une seconde origine pourra confirmer leurs faits. À égalité, l'ordre d'origine (le plus récent) reste."""
    words = [_words(c["title"]) for c in cands]
    origins = [origin_of(c["link"], groups) for c in cands]
    cover = [sum(1 for j in range(len(cands)) if j != i and origins[j] != origins[i] and len(words[i] & words[j]) >= 2)
             for i in range(len(cands))]
    return [cands[i] for i in sorted(range(len(cands)), key=lambda i: -cover[i])]


def collect(cfg: dict, cache_dir: Path, days: int = 4, limit: int = 60) -> list[Article]:
    import feedparser

    since = datetime.now(timezone.utc) - timedelta(days=days)
    kws = [k.lower() for k in cfg["keywords"]]
    excl = [k.lower() for k in cfg.get("exclude_keywords", [])]
    groups = cfg.get("syndication_groups", {})
    seen: list[Article] = []

    def consider(title, summary, url, pub, feed_name, require_kw=True) -> str:
        blob = (title + " " + summary).lower()
        if (require_kw and not any(k in blob for k in kws)) or any(k in blob for k in excl):
            return "hors_sujet"
        if pub and pub < since:
            return "ancien"
        origin = origin_of(url, groups)
        if any(a.url == url or (a.origin == origin and fuzz.token_set_ratio(a.title, title) > 90) for a in seen):
            return "doublon"
        seen.append(Article(id=_id(url), url=url, domain=domain_of(url), origin=origin,
                            title=title, published=pub, feed=feed_name))
        return "retenu"

    for c in by_coverage(gdelt_candidates(cfg, days), groups):   # la requête GDELT cible déjà le pétrole
        if len(seen) >= max(1, limit // 2):
            break
        consider(c["title"], "", c["link"], c["published"], "GDELT", require_kw=False)

    for feed in cfg["feeds"]:
        if len(seen) >= limit:
            break
        parsed = feedparser.parse(feed["url"], agent=UA)
        n_total, counts = len(parsed.entries), {}
        status = getattr(parsed, "status", "?")
        for e in parsed.entries:
            pub = datetime(*e.published_parsed[:6], tzinfo=timezone.utc) if e.get("published_parsed") else None
            r = consider(e.get("title", ""), e.get("summary", ""), e.get("link", ""), pub, feed["name"])
            counts[r] = counts.get(r, 0) + 1
            if len(seen) >= limit:
                break
        err = f" ERREUR : {parsed.bozo_exception}" if getattr(parsed, "bozo", 0) and not n_total else ""
        print(f"[collector] {feed['name']} : HTTP {status}, {n_total} articles, {counts}{err}")

    for a in seen:
        try:
            a.text = fetch_text(a.url, cache_dir)
        except Exception as exc:  # page inaccessible : l'article ne pourra pas être vérifié
            a.text = ""
            print(f"[collector] texte indisponible {a.url}: {exc}")
    kept = [a for a in seen if len(a.text) > 300]
    print(f"[collector] {len(seen)} articles retenus, {len(kept)} avec un texte lisible")
    return kept


def load_fixture_articles(path: Path, groups: dict) -> list[Article]:
    arts = []
    for raw in json.loads(path.read_text(encoding="utf-8")):
        raw.setdefault("domain", domain_of(raw["url"]))
        raw.setdefault("origin", origin_of(raw["url"], groups))
        raw.setdefault("id", _id(raw["url"]))
        arts.append(Article(**raw))
    return arts

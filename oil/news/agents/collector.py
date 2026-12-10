"""Agent 1 - Collecteur (sans LLM). Découvre les articles (GDELT et flux RSS), filtre, déduplique,
récupère le texte intégral en respectant robots.txt."""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rapidfuzz import fuzz

from ..checks import domain_of, origin_of
from ..models import Article

UA = "Mozilla/5.0 (compatible; OilDeepDive/0.1; +https://github.com/agatheechegut/oil-deep-dive)"
GDELT_WAIT = 15   # secondes avant un nouvel essai après un refus de GDELT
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
    params = {"query": g["query"], "mode": "ArtList", "format": "json", "maxrecords": str(g.get("max_records", 40)),
              "timespan": f"{days}d", "sort": "DateDesc"}
    arts = None
    for attempt in range(3):   # GDELT limite le débit (429) : on réessaie en espaçant les appels
        try:
            r = httpx.get(g["url"], params=params, headers={"User-Agent": UA}, timeout=30)
            if r.status_code == 429 and attempt < 2:
                time.sleep(GDELT_WAIT * (attempt + 1))
                continue
            r.raise_for_status()
            arts = r.json().get("articles", [])
            break
        except Exception as e:
            print(f"[collector] GDELT indisponible : {type(e).__name__} {str(e)[:120]}")
            return []
    if arts is None:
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


def _same_story_copy(a: str, b: str) -> bool:
    """Même dépêche publiée par deux sites : titres quasi identiques."""
    return fuzz.ratio(a.lower(), b.lower()) >= 90


def _same_text(a: str, b: str) -> bool:
    """Même texte à peu de chose près (reprise d'agence sous un autre titre)."""
    return fuzz.ratio(a[:1500], b[:1500]) >= 85


def by_coverage(cands: list[dict], groups: dict) -> list[dict]:
    """Les histoires reprises par plusieurs médias passent en premier : elles comptent pour le marché,
    et une seconde origine pourra confirmer leurs faits. À égalité, l'ordre d'origine (le plus récent) reste."""
    words = [_words(c["title"]) for c in cands]
    origins = [origin_of(c["link"], groups) for c in cands]
    # Un titre identique sur un autre site est une reprise de la même dépêche (agence, groupe de presse) :
    # seule une couverture rédigée autrement compte.
    cover = [sum(1 for j in range(len(cands)) if j != i and origins[j] != origins[i] and len(words[i] & words[j]) >= 2
                 and not _same_story_copy(cands[i]["title"], cands[j]["title"]))
             for i in range(len(cands))]
    return [cands[i] for i in sorted(range(len(cands)), key=lambda i: -cover[i])]


def collect(cfg: dict, cache_dir: Path, days: int = 4, limit: int = 60) -> list[Article]:
    import feedparser

    since = datetime.now(timezone.utc) - timedelta(days=days)
    kws = [k.lower() for k in cfg["keywords"]]
    excl = [k.lower() for k in cfg.get("exclude_keywords", [])]
    groups = cfg.get("syndication_groups", {})
    seen: list[Article] = []
    fetches = [0]

    def consider(title, summary, url, pub, feed_name, require_kw=True) -> str:
        blob = (title + " " + summary).lower()
        if (require_kw and not any(k in blob for k in kws)) or any(k in blob for k in excl):
            return "hors_sujet"
        if pub and pub < since:
            return "ancien"
        origin = origin_of(url, groups)
        if any(a.url == url or (a.origin == origin and fuzz.token_set_ratio(a.title, title) > 90) for a in seen):
            return "doublon"
        if any(_same_story_copy(a.title, title) for a in seen):
            return "reprise"           # même dépêche sur un autre site : ni une place, ni une confirmation
        # Le texte est lu tout de suite : un article payant ou illisible ne prend pas la place d'un autre.
        if fetches[0] >= 4 * limit:
            return "plafond_lectures"
        fetches[0] += 1
        try:
            text = fetch_text(url, cache_dir)
        except Exception as exc:
            print(f"[collector] texte indisponible {url}: {type(exc).__name__} {str(exc)[:100]}")
            return "illisible"
        if len(text) <= 300:
            return "illisible"
        if any(_same_text(a.text, text) for a in seen):
            return "reprise"
        seen.append(Article(id=_id(url), url=url, domain=domain_of(url), origin=origin,
                            title=title, published=pub, feed=feed_name, text=text))
        return "retenu"

    gcounts: dict[str, int] = {}
    for c in by_coverage(gdelt_candidates(cfg, days), groups):   # la requête GDELT cible déjà le pétrole
        if len(seen) >= max(1, limit // 2):
            break
        r = consider(c["title"], "", c["link"], c["published"], "GDELT", require_kw=False)
        gcounts[r] = gcounts.get(r, 0) + 1
    if gcounts:
        print(f"[collector] GDELT : {gcounts}")

    # Flux RSS lus à tour de rôle (un article retenu par flux et par tour) : plusieurs médias,
    # donc des faits qui peuvent être confirmés par une seconde origine.
    feeds = []
    for feed in cfg["feeds"]:
        parsed = feedparser.parse(feed["url"], agent=UA)
        err = f" ERREUR : {parsed.bozo_exception}" if getattr(parsed, "bozo", 0) and not parsed.entries else ""
        feeds.append({"name": feed["name"], "entries": list(parsed.entries), "pos": 0, "counts": {},
                      "status": getattr(parsed, "status", "?"), "err": err})
    progress = True
    while len(seen) < limit and progress:
        progress = False
        for f in feeds:
            while f["pos"] < len(f["entries"]) and len(seen) < limit:
                e = f["entries"][f["pos"]]
                f["pos"] += 1
                progress = True
                pub = datetime(*e.published_parsed[:6], tzinfo=timezone.utc) if e.get("published_parsed") else None
                r = consider(e.get("title", ""), e.get("summary", ""), e.get("link", ""), pub, f["name"])
                f["counts"][r] = f["counts"].get(r, 0) + 1
                if r == "retenu":
                    break
    for f in feeds:
        print(f"[collector] {f['name']} : HTTP {f['status']}, {len(f['entries'])} articles, {f['counts']}{f['err']}")

    print(f"[collector] {len(seen)} articles retenus (texte lisible), {fetches[0]} pages lues, "
          f"origines : {sorted({a.origin for a in seen})}")
    return seen


def load_fixture_articles(path: Path, groups: dict) -> list[Article]:
    arts = []
    for raw in json.loads(path.read_text(encoding="utf-8")):
        raw.setdefault("domain", domain_of(raw["url"]))
        raw.setdefault("origin", origin_of(raw["url"], groups))
        raw.setdefault("id", _id(raw["url"]))
        arts.append(Article(**raw))
    return arts

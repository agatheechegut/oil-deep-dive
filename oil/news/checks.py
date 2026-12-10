"""Contrôles déterministes. Aucun LLM ici : ce sont les garde-fous qui ne peuvent pas halluciner."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

from rapidfuzz import fuzz

QUOTE_MIN_SCORE = 95.0   # tolère apostrophes typographiques, espaces, tirets
_NUM_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:[ , ]\d{3})+|\d+)(?:[.,](\d+))?")
_REF_RE = re.compile(r"\[([FD]\d+)\]")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"[‐-―]", "-", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_score(quote: str, text: str) -> float:
    """Score 0-100 : la citation apparaît-elle dans le texte source ?"""
    q, t = normalize(quote), normalize(text)
    if not q or not t:
        return 0.0
    if q in t:
        return 100.0
    return float(fuzz.partial_ratio(q, t))


def quote_found(quote: str, text: str, min_score: float = QUOTE_MIN_SCORE) -> tuple[bool, float]:
    s = quote_score(quote, text)
    return s >= min_score, s


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def origin_of(url: str, syndication_groups: dict[str, list[str]]) -> str:
    """Deux reprises de la même dépêche Reuters ne font pas deux sources."""
    d = domain_of(url)
    full = d + urlparse(url).path
    for group, members in syndication_groups.items():
        for m in members:
            if d == m or d.endswith("." + m) or full.startswith(m):
                return group
    return d


def to_number(raw: str) -> float:
    s = raw.replace(" ", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    return float(s)


_SCALE_RE = re.compile(r"\s*(milliards?|billions?|bn|millions?|mn|thousands?|milliers?)\b", re.I)
_SCALES = (("milliard", 1e9), ("billion", 1e9), ("bn", 1e9), ("million", 1e6), ("mn", 1e6),
           ("thousand", 1e3), ("millier", 1e3))


def readings(m: re.Match, text: str) -> list[tuple[float, float, bool]]:
    """Lectures possibles d'un nombre trouvé dans `text` : (valeur, tolérance d'arrondi, avec multiplicateur).

    « 424,555 » est ambigu (milliers en anglais, décimales en français) : les deux lectures
    sont gardées. « 1.4 million » donne 1,4 et 1 400 000.
    """
    s = re.sub(r"[  ]", "", m.group(0))
    out = []
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        dec = len(s.split(".")[1]) if "." in s else 0
        out.append((float(s.replace(",", "")), 0.5 * 10 ** -dec, False))
        if re.fullmatch(r"\d{1,3},\d{3}", s):
            out.append((float(s.replace(",", ".")), 0.0005, False))
    else:
        dec = len(m.group(2)) if m.group(2) else 0
        out.append((float(s.replace(",", ".")), 0.5 * 10 ** -dec, False))
    sc = _SCALE_RE.match(text, m.end())
    if sc:
        word = sc.group(1).lower()
        k = next(v for w, v in _SCALES if word.startswith(w))
        out += [(v * k, tol * k, True) for v, tol, _ in out]
    return out


_FR_SCALE = {1e9: ("milliard", "milliards"), 1e6: ("million", "millions"), 1e3: ("millier", "milliers")}


def _scaled(text: str) -> list[tuple[float, float, re.Match, re.Match]]:
    """(valeur de base, multiplicateur, nombre, mot d'échelle) pour chaque « 716 million(s) » du texte."""
    out = []
    for m in _NUM_RE.finditer(text):
        sc = _SCALE_RE.match(text, m.end())
        if not sc:
            continue
        try:
            base = readings(m, text)[0][0]
        except ValueError:
            continue
        k = next(v for w, v in _SCALES if sc.group(1).lower().startswith(w))
        out.append((base, k, m, sc))
    return out


def fix_scale_words(claim: str, quote: str) -> str:
    """Corrige un ordre de grandeur mal traduit : « 716 million tons » rendu par « 716 milliards de tonnes »
    redevient « 716 millions ». Le mot de la citation fait foi ; un nombre sans mot d'échelle n'est pas touché."""
    in_quote = {}
    for base, k, _, _ in _scaled(quote):
        in_quote.setdefault(base, set()).add(k)
    for base, k, m, sc in reversed(_scaled(claim)):
        ks = in_quote.get(base)
        if ks and k not in ks and len(ks) == 1:
            good = next(iter(ks))
            if good in _FR_SCALE:
                word = _FR_SCALE[good][1 if base >= 2 else 0]
                start = sc.start(1)
                claim = claim[:start] + word + claim[sc.end(1):]
    return claim


def fr_decimals(text: str) -> str:
    """Virgule décimale française dans un texte publié : « 17.15 $/b » devient « 17,15 $/b »."""
    return re.sub(r"(?<![\w.])(\d+)\.(\d+)(?!\w|\.\d)", r"\1,\2", text)


def extract_numbers(text: str) -> list[float]:
    """Chiffres significatifs d'un texte, avec toutes leurs lectures (ignore les références [F1])."""
    clean = _REF_RE.sub(" ", text)
    out = []
    for m in _NUM_RE.finditer(clean):
        try:
            out += [v for v, _, _ in readings(m, clean)]
        except ValueError:
            continue
    return out


def numbers_grounded(text: str, allowed: set[float], rel_tol: float = 0.005,
                     ignore_small: int = 10) -> list[float]:
    """Retourne les chiffres du texte qui n'existent dans AUCUNE source autorisée.

    `allowed` contient les chiffres des faits vérifiés et de la couche données
    (y compris les résultats calculés par code). Les entiers < ignore_small
    (énumérations, "5 questions") sont tolérés.
    """
    bad = []
    clean = _REF_RE.sub(" ", text)
    for m in _NUM_RE.finditer(clean):
        try:
            rs = readings(m, clean)
        except ValueError:
            continue
        n = rs[0][0]
        if n < ignore_small and float(n).is_integer():
            continue
        # "1,5 %" accepte 1,54 ; "23 %" accepte 23,04 ; "1,4 million" accepte 1 430 000
        if any(abs(v - a) <= max(rel_tol * abs(a), tol if (abs(a) < 1000 or scaled) else 0, 1e-9)
               for v, tol, scaled in rs for a in allowed):
            continue
        bad.append(n)
    return bad


_EN_WORDS = {"the", "and", "of", "to", "is", "are", "was", "were", "have", "has", "with", "near", "from", "that",
             "which", "for", "their", "this", "been", "will", "would", "could", "its", "into", "over"}
_FR_WORDS = {"le", "la", "les", "des", "du", "de", "et", "est", "sont", "dans", "pour", "avec", "qui", "que", "une",
             "un", "au", "aux", "sur", "par", "ont", "été", "cette", "ces", "leur", "se"}


def looks_english(text: str) -> bool:
    """Texte rédigé en anglais (le site est en français) : plus de mots-outils anglais que français."""
    words = re.findall(r"[a-zàâçéèêëîïôûùüÿœ']+", text.lower())
    en = sum(w in _EN_WORDS for w in words)
    fr = sum(w in _FR_WORDS for w in words)
    return en >= 3 and en > fr


_SENT_SPLIT = re.compile(r"(?<=[.!?;])\s+(?=\S)")


def sentences(text: str) -> list[str]:
    return [s for s in _SENT_SPLIT.split(text.strip()) if s.strip()]


def refs_in(text: str) -> set[str]:
    return set(_REF_RE.findall(text))


def unknown_refs(text: str, known: set[str]) -> list[str]:
    return sorted(refs_in(text) - known)

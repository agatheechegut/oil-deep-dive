"""Chemins et configuration partagés."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "oil.yaml"
SITE_DATA = ROOT / "site" / "data"
HISTORY = ROOT / "data" / "history"
REFERENCE = ROOT / "data" / "reference"
FIXTURES = ROOT / "tests" / "fixtures"
CACHE = ROOT / ".cache"


@lru_cache(maxsize=1)
def config() -> dict:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def ensure_fixtures() -> None:
    """Les données de test fictives sont générées à la demande (elles ne sont pas versionnées)."""
    import runpy
    for name, marker in (("make_market_fixtures.py", FIXTURES / "market" / "oil_bulletin.xlsx"),
                         ("make_news_fixtures.py", FIXTURES / "news" / "articles.json")):
        if not marker.exists():
            runpy.run_path(str(FIXTURES / name), run_name="__main__")

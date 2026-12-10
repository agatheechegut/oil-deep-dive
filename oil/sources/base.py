"""Ce que chaque connecteur renvoie : des données ET l'état de la source.

Un connecteur ne lève jamais d'exception vers le haut : une source en panne donne un
statut « erreur » avec le message, et le site l'affiche. Aucun chiffre n'est inventé
pour combler un trou.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class SourceStatus:
    id: str
    label: str
    url: str
    status: str = "ok"            # ok | partiel | erreur | test
    fetched_at: str = field(default_factory=now_iso)
    last_period: str | None = None
    detail: str = ""
    optional: bool = False        # une panne n'alerte pas le bandeau du site

    def fail(self, detail: str) -> "SourceStatus":
        self.status, self.detail = "erreur", detail[:300]
        return self


@dataclass
class Fetched:
    status: SourceStatus
    data: Any = None

"""Note hebdomadaire de la DGEC « Cours, prix et marges des produits pétroliers ».

Phase 1 : le connecteur trouve la dernière note publiée (un vendredi) et garde son lien et
le texte extrait du PDF dans le cache. L'extraction des chiffres (Brent daté, marge brute
de raffinage, décomposition du prix) sera réglée sur un vrai PDF : tant qu'elle ne l'est pas,
aucun chiffre de la note n'est publié.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from .base import Fetched, SourceStatus


def recent_fridays(today: date, n: int = 4) -> list[date]:
    d = today - timedelta(days=(today.weekday() - 4) % 7)
    return [d - timedelta(weeks=i) for i in range(n)]


def fetch_latest(cfg: dict, today: date, cache_dir: Path, offline: bool = False, client=None) -> Fetched:
    c = cfg["dgec"]
    st = SourceStatus(id="dgec", label="DGEC, note hebdomadaire sur les prix et marges pétroliers",
                      url="https://www.ecologie.gouv.fr/", status="test" if offline else "ok", optional=True)
    if offline:
        st.detail = "non interrogée en mode test"
        return Fetched(st, {})
    try:
        import httpx
        client = client or httpx.Client(timeout=httpx.Timeout(30, connect=15), follow_redirects=True)
        for d in recent_fridays(today):
            url = c["url_pattern"].format(date=d.strftime(c["date_format"]))
            r = client.get(url)
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                cache_dir.mkdir(parents=True, exist_ok=True)
                pdf = cache_dir / f"dgec-{d.isoformat()}.pdf"
                pdf.write_bytes(r.content)
                text = ""
                try:
                    from pypdf import PdfReader
                    text = "\n".join(p.extract_text() or "" for p in PdfReader(str(pdf)).pages)
                    (cache_dir / f"dgec-{d.isoformat()}.txt").write_text(text, encoding="utf-8")
                except Exception as e:  # le lien reste utile même sans texte
                    st.detail = f"texte non extrait : {e}"
                st.url, st.last_period = url, d.isoformat()
                st.status = "partiel"
                st.detail = st.detail or "note trouvée ; extraction des chiffres pas encore activée"
                return Fetched(st, {"url": url, "date": d.isoformat(), "chars": len(text)})
        return Fetched(st.fail("aucune note trouvée sur les quatre derniers vendredis"), {})
    except Exception as e:
        return Fetched(st.fail(f"{type(e).__name__} : {e}"), {})

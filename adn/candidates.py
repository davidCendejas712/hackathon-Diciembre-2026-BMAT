"""Audio de un candidato de BMAT (titulo + artista) buscandolo en YouTube.

BMAT dice que obra suena y que grabaciones conoce, pero no da su audio. Para escucharlas
(y analizarlas con Essentia) se busca «artista - titulo» en YouTube con yt-dlp, solo para
encontrar el video: la descarga la hace BMAT (GET /v1/youtube/{id}), como el resto del proyecto.
"""
import hashlib
import json
import logging

from .config import CACHE
from .dna import norm

log = logging.getLogger(__name__)

RESULTS = 6
MAX_SECONDS = 15 * 60
# Palabras que delatan otra grabacion distinta a la pedida (si no estan en el titulo pedido).
_OFF = {"cover", "karaoke", "instrumental", "lyrics", "letra", "reaction", "tutorial", "remix", "live", "vivo", "8d", "slowed"}


def _score(entry: dict, title: str, artist: str) -> float:
    """Cuanto se parece un resultado de YouTube a «artista - titulo»."""
    found = set(norm(f"{entry.get('title') or ''} {entry.get('channel') or ''}").split())
    want_title = [t for t in norm(title).split() if len(t) > 1]
    want_artist = [t for t in norm(artist).split() if len(t) > 1]
    score = sum(t in found for t in want_title) / max(1, len(want_title))
    score += sum(t in found for t in want_artist) / max(1, len(want_artist))
    asked = set(norm(title).split())
    score -= 0.5 * len((found & _OFF) - asked)
    if norm(artist) and norm(artist) in norm(entry.get("channel") or ""):
        score += 0.3  # canal oficial del artista (o «Artista - Topic»)
    duration = entry.get("duration") or 0
    if not 60 <= duration <= MAX_SECONDS:
        score -= 1
    return score


def find(title: str, artist: str) -> dict | None:
    """El video de YouTube que mejor encaja con la grabacion, o None. Se guarda en .cache/search."""
    key = hashlib.sha1(f"{norm(artist)}|{norm(title)}".encode()).hexdigest()[:16]
    cached = CACHE / "search" / f"{key}.json"
    if cached.exists():
        return json.loads(cached.read_text(encoding="utf-8"))

    import yt_dlp

    query = f"ytsearch{RESULTS}:{artist} - {title}"
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}) as ydl:
        entries = (ydl.extract_info(query, download=False) or {}).get("entries") or []
    ranked = sorted(entries, key=lambda e: -_score(e, title, artist))
    best = ranked[0] if ranked and _score(ranked[0], title, artist) >= 1.0 else None
    found = {"id": best["id"], "title": best.get("title"), "channel": best.get("channel"),
             "duration": best.get("duration")} if best else None
    log.info("YouTube para %s - %s: %s", artist, title, found)
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    return found

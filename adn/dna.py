"""Convierte las coincidencias crudas de BMAT en el ADN de la cancion.

Funciones puras (sin red): reciben lo que devolvio /v1/match y montan
  - segments: la linea de tiempo, que obra suena en cada tramo
  - works:    las obras que aparecen, con autores y otras versiones conocidas
  - kind:     original / version / popurri / desconocido
"""
import math
import re
import unicodedata

CELL = 10  # `hendu` trabaja con vectores de 10 s: los tramos caen en esa rejilla
MIN_WORK_SECONDS = 20  # una obra que suena menos no cuenta para decidir el tipo
MAX_VERSIONS = 12
_STOPWORDS = {"the", "and", "feat", "ft", "los", "las", "con", "official", "vevo", "music", "topic"}


def norm(text: str | None) -> str:
    """Minusculas, sin acentos ni signos: para comparar titulos y artistas."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _work_id(match: dict) -> str:
    iswc = (match.get("work") or {}).get("iswc")
    if iswc:
        return iswc
    rec = match.get("top_recording") or match["closest_recording"]
    title = re.sub(r"\(.*?\)|\[.*?\]", "", rec.get("title") or "")
    return f"rec:{norm(title)}|{norm(rec.get('artist'))}"


def _artist_in_video(artist: str | None, video: dict) -> bool:
    """¿El artista de la obra es quien firma el video? (si no, huele a version)"""
    haystack = set(norm(f"{video.get('title') or ''} {video.get('channel') or ''}").split())
    tokens = [t for t in norm(artist).split() if len(t) > 2 and t not in _STOPWORDS]
    return bool(tokens) and any(t in haystack or any(t in h for h in haystack) for t in tokens)


def build(video: dict, duration: float, matches: list[dict]) -> dict:
    cells = math.ceil(duration / CELL)
    best: list[dict | None] = [None] * cells
    works: dict[str, dict] = {}

    for m in matches:
        wid = _work_id(m)
        rec = m.get("top_recording") or m["closest_recording"]
        work = works.setdefault(wid, {
            "id": wid,
            "title": rec.get("title") or "Sin título",
            "artist": rec.get("artist") or "Desconocido",
            "iswc": (m.get("work") or {}).get("iswc"),
            "writers": (m.get("work") or {}).get("writers") or [],
            "spotify_popularity": (m.get("top_recording") or {}).get("spotify_popularity"),
            "broadcast_plays": (m.get("top_recording") or {}).get("vericast_popularity"),
            "_versions": {},
        })
        # Otras grabaciones de la misma obra: la mas cercana y las de `other_matches`.
        others = [{**m["closest_recording"], "confidence": m["confidence"]}, *m.get("other_matches", [])]
        for o in others:
            key = (norm(o.get("title")), norm(o.get("artist")))
            if key == (norm(work["title"]), norm(work["artist"])):
                continue
            seen = work["_versions"].setdefault(key, {"title": o.get("title"), "artist": o.get("artist"), "confidence": 0})
            seen["confidence"] = max(seen["confidence"], o.get("confidence") or 0)
        # Cada celda de 10 s se la queda la coincidencia con mas confianza.
        for c in range(int(m["start"] // CELL), min(cells, math.ceil(m["end"] / CELL))):
            if best[c] is None or m["confidence"] > best[c]["confidence"]:
                best[c] = {**m, "_work": wid}

    segments = []
    for c, m in enumerate(best):
        wid = m["_work"] if m else None
        if segments and segments[-1]["work"] == wid:
            segments[-1]["end"] = min(duration, (c + 1) * CELL)
            if m and m["confidence"] > segments[-1]["confidence"]:
                segments[-1].update(confidence=m["confidence"], closest=m["closest_recording"])
            continue
        segments.append({
            "start": c * CELL, "end": min(duration, (c + 1) * CELL), "work": wid,
            "confidence": m["confidence"] if m else None,
            "closest": m["closest_recording"] if m else None,
            "reference_start": m.get("reference_start") if m else None,
        })

    identified = sum(s["end"] - s["start"] for s in segments if s["work"])
    for work in works.values():
        versions = sorted(work.pop("_versions").values(), key=lambda v: -v["confidence"])
        work["versions"], work["versions_total"] = versions[:MAX_VERSIONS], len(versions)
        work["seconds"] = round(sum(s["end"] - s["start"] for s in segments if s["work"] == work["id"]))
        work["by_video_artist"] = _artist_in_video(work["artist"], video)
    # Orden de aparicion en la cancion; las obras que perdieron todas sus celdas se descartan.
    order = list(dict.fromkeys(s["work"] for s in segments if s["work"]))
    ranked = [works[w] for w in order]

    relevant = [w for w in ranked if w["seconds"] >= MIN_WORK_SECONDS] or ranked
    main = max(relevant, key=lambda w: w["seconds"], default=None)
    if main is None:
        kind = "desconocido"
    elif len(relevant) >= 3 and main["seconds"] < identified / 2:
        kind = "popurri"
    elif not main["by_video_artist"]:
        kind = "version"
    else:
        kind = "original"

    return {
        "video": {**video, "duration": round(duration)},
        "kind": kind,
        "main_work": main["id"] if main else None,
        "identified_seconds": round(identified),
        "segments": segments,
        "works": ranked,
    }

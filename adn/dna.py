"""Convierte las coincidencias crudas de BMAT en el ADN de la cancion.

Funciones puras (sin red): reciben lo que devolvio /v1/match y montan
  - segments: en que tramos suena cada obra (dos obras pueden solaparse: mashup)
  - works:    las obras que aparecen, con autores y otras versiones conocidas
  - kind:     original / version / popurri / mashup / desconocido
"""
import math
import re
import unicodedata

CELL = 5  # rejilla de la linea de tiempo; `hendu` da tramos en multiplos de 10 s, `attune` mas finos
# Por debajo de esto la coincidencia se pinta como debil. Son los valores "tipicos de una
# buena coincidencia" de la guia de BMAT, no umbrales exactos (cada preset tiene su escala).
WEAK_BELOW = {"hendu": 60, "attune": 5}
MIN_WORK_SECONDS = 20  # una obra que suena menos no cuenta para decidir el tipo
MAX_VERSIONS = 12
MASHUP_OVERLAP_SECONDS = 30  # a partir de aqui, dos obras sonando a la vez es un mashup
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


def _preset(match: dict) -> str:
    return match.get("preset", "hendu")


def _weak(match: dict) -> bool:
    return match["confidence"] < WEAK_BELOW[_preset(match)]


def _rank(match: dict) -> tuple:
    """Para elegir entre dos coincidencias de la misma obra: antes `hendu`, luego la confianza."""
    return (_preset(match) == "hendu", match["confidence"])


def build(video: dict, duration: float, matches: list[dict]) -> dict:
    cells = math.ceil(duration / CELL)
    lanes: dict[str, dict[int, dict]] = {}  # obra -> celda de 10 s -> mejor coincidencia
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
        # Cada obra tiene su propio carril: si dos suenan a la vez, se conservan las dos.
        lane = lanes.setdefault(wid, {})
        first = min(cells - 1, round(m["start"] / CELL))
        for c in range(first, min(cells, max(first + 1, round(m["end"] / CELL)))):
            if c not in lane or _rank(m) > _rank(lane[c]):
                lane[c] = m

    def cell_end(c: int) -> float:
        return min(duration, (c + 1) * CELL)

    segments = []
    for wid, lane in lanes.items():
        for c in sorted(lane):
            m, last = lane[c], segments[-1] if segments else None
            if last and last["work"] == wid and last["end"] == c * CELL:
                last["end"] = cell_end(c)
                if _rank(m) > (last["preset"] == "hendu", last["confidence"]):
                    last.update(confidence=m["confidence"], closest=m["closest_recording"],
                                preset=_preset(m), weak=_weak(m))
                continue
            segments.append({"start": c * CELL, "end": cell_end(c), "work": wid, "confidence": m["confidence"],
                             "preset": _preset(m), "weak": _weak(m),
                             "closest": m["closest_recording"], "reference_start": m.get("reference_start")})
    segments.sort(key=lambda s: s["start"])

    sounding = [sum(c in lane for lane in lanes.values()) for c in range(cells)]
    identified = sum(cell_end(c) - c * CELL for c in range(cells) if sounding[c] >= 1)
    overlap = sum(cell_end(c) - c * CELL for c in range(cells) if sounding[c] >= 2)
    for work in works.values():
        versions = sorted(work.pop("_versions").values(), key=lambda v: -v["confidence"])
        work["versions"], work["versions_total"] = versions[:MAX_VERSIONS], len(versions)
        work["seconds"] = round(sum(s["end"] - s["start"] for s in segments if s["work"] == work["id"]))
        work["by_video_artist"] = _artist_in_video(work["artist"], video)
    # Orden de aparicion en la cancion.
    ranked = [works[w] for w in dict.fromkeys(s["work"] for s in segments)]

    relevant = [w for w in ranked if w["seconds"] >= MIN_WORK_SECONDS] or ranked
    main = max(relevant, key=lambda w: w["seconds"], default=None)
    if main is None:
        kind = "desconocido"
    elif len(relevant) >= 2 and overlap >= MASHUP_OVERLAP_SECONDS:
        kind = "mashup"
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
        "overlap_seconds": round(overlap),
        "segments": segments,
        "works": ranked,
    }

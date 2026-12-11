"""Parecido musical entre un video y un candidato de BMAT, seccion a seccion.

1. Busca el candidato en YouTube (o usa el enlace que se le pase) y lo descarga con BMAT.
2. Segmenta y describe los dos audios con Essentia (structure.analyze).
3. Cruza las secciones (similarity.compare): que partes se parecen mucho y cuales poco.

Emite eventos como scan.analyze: step, candidate, similarity. Lanza BmatError si BMAT falla.
"""
from collections.abc import Iterator

from . import bmat, candidates, similarity, structure

SECTION_FIELDS = ("start", "end", "label", "key", "scale", "bpm", "loudness", "onset_rate", "genres")


class NotFound(Exception):
    """No hay audio del candidato: el mensaje se puede enseñar tal cual."""


def _public(song: dict) -> dict:
    """Lo que necesita la web de un analisis (sin las secuencias, que pesan)."""
    return {"duration": song["duration"], "bpm": song["bpm"], "key": song["key"], "scale": song["scale"],
            "genres": song["genres"],
            "sections": [{k: s[k] for k in SECTION_FIELDS} | {"voiced": s["melody"]["voiced"]} for s in song["sections"]]}


def run(query_id: str, title: str | None, artist: str | None, candidate_id: str | None = None) -> Iterator[dict]:
    if candidate_id:
        candidate = {"id": candidate_id, "title": None, "channel": None, "duration": None}
    else:
        yield {"event": "step", "message": f"Buscando «{title}» de {artist} en YouTube…"}
        candidate = candidates.find(title or "", artist or "")
        if not candidate:
            raise NotFound(f"No encuentro «{title}» de {artist} en YouTube. Pega tú el enlace del candidato.")
    if candidate["id"] == query_id:
        raise NotFound("El candidato es el mismo vídeo que la consulta: elige otra grabación.")
    yield {"event": "candidate", "candidate": {**candidate, "requested": {"title": title, "artist": artist}}}

    yield {"event": "step", "message": "Descargando los dos audios con BMAT…"}
    query_path = bmat.youtube_audio(query_id)
    candidate_path = bmat.youtube_audio(candidate["id"])

    yield {"event": "step", "message": "Segmentando y escuchando con Essentia (melodía, armonía, ritmo, timbre y género)…"}
    query = structure.analyze(query_path, query_id)
    other = structure.analyze(candidate_path, candidate["id"])

    yield {"event": "similarity", "query": {"id": query_id, **_public(query)},
           "candidate": {**candidate, **_public(other)}, "comparison": similarity.compare(query, other)}

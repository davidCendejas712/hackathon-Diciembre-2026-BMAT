"""Servidor web del prototipo.

    python -m adn.server            # http://localhost:8000

GET /api/analyze?url=...   ADN de un video. Streaming: un evento JSON por linea.
GET /api/compare?a=...&b=... Prueba de paternidad entre dos videos. Streaming igual que analyze
                           (eventos con "side": "a"/"b") y al final {"event": "comparison"}.
GET /api/library           Arbol genealogico de todo lo analizado (JSON normal).
"""
import json
import logging
from collections.abc import Iterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import bmat, kinship
from .config import WEB
from .scan import analyze, parse_video_id

log = logging.getLogger(__name__)
app = FastAPI(title="El ADN de una canción")

BMAT_MESSAGES = {
    "missing_token": "Falta el token de BMAT: define HACKATHON_TOKEN antes de arrancar el servidor.",
    "unauthorized": "El token de BMAT no es válido.",
    "youtube_unavailable": "YouTube no deja descargar ese vídeo (privado, eliminado o bloqueado). Prueba con otro.",
    "youtube_failed": "YouTube ha bloqueado la descarga. Vuelve a intentarlo en unos minutos.",
    "youtube_too_large": "El vídeo es demasiado largo para analizarlo.",
    "busy": "El servidor de BMAT está saturado. Vuelve a intentarlo en unos segundos.",
}


def _line(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"


def _safely(events: Iterator[dict], what: str) -> Iterator[str]:
    """Serializa los eventos y convierte cualquier fallo en un evento `error` legible."""
    try:
        for event in events:
            yield _line(event)
    except bmat.BmatError as e:
        log.warning("BMAT fallo con %s: %s (request_id=%s)", what, e, e.request_id)
        message = BMAT_MESSAGES.get(e.code, f"El servidor de BMAT ha fallado ({e.status} {e.code}). Vuelve a intentarlo.")
        yield _line({"event": "error", "message": message, "request_id": e.request_id})
    except Exception:  # que el navegador reciba siempre un final legible
        log.exception("Error analizando %s", what)
        yield _line({"event": "error", "message": "Error interno al analizar el vídeo."})


def _compare(id_a: str, id_b: str) -> Iterator[dict]:
    results = {}
    for side, video_id in (("a", id_a), ("b", id_b)):
        for event in analyze(video_id):
            if event["event"] == "dna":
                results[side] = event["dna"]
            elif event["event"] == "story":
                results[side]["story"] = event["story"]
            yield {**event, "side": side}
    yield {"event": "comparison", "a": kinship.summary(results["a"]), "b": kinship.summary(results["b"]),
           **kinship.relation(results["a"], results["b"])}


@app.get("/api/analyze")
def api_analyze(url: str, refresh: bool = False) -> StreamingResponse:
    video_id = parse_video_id(url)
    if not video_id:
        raise HTTPException(422, "Eso no parece un enlace de YouTube.")
    return StreamingResponse(_safely(analyze(video_id, refresh), video_id), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/compare")
def api_compare(a: str, b: str) -> StreamingResponse:
    id_a, id_b = parse_video_id(a), parse_video_id(b)
    if not id_a or not id_b:
        raise HTTPException(422, "Hacen falta dos enlaces de YouTube.")
    if id_a == id_b:
        raise HTTPException(422, "Son el mismo vídeo: pega dos enlaces distintos.")
    return StreamingResponse(_safely(_compare(id_a, id_b), f"{id_a} vs {id_b}"), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/library")
def api_library() -> dict:
    return kinship.library(kinship.cached_results())


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB), name="web")


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    uvicorn.run(app, host="127.0.0.1", port=8000)

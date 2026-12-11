"""Servidor web del prototipo.

    python -m adn.server            # http://localhost:8000

GET /api/analyze?url=... responde en streaming, un evento JSON por linea, para que la
web pinte el ADN segun llegan las ventanas.
"""
import json
import logging
from collections.abc import Iterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import bmat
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


def _events(video_id: str, refresh: bool) -> Iterator[str]:
    try:
        for event in analyze(video_id, refresh):
            yield json.dumps(event, ensure_ascii=False) + "\n"
    except bmat.BmatError as e:
        log.warning("BMAT fallo con %s: %s (request_id=%s)", video_id, e, e.request_id)
        message = BMAT_MESSAGES.get(e.code, f"El servidor de BMAT ha fallado ({e.status} {e.code}). Vuelve a intentarlo.")
        yield json.dumps({"event": "error", "message": message, "request_id": e.request_id}, ensure_ascii=False) + "\n"
    except Exception:  # que el navegador reciba siempre un final legible
        log.exception("Error analizando %s", video_id)
        yield json.dumps({"event": "error", "message": "Error interno al analizar el vídeo."}) + "\n"


@app.get("/api/analyze")
def api_analyze(url: str, refresh: bool = False) -> StreamingResponse:
    video_id = parse_video_id(url)
    if not video_id:
        raise HTTPException(422, "Eso no parece un enlace de YouTube.")
    return StreamingResponse(_events(video_id, refresh), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB), name="web")


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    uvicorn.run(app, host="127.0.0.1", port=8000)

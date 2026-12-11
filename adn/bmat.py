"""Cliente de la BMAT Hackathon Music API (https://hackathon-api.bmat.me/llms.txt).

Todo lo que se pide se guarda en .cache/: la misma entrada da siempre la misma salida,
y asi una demo ya analizada no depende de que el servidor este disponible.
"""
import json
import threading
import time
from pathlib import Path

import requests

from .config import CACHE, secret

API = "https://hackathon-api.bmat.me"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
RETRIES = {429: 4, 503: 4, 502: 2, 504: 2}  # el resto de errores no se reintentan

# El servidor es compartido: como mucho ~4 llamadas simultaneas por equipo.
_slots = threading.BoundedSemaphore(3)


class BmatError(RuntimeError):
    def __init__(self, status: int, code: str, message: str, request_id: str | None = None):
        super().__init__(f"BMAT {status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.request_id = request_id


def _headers() -> dict:
    token = secret("HACKATHON_TOKEN", "BMAT_TOKEN")
    if not token:
        raise BmatError(401, "missing_token", "Falta la variable de entorno HACKATHON_TOKEN")
    return {"Authorization": f"Bearer {token}"}


def _call(method: str, path: str, **kw) -> requests.Response:
    attempt = 0
    while True:
        try:
            with _slots:
                r = requests.request(method, API + path, headers=_headers(), timeout=400, **kw)
        except requests.RequestException as e:
            raise BmatError(503, "unreachable", f"No se pudo conectar con BMAT ({type(e).__name__})") from e
        if r.ok:
            return r
        attempt += 1
        if attempt <= RETRIES.get(r.status_code, 0):
            time.sleep(float(r.headers.get("Retry-After", 3 * 2 ** (attempt - 1))))
            continue
        try:
            body = r.json()
        except ValueError:  # p. ej. el 502 en HTML del proxy
            body = {}
        raise BmatError(r.status_code, body.get("error", "http_error"),
                        body.get("message", "El servidor de BMAT no respondio bien"), body.get("request_id"))


def youtube_audio(youtube_id: str) -> Path:
    """Descarga el mp3 completo de un video (una sola vez; queda en .cache/audio)."""
    path = CACHE / "audio" / f"{youtube_id}.mp3"
    if path.exists() and path.stat().st_size > 0:
        return path
    r = _call("GET", f"/v1/youtube/{youtube_id}")
    if not r.headers.get("content-type", "").startswith("audio/"):
        raise BmatError(502, "not_audio", "La descarga no devolvio audio")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.replace(path)
    return path


def match(youtube_id: str, audio: bytes | None, start: int, preset: str = "hendu") -> dict:
    """Identifica 60 s a partir de `start`. Sube `audio` si lo hay; si no, BMAT baja el video."""
    cached = CACHE / "match" / youtube_id / f"{preset}_{start}.json"
    if cached.exists():
        return json.loads(cached.read_text(encoding="utf-8"))
    data = {"preset": preset, "start": str(start), "other_matches": "true"}
    if audio is not None:
        r = _call("POST", "/v1/match", data=data, files={"file": (f"{youtube_id}.mp3", audio, "audio/mpeg")})
    else:
        r = _call("POST", "/v1/match", data={**data, "youtube_id": youtube_id})
    result = r.json()
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result

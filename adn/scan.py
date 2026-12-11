"""De un enlace de YouTube al ADN, emitiendo eventos para poder pintar el progreso."""
import json
import logging
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from . import bmat, dna, story
from .config import CACHE, MAX_SCAN_SECONDS, WINDOW_STEP

log = logging.getLogger(__name__)

_ID = r"[A-Za-z0-9_-]{11}"
_URL = re.compile(rf"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|youtu\.be/)({_ID})")
MIN_WINDOW = 30  # `hendu` necesita ~30 s: una ventana final mas corta no aporta


def parse_video_id(text: str) -> str | None:
    """Acepta una URL de YouTube (watch, youtu.be, shorts, embed, music) o el ID suelto."""
    text = text.strip()
    if re.fullmatch(_ID, text):
        return text
    found = _URL.search(text)
    return found.group(1) if found else None


def video_info(video_id: str) -> dict:
    """Titulo y canal del video (oEmbed publico de YouTube). Si falla, seguimos sin ellos."""
    try:
        r = requests.get("https://www.youtube.com/oembed", timeout=15,
                         params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"})
        data = r.json() if r.ok else {}
    except (requests.RequestException, ValueError):
        data = {}
    return {"id": video_id, "title": data.get("title"), "channel": data.get("author_name")}


def _brief(match: dict) -> dict:
    rec = match.get("top_recording") or match["closest_recording"]
    return {"start": match["start"], "end": match["end"], "title": rec.get("title"), "artist": rec.get("artist")}


def _window(video_id: str, audio: bytes | None, start: int) -> tuple[dict, list[dict]]:
    """Coincidencias de una ventana. Si `hendu` (la obra; necesita ~30 s) no encuentra nada,
    se prueba `attune` (la grabacion exacta; le bastan 10-15 s)."""
    response = bmat.match(video_id, audio, start)
    if response["matches"]:
        return response, [{**m, "preset": "hendu"} for m in response["matches"]]
    try:
        fine = bmat.match(video_id, audio, start, preset="attune")["matches"]
    except bmat.BmatError as e:
        log.warning("attune en la ventana %ss de %s: %s", start, video_id, e)
        fine = []
    return response, [{**m, "preset": "attune"} for m in fine]


def analyze(video_id: str, refresh: bool = False) -> Iterator[dict]:
    """Eventos: start, audio, window (uno por ventana), dna, story. Lanza BmatError si BMAT falla."""
    cached = CACHE / "dna" / f"{video_id}.json"
    if cached.exists() and not refresh:
        result = json.loads(cached.read_text(encoding="utf-8"))
        yield {"event": "start", "video": result["video"], "cached": True}
        yield {"event": "dna", "dna": result}
        if result.get("story") is None and result["works"]:  # Claude fallo la otra vez: se reintenta
            result["story"] = story.tell(result)
            if result["story"]:
                cached.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        yield {"event": "story", "story": result.get("story")}
        return

    video = video_info(video_id)
    yield {"event": "start", "video": video, "cached": False}

    path = bmat.youtube_audio(video_id)
    audio = path.read_bytes() if path.stat().st_size <= bmat.MAX_UPLOAD_BYTES else None

    first, matches = _window(video_id, audio, 0)
    duration = first["audio"].get("duration") or 60.0
    scanned = min(duration, MAX_SCAN_SECONDS)
    starts = [s for s in range(0, int(scanned), WINDOW_STEP) if s == 0 or scanned - s >= MIN_WINDOW]
    yield {"event": "audio", "duration": duration, "scanned": scanned, "windows": len(starts)}

    yield {"event": "window", "start": 0, "done": 1, "total": len(starts), "matches": [_brief(m) for m in matches]}
    failed = 0
    with ThreadPoolExecutor(3) as pool:
        pending = {pool.submit(_window, video_id, audio, s): s for s in starts[1:]}
        for done, future in enumerate(as_completed(pending), start=2):
            start = pending[future]
            try:
                found = future.result()[1]
            except bmat.BmatError as e:  # una ventana caida no tumba el analisis
                log.warning("Ventana %ss de %s: %s", start, video_id, e)
                found, failed = [], failed + 1
            matches += found
            yield {"event": "window", "start": start, "done": done, "total": len(starts),
                   "matches": [_brief(m) for m in found]}

    result = dna.build(video, duration, matches)
    result["scanned_seconds"] = round(scanned)
    result["failed_windows"] = failed
    yield {"event": "dna", "dna": result}

    result["story"] = story.tell(result) if result["works"] else None
    yield {"event": "story", "story": result["story"]}

    if not failed:  # un analisis incompleto no se guarda: la proxima vez se reintenta
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")

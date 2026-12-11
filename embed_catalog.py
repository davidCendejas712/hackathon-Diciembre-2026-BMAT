"""Saca los embeddings de BMAT de todas las canciones de un catalogo.

Uso:
    python embed_catalog.py                                  # data/existentia/catalog.json, hendu y attune
    python embed_catalog.py data/otro/catalog.json hendu
    BMAT_WORKERS=4 python embed_catalog.py                   # si no hay otras sesiones usando la API

El catalogo es una lista JSON con al menos `track`, `duration` y `youtube_id`; o, si el audio ya esta
en audio/<id>.mp3 (previews de Deezer, ver digin_catalog.py), `id` en vez de `youtube_id`.
Todo se guarda junto al catalogo. Baja cada audio una vez (audio/<id>.mp3) y lo sube por ventanas de 60 s, porque
pasar `youtube_id` en cada ventana repetiria la descarga de YouTube (~25 s) cada vez.
Guarda embeddings/<preset>/<id>.json; lo ya guardado no se vuelve a pedir.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

BASE = "https://hackathon-api.bmat.me"
DATA = Path("data/existentia")  # carpeta del catalogo; main() la cambia si se pasa otro
# La organizacion pide ~4 llamadas simultaneas por EQUIPO: con otras sesiones usando la API, 2.
WORKERS = int(os.environ.get("BMAT_WORKERS", 2))


def call(method, path, tries=6, **kw):
    for i in range(tries):
        # El token se lee al llamar, no al importar: map_catalog.py importa key() sin necesitarlo.
        headers = {"Authorization": f"Bearer {os.environ['HACKATHON_TOKEN']}"}
        r = requests.request(method, BASE + path, headers=headers, timeout=400, **kw)
        if r.status_code in (429, 502, 503, 504) and i < tries - 1:
            time.sleep(float(r.headers.get("Retry-After", 2 ** i * 5)))
            continue
        if not r.ok:
            raise RuntimeError(f"{r.status_code} {r.text[:300]}")
        return r


def key(track):
    return track.get("youtube_id") or track.get("id")


def audio(yid):
    path = DATA / "audio" / f"{yid}.mp3"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(call("GET", f"/v1/youtube/{yid}").content)
        tmp.rename(path)
    return path


def embed(track, preset):
    yid = key(track)
    out = DATA / "embeddings" / preset / f"{yid}.json"
    if out.exists():
        return f"  (ya estaba) {track['track']}"
    path = audio(yid)
    vectors = []
    for start in range(0, int(track["duration"]), 60):
        with open(path, "rb") as f:
            res = call("POST", "/v1/embeddings", files={"file": f},
                       data={"preset": preset, "start": start, "format": "json"}).json()
        vectors += res["embeddings"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"id": yid, "preset": preset, "model": res["model"],
                               "dim": res["dim"], "embeddings": vectors}))
    return f"  {preset}: {track['track']} ({len(vectors)} vectores)"


def safe(fn, *args):
    """Un fallo en una cancion no para el resto; se reintenta volviendo a lanzar el script."""
    try:
        return fn(*args)
    except Exception as e:
        return f"  ERROR {e}"


def main():
    global DATA
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA / "catalog.json"
    DATA = path.parent
    catalog = json.loads(path.read_text())
    presets = sys.argv[2:] or ["hendu", "attune"]
    tracks = [t for t in catalog if key(t)]

    # Primero las descargas (las mas lentas), luego los embeddings; WORKERS a la vez como maximo.
    with ThreadPoolExecutor(WORKERS) as pool:
        for t, err in zip(tracks, pool.map(lambda t: safe(audio, key(t)), tracks)):
            if isinstance(err, str) and err.startswith("  ERROR"):
                print(err, t["track"])
        print("audio listo")
        jobs = [(t, p) for p in presets for t in tracks]
        for (t, p), line in zip(jobs, pool.map(lambda j: safe(embed, *j), jobs)):
            print(line + (f" [{p}] {t['track']}" if "ERROR" in line else ""), flush=True)


if __name__ == "__main__":
    main()

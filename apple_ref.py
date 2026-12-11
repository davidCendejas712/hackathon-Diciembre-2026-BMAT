"""Tracklist de referencia con tiempos exactos a partir del album oficial del set en Apple Music.

Un "DJ Mix" en Apple Music es el set cortado en pistas: la duracion de cada pista da el
punto exacto de cada cambio de tema. Para pasarlo a tiempos del video, se busca cada
preview de 90 s (empieza al inicio de su pista) en el audio del set por correlacion y se
toma la mediana del desfase. Los temas que Apple publica como "ID" toman el nombre de la
descripcion del video (misma posicion: los dos tienen el mismo numero de temas).

    uv run python apple_ref.py <url apple music> <video id>   ->  fullfine/<video id>.apple.csv
"""
import csv
import json
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import requests
from scipy.signal import fftconvolve

ROOT = Path(__file__).parent
SR, HOP = 2000, 20  # audio a 2 kHz, envolvente a 100 Hz


def album(url):
    page = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30).text
    data = json.loads(re.search(r'id="serialized-server-data"[^>]*>(.*?)</script>', page, re.S).group(1))
    tracks = []

    def walk(o):
        if isinstance(o, dict):
            if "duration" in o and "title" in o:
                pv = re.findall(r'https://audio-ssl[^"]*\.m4a', json.dumps(o))
                tracks.append({"artist": o.get("artistName", ""), "title": o["title"],
                               "duration": o["duration"] / 1000, "preview": pv[0] if pv else None})
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(data)
    t = 0.0
    for tr in tracks:
        tr["start"], t = t, t + tr["duration"]
    return tracks


def envelope(path):
    """Variacion de energia a 100 Hz, normalizada: robusta a ecualizacion y volumen."""
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(pcm, np.float32)
    n = len(x) // HOP
    e = np.log1p(1e3 * (x[:n * HOP].reshape(n, HOP) ** 2).mean(1))
    d = np.diff(e, prepend=e[0])
    return (d - d.mean()) / (d.std() + 1e-9)


def offset(tracks, set_mp3):
    """Segundos que hay que sumar a los tiempos del album para tenerlos en el video."""
    s = envelope(set_mp3)
    found = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, tr in enumerate(tracks):
            if not tr["preview"]:
                continue
            p = Path(tmp) / f"{i}.m4a"
            p.write_bytes(requests.get(tr["preview"], timeout=60).content)
            c = fftconvolve(s, envelope(p)[::-1], mode="valid")
            found.append(np.argmax(c) * HOP / SR - tr["start"])
    off = statistics.median(found)
    agree = sum(abs(x - off) < 2 for x in found)
    print(f"desfase {off:+.1f} s · {agree}/{len(found)} previews coinciden a ±2 s")
    return off


def main():
    url, vid = sys.argv[1], sys.argv[2]
    result = json.loads((ROOT / "data" / vid / "result.json").read_text())
    desc = [t for t in result["tracklist"] if not t.get("marker")]
    tracks = album(url)
    if len(tracks) != len(desc):
        sys.exit(f"Apple tiene {len(tracks)} pistas y la descripcion {len(desc)}: no se pueden emparejar.")
    off = offset(tracks, ROOT / "data" / vid / "set.mp3")
    out = ROOT / "fullfine" / f"{vid}.apple.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Start", "End", "Artist", "Title", "Apple"])
        for tr, d in zip(tracks, desc):
            w.writerow([f"{tr['start'] + off:.1f}", f"{tr['start'] + tr['duration'] + off:.1f}",
                        d["artist"] or "", d["title"], f"{tr['artist']} - {tr['title']}"])
    print(f"Referencia: {out}")


if __name__ == "__main__":
    main()

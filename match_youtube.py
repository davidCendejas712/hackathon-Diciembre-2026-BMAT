"""Identifica la cancion de un video de YouTube con la API de BMAT.

Uso:
    python match_youtube.py 1oyOVUyNisQ            # preset hendu (obra, versiones, covers)
    python match_youtube.py 1oyOVUyNisQ attune 60  # grabacion exacta, desde el segundo 60
"""
import os
import sys
import time

import requests

BASE = "https://hackathon-api.bmat.me"
TOKEN = os.environ.get("HACKATHON_TOKEN") or os.environ["BMAT_TOKEN"]
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def post_with_retry(url, data, files=None, tries=5):
    for i in range(tries):
        r = requests.post(url, headers=HEADERS, data=data, files=files, timeout=400)
        if r.status_code in (429, 502, 503, 504) and i < tries - 1:
            wait = float(r.headers.get("Retry-After", 2 ** i * 2))
            print(f"  {r.status_code}, reintentando en {wait}s...")
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r.json()


def main():
    yt_id = sys.argv[1]
    preset = sys.argv[2] if len(sys.argv) > 2 else "hendu"
    start = sys.argv[3] if len(sys.argv) > 3 else "0"

    res = post_with_retry(f"{BASE}/v1/match", data={
        "youtube_id": yt_id, "preset": preset, "start": start, "other_matches": "true",
    })
    print(f"request_id={res['request_id']}  tiempo={res['timing']['total_s']}s")
    if not res["matches"]:
        print("Sin coincidencias (no esta en el indice). Prueba otro preset o 'start'.")
        return
    for m in res["matches"]:
        rec = m.get("top_recording") or m.get("closest_recording") or {}
        work = m.get("work") or {}
        print(f"\n[{m['start']:.0f}-{m['end']:.0f}s] conf={m['confidence']:.1f}")
        print(f"  {rec.get('artist')} - {rec.get('title')}  (ISRC {rec.get('isrc')})")
        print(f"  ISWC {work.get('iswc')}  autores: {work.get('writers')}")
        for o in m.get("other_matches", [])[:3]:
            print(f"    alt: {o.get('artist')} - {o.get('title')} ({o.get('confidence')})")


if __name__ == "__main__":
    main()

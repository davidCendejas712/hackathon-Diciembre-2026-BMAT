"""Catalogos de un artista sacados de DigIN (api.digin.club), listos para embed_catalog.py.

Uso:
    python digin_catalog.py tracks <artist_id> data/flug_tracks          # su discografia
    python digin_catalog.py tracklists <artist_id> data/flug_played      # lo que pincha en sus sets

DigIN no guarda audio, asi que de cada tema se baja la preview de 30 s de Deezer (audio/<id>.mp3),
por su link de Deezer, por ISRC o, si no, la de Apple; los que no tienen ninguna se omiten. Los sets no se analizan desde YouTube: la API de BMAT no descarga
audios de mas de 100 MB ni acepta subirlos enteros. Un tema que sale en varios sets aparece una vez
por set en el catalogo, pero comparte audio y embedding.
"""
import json
import re
import sys
import time
from pathlib import Path

import requests

DIGIN = "https://api.digin.club/api/v1/user/music"
DEEZER = "https://api.deezer.com/track/{}"


def pages(path, **params):
    page = 1
    while True:
        r = requests.get(f"{DIGIN}/{path}", params=params | {"page": page, "pageSize": 100}, timeout=60)
        r.raise_for_status()
        body = r.json()
        yield from body["items"]
        if not body["hasMore"]:
            return
        page += 1


def preview(ref, path):
    """Baja la preview de Deezer (`ref`: id de Deezer o `isrc:XXX`); False si Deezer no la tiene."""
    if path.exists():
        return True
    for attempt in range(4):
        d = requests.get(DEEZER.format(ref), timeout=30).json()
        if d.get("error", {}).get("code") == 4:  # limite de Deezer: 50 peticiones / 5 s
            time.sleep(2 + attempt * 3)
            continue
        if not d.get("preview"):
            return False
        r = requests.get(d["preview"], timeout=60)
        if not r.ok or not r.content or not r.headers.get("content-type", "").startswith("audio"):
            return False
        path.write_bytes(r.content)
        return True
    return False


def apple_preview(apple_id, path):
    """Preview de 30 s de Apple (m4a; la API de BMAT la acepta aunque se guarde como .mp3)."""
    if path.exists():
        return True
    res = requests.get("https://itunes.apple.com/lookup", params={"id": apple_id}, timeout=30).json()["results"]
    url = res[0].get("previewUrl") if res else None
    if not url:
        return False
    path.write_bytes(requests.get(url, timeout=60).content)
    return True


def fetch_preview(t, audio):
    """Baja la preview de un tema de un tracklist y devuelve su clave, o None si no hay.

    El previewUrl de DigIN es un enlace firmado que caduca (su proxy /media/proxy/preview/deezer hace
    lo mismo que esto). Se prueba, por orden: el link de Deezer, el ISRC de la ficha en Deezer, Apple.
    """
    links = t.get("platformUrls") or {}
    deezer = links.get("deezer", "").rsplit("/", 1)[-1]
    if deezer and preview(deezer, audio / f"dz{deezer}.mp3"):
        return f"dz{deezer}"
    isrc = (requests.get(f"{DIGIN}/tracks/{t['id']}", timeout=60).json().get("trackMetadata") or {}).get("isrc")
    if isrc and preview(f"isrc:{isrc}", audio / f"{isrc}.mp3"):
        return isrc
    apple = re.search(r"[?&]i=(\d+)|/(\d+)$", links.get("apple_music", ""))
    if apple and apple_preview(apple.group(1) or apple.group(2), audio / f"ap{apple.group(1) or apple.group(2)}.mp3"):
        return f"ap{apple.group(1) or apple.group(2)}"
    return None


def tracks(artist_id, out):
    (out / "audio").mkdir(parents=True, exist_ok=True)
    seen, catalog, missing = set(), [], 0
    # El mismo ISRC sale en varios albumes (recopilatorios): se queda el lanzamiento mas antiguo.
    items = sorted(pages("tracks", artistIds=artist_id), key=lambda t: t["dates"].get("releaseDate") or "9999")
    for t in items:
        isrc = (t.get("trackMetadata") or {}).get("isrc")
        if not isrc or isrc in seen:
            continue
        seen.add(isrc)
        if not preview(f"isrc:{isrc}", out / "audio" / f"{isrc}.mp3"):
            missing += 1
            continue
        date = t["dates"].get("releaseDate") or ""
        catalog.append({
            "id": isrc, "track": t["name"], "artist": ", ".join(a["name"] for a in t["artists"]),
            "release": (t.get("album") or {}).get("name"), "label": (t.get("label") or {}).get("name"),
            "year": int(date[:4]) if date else None, "duration": 30, "digin_id": t["id"],
        })
    (out / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1))
    print(f"{len(catalog)} temas en {out / 'catalog.json'} ({missing} sin preview en Deezer)")


def tracklists(artist_id, out):
    (out / "audio").mkdir(parents=True, exist_ok=True)
    catalog, missing = [], 0
    for s in pages("dj-sets", performerIds=artist_id):
        r = requests.get(f"{DIGIN}/dj-sets/{s['id']}/tracklist", params={"pageSize": 100}, timeout=60)
        r.raise_for_status()
        for t in r.json()["tracks"]["items"]:
            key = fetch_preview(t, out / "audio")
            if not key:
                missing += 1
                continue
            catalog.append({
                "id": key, "track": t["name"], "artist": ", ".join(a["name"] for a in t["artists"]),
                "release": (t.get("album") or {}).get("name"), "label": (t.get("label") or {}).get("name"),
                "year": int(t["releaseDate"][:4]) if t.get("releaseDate") else None, "duration": 30,
                "digin_id": t["id"], "position": t["position"], "set": s["name"], "set_id": s["id"],
                "set_year": int(s["dates"]["sortDate"]["value"][:4]),
                "set_by": s["performers"]["performersFormatted"],
            })
    (out / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1))
    print(f"{len(catalog)} temas pinchados en {out / 'catalog.json'} ({missing} sin preview)")


if __name__ == "__main__":
    cmd, artist_id, out = sys.argv[1:]
    {"tracks": tracks, "tracklists": tracklists}[cmd](artist_id, Path(out))

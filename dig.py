"""Digging por similitud: temas parecidos a los que te gustan, en un catalogo de MTG-Jamendo.

Uso:
    python dig.py catalog [--per-genre 40]     # baja el catalogo electronico a data/
    python dig.py embed [--model attune]       # embeddings BMAT del catalogo (reanudable)
    python dig.py eval                         # ¿el vecino mas cercano es del mismo subgenero?
    python dig.py search 1oyOVUyNisQ mi.mp3    # temas del catalogo mas parecidos a estos
    python dig.py compare                      # BMAT hendu vs Essentia effnet con las semillas guardadas

Los embeddings de Essentia los calcula embed_effnet.py (otro entorno, Python 3.11).
"""
import argparse
import concurrent.futures as cf
import csv
import os
import random
import sys
import time
from pathlib import Path

import mutagen
import numpy as np
import requests

API = "https://hackathon-api.bmat.me"
DATA = Path(__file__).parent / "data"
AUDIO = DATA / "audio"
CATALOG = DATA / "catalog.csv"
TSV_URL = "https://raw.githubusercontent.com/MTG/mtg-jamendo-dataset/master/data/autotagging_genre.tsv"
MP3_URL = "https://mp3l.jamendo.com/?trackid={}&format=mp31"
SUBGENRES = ["techno", "house", "trance", "ambient", "downtempo", "triphop", "chillout", "dance",
             "electropop", "drumnbass", "dubstep", "idm", "minimal", "breakbeat", "industrial", "electronica"]
CATALOG_START = 30   # segundo donde empieza la ventana de 60 s analizada en el catalogo
HEAD_BYTES = 1_400_000  # ~110 s a 96 kbps: basta para la ventana 30-90 s
FIELDS = ["id", "title", "artist", "album", "year", "bpm", "genres", "duration", "url"]


def token():
    t = os.environ.get("HACKATHON_TOKEN") or os.environ.get("BMAT_TOKEN") or ""
    return t.strip().strip('"').strip("'")


def post(path, **kw):
    """POST a la API de BMAT con backoff en 429/502/503/504."""
    for attempt in range(5):
        r = requests.post(API + path, headers={"Authorization": f"Bearer {token()}"}, timeout=400, **kw)
        if r.status_code in (429, 502, 503, 504) and attempt < 4:
            time.sleep(float(r.headers.get("Retry-After", 2 ** attempt * 3)))
            continue
        if not r.ok:
            raise RuntimeError(f"{path}: {r.status_code} {r.text[:200]}")
        return r.json()


def bmat_embed(source, start, preset="hendu"):
    """Un vector BMAT (media de la ventana, normalizado) de un archivo o un youtube_id."""
    data = {"preset": preset, "start": start}
    if Path(source).exists():
        with open(source, "rb") as f:
            res = post("/v1/embeddings", files={"file": f}, data=data)
    else:
        res = post("/v1/embeddings", data={**data, "youtube_id": source})
    v = np.array([e["v"] for e in res["embeddings"]], dtype=np.float32).mean(0)
    return v / np.linalg.norm(v)


def load_catalog():
    with open(CATALOG) as f:
        return list(csv.DictReader(f))


# --- catalog -----------------------------------------------------------------

def cmd_catalog(args):
    AUDIO.mkdir(parents=True, exist_ok=True)
    rows = list(csv.reader(requests.get(TSV_URL, timeout=60).text.splitlines(), delimiter="\t"))[1:]
    rng = random.Random(0)
    picked = {}
    for g in SUBGENRES:
        pool = [r for r in rows if f"genre---{g}" in r[5:] and float(r[4]) >= 120 and r[0] not in picked]
        for r in rng.sample(pool, min(args.per_genre, len(pool))):
            picked[r[0]] = r
    print(f"{len(picked)} temas de {len(SUBGENRES)} subgeneros; descargando...")

    def fetch(r):
        tid = r[0].split("_")[1].lstrip("0")
        path = AUDIO / f"{tid}.mp3"
        if not path.exists():
            resp = requests.get(MP3_URL.format(tid), headers={"Range": f"bytes=0-{HEAD_BYTES - 1}"}, timeout=60)
            if resp.status_code not in (200, 206) or not resp.headers.get("content-type", "").startswith("audio"):
                return None
            path.write_bytes(resp.content)
        tags = (mutagen.File(path, easy=True) or {}).get
        first = lambda k: (tags(k) or [""])[0]
        return {"id": tid, "title": first("title"), "artist": first("artist"), "album": first("album"),
                "year": first("date"), "bpm": first("bpm"),
                "genres": " ".join(t.split("---")[1] for t in r[5:]), "duration": r[4],
                "url": f"https://www.jamendo.com/track/{tid}"}

    with cf.ThreadPoolExecutor(8) as ex:
        out = [x for x in ex.map(fetch, picked.values()) if x]
    with open(CATALOG, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} temas en {CATALOG}")


# --- embed -------------------------------------------------------------------

def emb_path(model="hendu"):
    return DATA / f"emb_{model}.npz"


def load_embeddings(model="hendu", path=None):
    p = path or emb_path(model)
    if not p.exists():
        return {}
    z = np.load(p)
    return dict(zip(z["ids"].tolist(), z["vecs"]))


def cmd_embed(args):
    done = load_embeddings(args.model)
    todo = [t["id"] for t in load_catalog() if t["id"] not in done]
    print(f"{len(done)} ya hechos, {len(todo)} pendientes")
    errors = 0
    with cf.ThreadPoolExecutor(4) as ex:  # la API pide ~4 llamadas simultaneas por equipo
        futs = {ex.submit(bmat_embed, str(AUDIO / f"{tid}.mp3"), CATALOG_START, args.model): tid for tid in todo}
        for i, fut in enumerate(cf.as_completed(futs), 1):
            try:
                done[futs[fut]] = fut.result()
            except Exception as e:
                errors += 1
                print(f"  {futs[fut]}: {e}", file=sys.stderr)
            if i % 20 == 0 or i == len(todo):
                np.savez(emb_path(args.model), ids=np.array(list(done)), vecs=np.stack(list(done.values())))
                print(f"  {i}/{len(todo)}")
    print(f"{len(done)} embeddings en {emb_path(args.model)} ({errors} errores)")


# --- eval / search -------------------------------------------------------------

def matrix(model="hendu"):
    cat = {t["id"]: t for t in load_catalog()}
    emb = load_embeddings(model)
    ids = [i for i in cat if i in emb]
    return [cat[i] for i in ids], np.stack([emb[i] for i in ids])


def cmd_eval(args):
    tracks, X = matrix(args.model)
    sims = X @ X.T
    np.fill_diagonal(sims, -1)
    nn = sims.argmax(1)
    genres = [set(t["genres"].split()) - {"electronic"} for t in tracks]
    hits = sum(bool(genres[i] & genres[j]) for i, j in enumerate(nn))
    # Azar: probabilidad de que dos temas al azar compartan subgenero.
    rng = np.random.default_rng(0)
    pairs = rng.integers(0, len(tracks), (5000, 2))
    base = np.mean([bool(genres[a] & genres[b]) for a, b in pairs if a != b])
    print(f"[{args.model}] vecino mas cercano comparte subgenero: {hits}/{len(tracks)} = {hits / len(tracks):.0%}"
          f"  (azar {base:.0%})")


def styles():
    p = DATA / "styles_effnet.csv"
    if not p.exists():
        return {}
    with open(p) as f:
        return {r["id"]: r["styles"].replace("Electronic: ", "") for r in csv.DictReader(f)}


def cmd_compare(args):
    """Los k mas parecidos a cada semilla segun cada modelo, con el estilo que oye Essentia."""
    st = styles()
    models = [m for m in ("hendu", "attune", "effnet") if emb_path(m).exists() and (DATA / f"seeds_{m}.npz").exists()]
    spaces = {m: (matrix(m), load_embeddings(path=DATA / f"seeds_{m}.npz")) for m in models}
    for seed in spaces["hendu"][1]:
        print(f"\n##### Semilla {seed}  (Essentia: {st.get(seed, '?')})")
        tops = {}
        for m, ((tracks, X), seeds) in spaces.items():
            s = X @ seeds[seed]
            tops[m] = [tracks[i]["id"] for i in np.argsort(-s)[: args.k]]
            print(f"\n  -- {m} --")
            for rank, i in enumerate(np.argsort(-s)[: args.k], 1):
                t = tracks[i]
                print(f"  {rank}. {s[i]:.2f}  {t['artist']} - {t['title']}  {t['url']}\n"
                      f"       jamendo: {t['genres']} | essentia: {st.get(t['id'], '?')}")
        print(f"\n  coinciden hendu/effnet: {len(set(tops['hendu']) & set(tops['effnet']))} de {args.k}")


def cmd_search(args):
    tracks, X = matrix()
    seeds = [bmat_embed(s, args.start) for s in args.seeds]
    q = np.mean(seeds, 0)
    q /= np.linalg.norm(q)
    for rank, i in enumerate(np.argsort(-(X @ q))[: args.k], 1):
        t = tracks[i]
        print(f"{rank:2}. {X[i] @ q:.3f}  {t['artist']} - {t['title']}  [{t['genres']}"
              f"{', ' + t['bpm'] + ' bpm' if t['bpm'] else ''}]  {t['url']}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("catalog")
    c.add_argument("--per-genre", type=int, default=40)
    em = sub.add_parser("embed")
    em.add_argument("--model", choices=["hendu", "attune"], default="hendu")
    e = sub.add_parser("eval")
    e.add_argument("--model", choices=["hendu", "attune", "effnet"], default="hendu")
    cmp_ = sub.add_parser("compare")
    cmp_.add_argument("-k", type=int, default=5)
    s = sub.add_parser("search")
    s.add_argument("seeds", nargs="+", help="youtube_id (11 caracteres) o ruta a un audio")
    s.add_argument("-k", type=int, default=10)
    s.add_argument("--start", type=float, default=60, help="segundo de la ventana analizada en las semillas")
    args = p.parse_args()
    {"catalog": cmd_catalog, "embed": cmd_embed, "eval": cmd_eval, "search": cmd_search,
     "compare": cmd_compare}[args.cmd](args)


if __name__ == "__main__":
    main()

"""Embeddings de estilo con Essentia discogs-effnet, en local (alternativa a hendu de BMAT).

Essentia necesita su propio entorno con Python 3.11:
    uv run --no-project --python 3.11 --with essentia-tensorflow python embed_effnet.py catalog
    uv run --no-project --python 3.11 --with essentia-tensorflow python embed_effnet.py seeds a.mp3 b.mp3

Usa la misma ventana que dig.py: 30-90 s en el catalogo, 60-120 s en las semillas.
Guarda data/emb_effnet.npz (catalogo), data/seeds_effnet.npz y data/styles_effnet.csv.
"""
import csv
import json
import multiprocessing as mp
import sys
import urllib.request
from pathlib import Path

import numpy as np

DATA = Path(__file__).parent / "data"
MODELS = DATA / "models"
BASE = "https://essentia.upf.edu/models"
FILES = {
    "discogs-effnet-bs64-1.pb": f"{BASE}/feature-extractors/discogs-effnet/discogs-effnet-bs64-1.pb",
    "genre_discogs400-discogs-effnet-1.pb": f"{BASE}/classification-heads/genre_discogs400/genre_discogs400-discogs-effnet-1.pb",
    "genre_discogs400-discogs-effnet-1.json": f"{BASE}/classification-heads/genre_discogs400/genre_discogs400-discogs-effnet-1.json",
}
SR = 16000
_models = None


def fetch_models():
    MODELS.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        if not (MODELS / name).exists():
            urllib.request.urlretrieve(url, MODELS / name)


def analyze(job):
    """(id, ruta, inicio) -> (id, vector normalizado, [(estilo, prob)] top 3) o None."""
    global _models
    import essentia.standard as es
    if _models is None:
        es_log = es  # cargar los grafos una vez por proceso
        _models = (
            es_log.TensorflowPredictEffnetDiscogs(graphFilename=str(MODELS / "discogs-effnet-bs64-1.pb"),
                                                  output="PartitionedCall:1"),
            es_log.TensorflowPredict2D(graphFilename=str(MODELS / "genre_discogs400-discogs-effnet-1.pb"),
                                       input="serving_default_model_Placeholder", output="PartitionedCall:0"),
            json.load(open(MODELS / "genre_discogs400-discogs-effnet-1.json"))["classes"],
        )
    embed, head, labels = _models
    tid, path, start = job
    try:
        audio = es.MonoLoader(filename=str(path), sampleRate=SR, resampleQuality=4)()
        audio = audio[int(start * SR): int((start + 60) * SR)]
        if len(audio) < 10 * SR:
            return None
        e = embed(audio)
        probs = head(e).mean(0)
        v = e.mean(0)
        top = [(labels[i].replace("---", ": "), round(float(probs[i]), 2)) for i in np.argsort(-probs)[:3]]
        return tid, v / np.linalg.norm(v), top
    except Exception as ex:  # audio corrupto o truncado: se salta
        print(f"  {tid}: {ex}", file=sys.stderr)
        return None


def run(jobs, out_npz, styles_csv, workers=4):
    with mp.Pool(workers) as pool:
        res = []
        for i, r in enumerate(pool.imap_unordered(analyze, jobs), 1):
            if r:
                res.append(r)
            if i % 50 == 0:
                print(f"  {i}/{len(jobs)}", flush=True)
    np.savez(out_npz, ids=np.array([r[0] for r in res]), vecs=np.stack([r[1] for r in res]))
    new = not styles_csv.exists()
    with open(styles_csv, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["id", "styles"])
        for tid, _, top in res:
            w.writerow([tid, "; ".join(f"{s} {p}" for s, p in top)])
    print(f"{len(res)}/{len(jobs)} en {out_npz}")


def main():
    fetch_models()
    styles = DATA / "styles_effnet.csv"
    if sys.argv[1] == "catalog":
        with open(DATA / "catalog.csv") as f:
            ids = [r["id"] for r in csv.DictReader(f)]
        run([(i, DATA / "audio" / f"{i}.mp3", 30) for i in ids], DATA / "emb_effnet.npz", styles)
    else:
        run([(Path(p).stem, p, 60) for p in sys.argv[2:]], DATA / "seeds_effnet.npz", styles, workers=2)


if __name__ == "__main__":
    main()

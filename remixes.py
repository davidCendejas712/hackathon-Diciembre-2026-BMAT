"""¿Tiene Flug firma de productor? Sus remixes frente a los remixes que otros hacen de sus temas.

Uso:
    python remixes.py            # hendu
    python remixes.py attune     # si data/flug_tracks y data/flug_played tienen embeddings attune

Grupos (de data/flug_tracks y data/flug_played, previews de 30 s):
    flug       temas de Flug sin remix              (composicion y produccion de Flug)
    flug_rmx   "Tema de otro - Flug Remix"          (composicion de otro, produccion de Flug)
    otros_rmx  "Tema de Flug - Otro Remix"          (composicion de Flug, produccion de otro)
    pincha     temas de otros que Flug pincha       (su gusto; linea base)

Si hay firma, flug_rmx queda mas cerca de flug que de pincha. otros_rmx sirve de contraste.
No se comparan pares de la misma obra (original y sus remixes): hendu esta hecho para reconocerlos.
Vectores: media de la preview, normalizada, menos el centro comun (como map_catalog.py).
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

DATA = Path("data")
SOURCES = {"flug_tracks": DATA / "flug_tracks", "flug_played": DATA / "flug_played"}
REMIX = re.compile(r"\b(remix|rework|re-edit|edit|dub|version|interpretation)\b", re.I)
DUPLICATE_DIST = 0.01  # misma preview subida dos veces (p. ej. "Mean - Remix" y "Mean - Flug Remix")
GROUPS = ["flug", "flug_rmx", "otros_rmx", "pincha"]


def unit(x):
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def group(t, source):
    flug_in_artist = "flug" in t["artist"].lower()
    if source == "flug_played":
        return None if flug_in_artist else "pincha"
    work, _, version = t["track"].partition(" - ")
    if not REMIX.search(version):
        return "flug"
    remixer = REMIX.sub("", version).strip().lower()
    if not remixer:
        return None  # "Mean - Remix": no se sabe de quien
    return "flug_rmx" if "flug" in remixer else "otros_rmx"


def load(preset):
    items, seen = [], set()
    for source, folder in SOURCES.items():
        for t in json.loads((folder / "catalog.json").read_text()):
            g = group(t, source)
            f = folder / "embeddings" / preset / f"{t.get('youtube_id') or t['id']}.json"
            if g is None or not f.exists() or t["id"] in seen:
                continue
            seen.add(t["id"])
            v = np.mean([e["v"] for e in json.loads(f.read_text())["embeddings"]], axis=0)
            work = re.sub(r"[^a-z0-9]+", " ", t["track"].partition(" - ")[0].lower()).strip()
            items.append(t | {"group": g, "work": work, "vec": unit(v)})
    x = unit(np.array([i["vec"] for i in items]))
    x = unit(x - x.mean(0))
    # Fuera duplicados exactos: se queda el primero.
    sim = x @ x.T
    keep = [i for i in range(len(items)) if not any(1 - sim[i, j] < DUPLICATE_DIST for j in range(i))]
    return [items[i] for i in keep], x[keep]


def main():
    preset = sys.argv[1] if len(sys.argv) > 1 else "hendu"
    items, x = load(preset)
    sim = x @ x.T
    g = np.array([i["group"] for i in items])
    work = np.array([i["work"] for i in items])
    valid = (work[:, None] != work[None, :])  # ni la misma obra ni uno consigo mismo
    groups = [k for k in GROUPS if (g == k).sum()]  # sin embeddings de un grupo, se omite
    print(f"preset {preset} · " + " · ".join(f"{k}: {(g == k).sum()}" for k in GROUPS))

    print("\nParecido medio (coseno, centrado; mas alto = mas parecido)")
    print("            " + "".join(f"{k:>11}" for k in groups))
    table = {}
    for a in groups:
        row = []
        for b in groups:
            m = valid & (g == a)[:, None] & (g == b)[None, :]
            table[a, b] = sim[m].mean()
            row.append(f"{table[a, b]:>11.3f}")
        print(f"{a:>11} " + "".join(row))

    print("\nVecino mas cercano entre 'flug' y 'pincha' (sin misma obra): ¿cae del lado de Flug?")
    ref = np.isin(g, ["flug", "pincha"])
    for k in groups if "pincha" in groups else []:
        hits = []
        for i in np.where(g == k)[0]:
            cand = np.where(ref & valid[i])[0]
            hits.append(g[cand[np.argmax(sim[i, cand])]] == "flug")
        n_flug, n_ref = (g == "flug").sum(), ref.sum()
        print(f"  {k:>10}: {np.mean(hits):.0%} de {len(hits)}  (azar ~{n_flug / n_ref:.0%})")

    # Permutacion: ¿la diferencia flug_rmx vs otros_rmx (parecido a 'flug') es mayor que por azar?
    rmx = np.where(np.isin(g, ["flug_rmx", "otros_rmx"]))[0]
    flug = g == "flug"

    def score(i):
        m = valid[i] & flug
        return sim[i, m].mean()

    s = np.array([score(i) for i in rmx])
    lab = g[rmx] == "flug_rmx"
    obs = s[lab].mean() - s[~lab].mean()
    rng = np.random.default_rng(0)
    perm = [s[p].mean() - s[~p].mean() for p in (rng.permutation(lab) for _ in range(5000))]
    p = (np.sum(np.array(perm) >= obs) + 1) / 5001
    print(f"\nRemixes de Flug vs remixes de otros, parecido a los temas de Flug: diferencia {obs:+.3f} "
          f"(p = {p:.3f}, permutacion)")


if __name__ == "__main__":
    main()

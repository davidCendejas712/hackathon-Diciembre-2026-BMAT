"""¿Tiene Flug firma de productor? Sus remixes frente a los remixes que otros hacen de sus temas.

Uso:
    python remixes.py            # hendu
    python remixes.py attune     # si data/flug_tracks y data/flug_played tienen embeddings attune

Grupos (de data/flug_tracks y data/flug_played, previews de 30 s):
    flug       temas de Flug sin remix              (composicion y produccion de Flug)
    flug_rmx   "Tema de otro - Flug Remix"          (composicion de otro, produccion de Flug)
    otros_rmx  "Tema de Flug - Otro Remix"          (composicion de Flug, produccion de otro)
    pincha     temas de otros que Flug pincha       (su gusto; linea base)

Prueba principal (la ultima que imprime): entre los remixes, ¿los vecinos de cada uno son del mismo
productor mas de lo que daria el azar? Con permutacion. Las medias de la tabla salen casi 0 por
construccion (al restar el centro comun la media global es 0): sirven para comparar grupos, no como prueba.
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

    print("\n¿Se reconoce quien produjo el remix? Vecinos entre los remixes (sin misma obra)")
    for k in (1, 5):
        acc, chance, p = knn_producer(g, sim, valid, k, rng)
        print(f"  k={k}: {acc:.0%} de los vecinos son del mismo productor (azar {chance:.0%}, p = {p:.3f})")

    rmx = np.isin(g, list(COLORS))
    hits = {k: [] for k in COLORS}
    for i in np.where(rmx)[0]:
        c = np.where(rmx & valid[i])[0]
        hits[g[i]].append(g[c[np.argmax(sim[i, c])]] == g[i])
    share = {k: (g[rmx] == k).mean() for k in COLORS}
    result = (f"El {np.mean(hits['flug_rmx']):.0%} de los remixes de Flug tiene como remix mas parecido otro "
              f"suyo (azar {share['flug_rmx']:.0%}); los de otros, {np.mean(hits['otros_rmx']):.0%} "
              f"(azar {share['otros_rmx']:.0%})")
    print("\n" + result)
    print(plot(items, g, sim, valid, preset, result))


def knn_producer(g, sim, valid, k, rng, n_perm=2000):
    """Entre los remixes: ¿sus k vecinos (sin misma obra) son del mismo productor? Acierto y azar."""
    rmx = np.where(np.isin(g, ["flug_rmx", "otros_rmx"]))[0]
    lab = g[rmx] == "flug_rmx"
    s, v = sim[np.ix_(rmx, rmx)], valid[np.ix_(rmx, rmx)]
    order = [np.array([j for j in np.argsort(-s[i]) if v[i, j]][:k]) for i in range(len(rmx))]

    def acc(lab):
        return np.mean([np.mean(lab[o] == lab[i]) for i, o in enumerate(order)])

    obs = acc(lab)
    perm = np.array([acc(rng.permutation(lab)) for _ in range(n_perm)])
    return obs, perm.mean(), (np.sum(perm >= obs) + 1) / (n_perm + 1)


COLORS = {"flug_rmx": "#e4572e", "otros_rmx": "#2e86ab"}
LABELS = {"flug_rmx": "Remix de Flug (tema de otro)", "otros_rmx": "Remix de otro (tema de Flug)"}


def plot(items, g, sim, valid, preset, result):
    """Mapa 2D de los remixes; cada uno unido a su remix mas parecido (calculado en el espacio entero)."""
    import plotly.graph_objects as go
    from map_catalog import umap  # misma proyeccion que el mapa del sello

    rmx = np.where(np.isin(g, list(COLORS)))[0]
    x = np.array([items[i]["vec"] for i in rmx])
    xy = umap(unit(x - x.mean(0)), 2)
    s, v = sim[np.ix_(rmx, rmx)], valid[np.ix_(rmx, rmx)]
    fig = go.Figure()
    for i in range(len(rmx)):
        j = max((j for j in range(len(rmx)) if v[i, j]), key=lambda j: s[i, j])
        same = g[rmx[i]] == g[rmx[j]]
        fig.add_trace(go.Scatter(
            x=xy[[i, j], 0], y=xy[[i, j], 1], mode="lines", showlegend=False, hoverinfo="skip",
            line=dict(color=COLORS[g[rmx[i]]] if same else "#cccccc", width=2 if same else 1,
                      dash="solid" if same else "dot"), opacity=0.7))
    for k, color in COLORS.items():
        idx = [n for n, i in enumerate(rmx) if g[i] == k]
        fig.add_trace(go.Scatter(
            x=xy[idx, 0], y=xy[idx, 1], mode="markers", name=f"{LABELS[k]} ({len(idx)})",
            marker=dict(size=11, color=color, line=dict(width=1, color="white")),
            hovertext=[f"<b>{items[rmx[n]]['track']}</b><br>{items[rmx[n]]['artist']} · "
                       f"{items[rmx[n]].get('label') or ''} ({items[rmx[n]].get('year') or ''})" for n in idx],
            hoverinfo="text"))
    fig.update_layout(
        title=dict(text=f"¿Tiene Flug firma como remixer?<br><sup>{result}<br>Linea: su remix mas "
                        f"parecido (color = mismo productor, gris = otro). Embeddings {preset} de BMAT, "
                        f"previews de 30 s; los ejes no significan nada.</sup>"),
        template="plotly_white", width=1050, height=700, margin=dict(t=110, r=30),
        legend=dict(x=0.01, y=0.99, bgcolor="rgba(255,255,255,0.8)"))
    fig.update_xaxes(showticklabels=False, showgrid=False, zeroline=False)
    fig.update_yaxes(showticklabels=False, showgrid=False, zeroline=False)
    out = DATA / f"flug_remixes_{preset}.html"
    fig.write_html(out, include_plotlyjs="cdn")
    return out


if __name__ == "__main__":
    main()

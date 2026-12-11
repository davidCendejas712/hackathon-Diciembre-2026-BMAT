"""Identidad sonora de Flug a tres niveles: lo que pincha, lo que publica y su sello (Existentia).

Uso:
    python identity.py          # imprime las tablas y escribe data/flug_identity.html

Necesita los embeddings hendu de data/flug_played, data/flug_tracks y data/existentia
(digin_catalog.py + embed_catalog.py). Lo que falte se omite.

Unidad de comparacion: 30 s de audio por tema (media de sus vectores hendu): la preview de Deezer o,
si hay el tema entero, el tramo 30-60 s. Similitud entre dos grupos: coseno medio entre sus temas.
No se cuentan los pares que son la misma obra (original y remixes, o el mismo tema en dos grupos),
porque hendu esta hecho para reconocerlos.
"""
import json
import re
from pathlib import Path

import numpy as np
import plotly.graph_objects as go

DATA = Path("data")


def unit(x):
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def load(folder):
    """Una unidad de 30 s por entrada del catalogo."""
    rows = []
    cat = DATA / folder / "catalog.json"
    for t in json.loads(cat.read_text()) if cat.exists() else []:
        key = t.get("youtube_id") or t["id"]
        f = DATA / folder / "embeddings" / "hendu" / f"{key}.json"
        if not f.exists():
            continue
        emb = json.loads(f.read_text())["embeddings"]
        # Del tema entero, el tramo 30-60 s, que es mas o menos lo que da la preview de Deezer.
        v = [e["v"] for e in emb if t["duration"] <= 60 or 30 <= e["t"] < 60]
        work = re.split(r"\s+-\s+|\s*\(", t["track"])[0].strip().lower()
        rows.append(t | {"key": key, "work": work, "vec": unit(np.mean(v, axis=0))})
    return rows


def sim(a, b):
    """Coseno medio entre los temas de dos grupos, sin los pares que son la misma obra."""
    s = np.stack([r["vec"] for r in a]) @ np.stack([r["vec"] for r in b]).T
    other = np.array([r["work"] for r in a])[:, None] != np.array([r["work"] for r in b])[None, :]
    return float(s[other].mean()) if other.any() else float("nan")


def percentile(group, pool, n=500):
    """Que porcentaje de grupos al azar del mismo tamano, sacados de `pool`, son menos consistentes."""
    rng = np.random.default_rng(0)
    rand = [sim(g, g) for g in ([pool[i] for i in rng.choice(len(pool), len(group), replace=False)]
                                for _ in range(n))]
    return float(np.mean(np.array(rand) < sim(group, group)) * 100)


def jamendo():
    """Catalogo electronico de MTG-Jamendo (dig.py): referencia de 'musica electronica cualquiera'.
    Ojo: son medias de 60 s, no de 30, asi que su consistencia sale algo inflada."""
    from dig import load_catalog, load_embeddings
    emb = load_embeddings()
    return [t | {"key": t["id"], "work": t["id"], "vec": emb[t["id"]]}
            for t in load_catalog() if t["id"] in emb]


def heatmap(groups, title):
    names = list(groups)
    z = [[sim(groups[a], groups[b]) for b in names] for a in names]
    labels = [f"{n} ({len(groups[n])})" for n in names]
    fig = go.Figure(go.Heatmap(z=z, x=labels, y=labels, colorscale="Viridis", texttemplate="%{z:.2f}"))
    fig.update_layout(title=title, height=180 + 42 * len(names), template="plotly_white",
                      yaxis=dict(autorange="reversed"))
    return fig, names, z


def table(names, z):
    w = max(map(len, names))
    print(" " * (w + 3), *(f"{i + 1:>5}" for i in range(len(names))))
    for i, (n, row) in enumerate(zip(names, z)):
        print(f"{i + 1:>2} {n:<{w}}", *(f"{v:5.2f}" for v in row))


def ranking(title, groups, pool):
    """Consistencia de cada grupo y su percentil frente a grupos al azar de `pool`."""
    rows = sorted(((sim(g, g), percentile(g, pool), k, len(g)) for k, g in groups.items()), reverse=True)
    print(f"\n{title}: {len(rows)}; percentil medio {np.mean([r[1] for r in rows]):.0f} "
          f"(50 = no mas coherente que temas al azar)")
    for c, p, name, n in rows if len(rows) <= 10 else rows[:5] + rows[-5:]:
        print(f"  {c:.2f}  p{p:3.0f}  {name} ({n} temas)")


def by(rows, key, min_works=3):
    groups = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r)
    return {k: g for k, g in groups.items() if len({r["work"] for r in g}) >= min_works}


def main():
    tracks = [t for t in load("flug_tracks") if t["year"]]
    played = load("flug_played")
    label = load("existentia")
    own = [t for t in tracks if "remix" not in t["track"].lower() and "rework" not in t["track"].lower()]
    others = [t for t in played if "Flug" not in t["artist"]]
    print(f"{len(tracks)} temas de Flug ({len(own)} originales), {len(played)} temas pinchados en "
          f"{len({t['set_id'] for t in played})} sets ({len(others)} ajenos), {len(label)} temas de Existentia\n")

    # --- Mapa de identidad: cada nivel contra los demas -----------------------------------------
    groups = {
        "Pincha: temas ajenos": others,
        "Pincha: temas suyos": [t for t in played if t not in others],
        "Flug: originales": own,
        "Flug: remixes": [t for t in tracks if t not in own],
        "Flug en Existentia": [t for t in own if t["label"] == "Existentia Music"],
        "Flug en Sleaze": [t for t in own if t["label"] == "Sleaze Records"],
        "Flug en Nachtstrom": [t for t in own if t["label"] == "Nachtstrom Schallplatten"],
        "Existentia: otros artistas": [t for t in label if "Flug" not in t["artist"]],
    }
    try:
        ref = jamendo()
        groups |= {"Jamendo techno": [t for t in ref if "techno" in t["genres"].split()],
                   "Jamendo electronica": ref}
    except FileNotFoundError:
        pass
    groups = {k: v for k, v in groups.items() if len(v) >= 3}
    fig1, names, z = heatmap(groups, "Mapa de identidad · coseno medio entre grupos (diagonal = consistencia interna)")
    print("Mapa de identidad (diagonal = consistencia interna)")
    table(names, z)

    # --- Consistencia dentro de cada set y de cada release, frente al azar ------------------------
    pool = list({t["key"]: t for t in played}.values())
    ranking("Sets con 5+ temas", by(played, lambda t: f"{t['set_year']} {t['set']}", 5), pool)
    ranking("Releases con 3+ temas distintos", by(own, lambda t: f"{t['year']} {t['release']} [{t['label']}]"), own)

    # --- Evolucion: epocas de su discografia entre si y frente a lo que pinchaba ------------------
    era = lambda y: f"{2009 + (y - 2009) // 2 * 2}-{str(2010 + (y - 2009) // 2 * 2)[2:]}"
    eras = dict(sorted(by(own, lambda t: "Publica " + era(t["year"])).items()))
    eras |= dict(sorted(by(others, lambda t: "Pincha " + era(t["set_year"])).items()))
    fig2, names, z = heatmap(eras, "Evolucion · lo que publica y lo que pincha (temas ajenos), por epocas")
    print("\nEvolucion (lo que publica y lo que pincha, por epocas)")
    table(names, z)

    out = DATA / "flug_identity.html"
    out.write_text("<html><head><meta charset='utf-8'><style>body{font-family:sans-serif;margin:24px}</style>"
                   "</head><body><h1>Flug · identidad sonora a tres niveles</h1>"
                   "<p>Coseno medio entre temas (30 s de cada uno, embeddings hendu de BMAT). Mas alto = suena "
                   "mas parecido. Entre parentesis, numero de temas.</p>"
                   + fig1.to_html(full_html=False, include_plotlyjs="cdn")
                   + fig2.to_html(full_html=False, include_plotlyjs=False) + "</body></html>")
    print(f"\n{out}")


if __name__ == "__main__":
    main()

"""Mapa sonoro de uno o varios catalogos a partir de los embeddings de BMAT (ver embed_catalog.py).

Uso:
    python map_catalog.py                                   # data/existentia, hendu, UMAP, color por autor
    python map_catalog.py --preset attune --projection pca --color year
    python map_catalog.py data/existentia data/flug_tracks --window 30   # el 1.o es el principal, el resto referencias
    python map_catalog.py --views 2d paths --out /tmp/mapa.html

Un catalogo es una carpeta con `catalog.json` (lista de canciones con `track`, `artist` y `youtube_id` o
`id`; opcionales `release`, `year`, `url`) y `embeddings/<preset>/<id>.json`. `--color` acepta cualquier
campo del catalogo o derivado (ver `describe`).

Genera un HTML con las comprobaciones (CHECKS) y las vistas (VIEWS). Cerca = suena parecido; los ejes
no significan nada. Clic en un punto: abre la cancion (YouTube en ese segundo, o su `url`).

Anadir algo = rellenar una entrada: una vista en VIEWS, una proyeccion en PROJECTIONS, una comprobacion
en CHECKS, una nota en PRESET_NOTES. Lo demas no cambia. Un catalogo de referencia no necesita codigo:
basta su carpeta.

Mezclar catalogos de duraciones distintas (canciones enteras y previews de 30 s) engana: la media de una
cancion entera esta mas cerca de las demas solo por promediar mas. `--window 30` usa los mismos 30 s
centrales de cada cancion; sin el, el HTML avisa.
"""
import argparse
import hashlib
import html
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
from plotly.colors import qualitative, sample_colorscale

from embed_catalog import key as track_id  # misma regla que al guardar los embeddings

# --- Declaraciones: cada valor se escribe una vez, aqui -------------------------------------------

BIN_S = 10  # tramo comun: hendu da un vector cada 10 s; attune (cada 0.5 s) se promedia a lo mismo
KNN = 5     # vecinos que se miran para medir cuanto deforma una proyeccion
GAP_S = 30  # comprobacion de tramos: lo que se quita alrededor de cada tramo (los tramos seguidos se parecen mucho)
# Todos los vectores de hendu comparten una direccion grande (la media de los tramos unitarios mide ~0.6):
# restar el centro del catalogo principal separa mas los temas (versiones frente al resto: z 1.5 -> 2.1).
CENTER = True
DURATION_RATIO = 2  # si la mediana de duracion de dos catalogos difiere mas que esto, avisa (ver --window)
# Semilla fija = resultado repetible (y un solo hilo); compatibility_layout fija el algoritmo actual de umap-learn.
UMAP = dict(min_dist=0.3, metric="cosine", random_state=42, n_jobs=1, compatibility_layout=True)
# n_neighbors = n // 4 en este rango. Con 27 canciones (6 vecinos) UMAP conserva el 65% de los vecinos en 2D
# y PCA el 44%; con 15 fijos, UMAP no ganaba a PCA y cambiaba mucho con la semilla.
UMAP_NEIGHBORS = (5, 15)
SYMBOLS = ["circle", "diamond", "square", "cross", "x"]  # uno por catalogo; validos en 2D y en 3D
PALETTE = qualitative.Bold + qualitative.Safe
GROUP_FIELDS = ["who", "release", "year", "catalog"]  # campos de la comprobacion de vecinos
PRESET_NOTES = {
    "hendu": "hendu esta entrenado para reconocer la obra y ser robusto a versiones: que un remix caiga "
             "junto a su original es lo esperado, y la firma de un remixer es justo lo que intenta ignorar.",
    "attune": "attune es casi una huella de la grabacion exacta: la media de una cancion entera mezcla "
              "huellas distintas y puede dejar solo lo comun a todas. Fiate de las comprobaciones.",
}


@dataclass(frozen=True)
class View:
    """Forma unica de una vista: que puntos (un `level` de LEVELS), en cuantas dimensiones y como se pintan."""
    title: str
    level: str
    dims: int
    size: float
    labels: bool = False


VIEWS = {
    "2d": View("Mapa 2D · un punto por cancion", "track", 2, 11, labels=True),
    "3d": View("Mapa 3D · un punto por cancion", "track", 3, 6),
    "paths": View(f"Trayectorias 3D · un punto cada {BIN_S} s", "segment", 3, 2.5),
}


# --- Datos ----------------------------------------------------------------------------------------

@dataclass
class Track:
    meta: dict        # campos del catalogo + derivados (describe)
    seq: np.ndarray   # (tramos, dim), filas unitarias
    times: list       # segundo de cada tramo
    vec: np.ndarray   # media unitaria de la cancion


def unit(x):
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def describe(t, catalog):
    """Campos derivados del titulo. Un catalogo puede declararlos el mismo: lo suyo gana."""
    # "Tema (X Remix)" (Beatport, YouTube) o "Tema - X Remix" (Deezer); Rework cuenta como remix.
    remixer = re.search(r"(?:\(| - )([^()]+?) (?:Remix|Rework)\b", t["track"], re.I)
    remixer = remixer and remixer.group(1)
    return {
        "catalog": catalog,
        "base": re.sub(r"\s*(\(.*\)| - .*)", "", t["track"]).strip().lower(),  # tema sin "(... Mix)" ni "- ... Remix"
        "remixer": remixer,
        "remix": f"remix de {remixer}" if remixer else "original",
        "who": f"{remixer} (remix)" if remixer else t.get("artist"),
    } | t


def load(dirs, preset, window):
    """Lee los catalogos. `window` (s): solo esos segundos centrales de cada cancion; 0 = entera."""
    tracks, summary = [], []
    for d in dirs:
        catalog = json.loads((d / "catalog.json").read_text())
        found = 0
        for t in catalog:
            f = d / "embeddings" / preset / f"{track_id(t)}.json"
            vectors = json.loads(f.read_text())["embeddings"] if f.exists() else []
            if not vectors:
                continue
            bins = defaultdict(list)
            for e in vectors:
                bins[int(e["t"] // BIN_S)].append(e["v"])
            keys = sorted(bins)
            if window:
                n = max(1, window // BIN_S)
                keys = keys[max(0, (len(keys) - n) // 2):][:n]
            seq = unit(np.array([np.mean(bins[b], axis=0) for b in keys]))
            tracks.append(Track(describe(t, d.name), seq, [b * BIN_S for b in keys], unit(seq.mean(0))))
            found += 1
        summary.append(f"{d.name}: {found} de {len(catalog)} canciones")
    dims = {t.seq.shape[1] for t in tracks}
    if len(tracks) < 4 or len(dims) != 1:
        raise SystemExit(f"No se puede dibujar ({'; '.join(summary)}; dimensiones {sorted(dims)}): hacen falta "
                         f"al menos 4 canciones con embeddings '{preset}' de la misma dimension.")
    return tracks, summary


def centered(tracks, catalog):
    """Resta el centro (media de las canciones del catalogo principal) y vuelve a normalizar.
    Se usa el principal y no todos: anadir referencias no mueve la escala del catalogo que se estudia."""
    mu = np.mean([t.vec for t in tracks if t.meta["catalog"] == catalog], axis=0)
    return [Track(t.meta, unit(t.seq - mu), t.times, unit(t.vec - mu)) for t in tracks]


def duration_warning(tracks, catalogs, window):
    """Aviso si se mezclan catalogos de duraciones muy distintas sin igualar la ventana."""
    seconds = {c: np.median([len(t.times) * BIN_S for t in tracks if t.meta["catalog"] == c]) for c in catalogs}
    if window or len(seconds) < 2 or max(seconds.values()) <= DURATION_RATIO * min(seconds.values()):
        return ""
    return ("Ojo: duracion mediana " + ", ".join(f"{c} {s:.0f} s" for c, s in seconds.items()) + ". La media de "
            "una cancion larga se parece mas a las demas solo por promediar mas tramos; usa --window "
            f"{int(min(seconds.values()))} para comparar lo mismo en todas.")


@dataclass
class Points:
    """Lo que dibuja una vista: puntos, de que cancion es cada uno y que grupos de puntos se unen."""
    x: np.ndarray         # (n, dim), filas unitarias
    owner: list           # indice de la cancion de cada punto
    seconds: list         # segundo dentro de su cancion
    links: list           # listas de indices de puntos unidos por una linea
    colored_links: bool   # linea del color del grupo (un recorrido) o gris (una relacion)


def track_points(tracks):
    versions = defaultdict(list)
    for i, t in enumerate(tracks):
        versions[t.meta["catalog"], t.meta["base"]].append(i)
    return Points(np.array([t.vec for t in tracks]), list(range(len(tracks))), [0] * len(tracks),
                  [v for v in versions.values() if len(v) > 1], colored_links=False)


def segment_points(tracks):
    owner = [i for i, t in enumerate(tracks) for _ in t.times]
    links = [[p for p, o in enumerate(owner) if o == i] for i in range(len(tracks))]
    return Points(np.vstack([t.seq for t in tracks]), owner, [s for t in tracks for s in t.times],
                  [v for v in links if len(v) > 1], colored_links=True)


LEVELS = {"track": track_points, "segment": segment_points}


# --- Proyecciones ---------------------------------------------------------------------------------

def pca(x, dims):
    x = x - x.mean(0)
    return x @ np.linalg.svd(x, full_matrices=False)[2][:dims].T


def umap_neighbors(n):
    lo, hi = UMAP_NEIGHBORS
    return min(max(n // 4, lo), hi, n - 1)


def umap(x, dims):
    from umap import UMAP as Umap  # import lento (numba): solo si se pide
    return Umap(n_components=dims, n_neighbors=umap_neighbors(len(x)), **UMAP).fit_transform(x)


PROJECTIONS = {"pca": pca, "umap": umap}


def project(x, dims, method, cache):
    """Proyecta una vez: la clave es el contenido, asi que cambiar datos o parametros la invalida sola."""
    params = f"{method}/{dims}" + (f"/{UMAP}/{umap_neighbors(len(x))}" if method == "umap" else "")
    key = hashlib.sha1(x.tobytes() + params.encode()).hexdigest()[:16]
    f = cache / f"{key}.npy"
    if not f.exists():
        cache.mkdir(parents=True, exist_ok=True)
        np.save(f, PROJECTIONS[method](x, dims))
    return np.load(f)


def neighbours(dist, k):
    d = dist.copy()
    np.fill_diagonal(d, np.inf)
    return np.argsort(d, axis=1)[:, :k]


def kept_neighbours(x, xyz):
    """Fraccion de los KNN vecinos reales (coseno) que siguen siendo vecinos en el dibujo, y lo que daria el azar."""
    k = min(KNN, len(x) - 2)
    sq = (xyz ** 2).sum(1)
    real, drawn = neighbours(1 - x @ x.T, k), neighbours(sq[:, None] + sq[None, :] - 2 * xyz @ xyz.T, k)
    kept = np.mean([len(set(a) & set(b)) / k for a, b in zip(real, drawn)])
    return kept, k / (len(x) - 1)


# --- Comprobaciones: numeros que acompanan al dibujo ----------------------------------------------

@dataclass
class Check:
    title: str
    summary: str
    header: tuple = ()
    rows: tuple = ()


def name(t):
    return t.meta["track"].replace(" (Original Mix)", "")


def check_versions(tracks, dist):
    """¿Las versiones de un mismo tema estan mas cerca entre si que dos canciones cualesquiera?"""
    n = len(tracks)
    order = np.argsort(np.argsort(dist + np.eye(n) * 9, axis=1), axis=1) + 1  # order[i, j]: puesto de j entre los vecinos de i
    rows = [(f"{name(tracks[i])} ↔ {name(tracks[j])}", f"{dist[i, j]:.2f}", f"{order[i, j]} y {order[j, i]} de {n - 1}")
            for links in track_points(tracks).links for a, i in enumerate(links) for j in links[a + 1:]]
    every = dist[np.triu_indices(n, 1)]
    if not rows:
        return Check("Versiones del mismo tema", "No hay dos versiones del mismo tema en el mapa.")
    mean = np.mean([float(r[1]) for r in rows])
    return Check("Versiones del mismo tema",
                 f"Distancia coseno media entre versiones: {mean:.2f}. Entre dos canciones cualesquiera: "
                 f"{every.mean():.2f} (desviacion {every.std():.2f}). Si no es claramente menor, el mapa no distingue temas.",
                 ("par", "distancia", "puesto como vecino (1 = el mas cercano)"), tuple(rows))


def check_remixers(tracks, dist):
    """¿Un remix se acerca a los temas propios de su remixer? (la "firma")"""
    rows = []
    for r, t in enumerate(tracks):
        who = t.meta["remixer"]
        own = [i for i, o in enumerate(tracks)
               if who and not o.meta["remixer"] and who in str(o.meta.get("artist")).split(", ")]
        originals = [i for i, o in enumerate(tracks) if not o.meta["remixer"] and i != r
                     and (o.meta["catalog"], o.meta["base"]) == (t.meta["catalog"], t.meta["base"])]
        if own and originals:
            o = originals[0]
            rows.append((name(t), f"{dist[r, o]:.2f}", f"{dist[r, own].mean():.2f}", f"{dist[o, own].mean():.2f}",
                         "si" if dist[r, own].mean() < dist[o, own].mean() else "no"))
    if not rows:
        return Check("Firma del remixer", "No hay remixes con su original y temas propios del remixer en el mapa.")
    return Check("Firma del remixer",
                 f"{len(rows)} remix(es): con tan pocos es una anecdota, no una prueba. Hay indicio de firma si el "
                 "remix queda mas cerca de los temas propios del remixer que el original.",
                 ("remix", "a su original", "a los temas del remixer", "original a los temas del remixer", "¿se acerca?"),
                 tuple(rows))


def same_theme(tracks):
    keys = [(t.meta["catalog"], t.meta["base"]) for t in tracks]
    return np.array([[a == b for b in keys] for a in keys])


def check_groups(tracks, dist):
    """¿El vecino mas cercano de una cancion comparte autor, release, ano...? Comparado con el azar.
    Sin contar las versiones del mismo tema: ya comparten autor y release, e inflarian el resultado."""
    theme = same_theme(tracks)
    nearest = np.where(theme, np.inf, dist).argmin(1)
    rows = []
    for field in GROUP_FIELDS:
        values = [t.meta.get(field) for t in tracks]
        known = [i for i, v in enumerate(values) if v is not None]  # sin dato no es un grupo
        sizes = defaultdict(int)
        for i in known:
            sizes[values[i]] += 1
        if len(sizes) < 2 or max(sizes.values()) < 2:
            continue
        hits = sum(values[i] == values[nearest[i]] for i in known)
        chance = sum(np.mean([values[j] == values[i] for j in np.flatnonzero(~theme[i])]) for i in known)
        rows.append((field, f"{hits} de {len(known)}", f"{chance:.1f} de {len(known)}"))
    return Check("Vecino mas cercano del mismo grupo",
                 "Vecino mas cercano que no sea otra version del mismo tema. Si un campo no supera al azar, "
                 "colorear por el no explica el mapa.",
                 ("campo", "el vecino mas cercano lo comparte", "por azar"), tuple(rows))


def check_segments(tracks, dist):
    """¿Un tramo se parece mas a su cancion que a las demas? Si no, la media de la cancion es un borron."""
    gap = GAP_S // BIN_S
    usable = [i for i, t in enumerate(tracks) if len(t.seq) > 2 * gap + 1]  # queda algo sin el tramo y su entorno
    if not usable:
        return Check("Tramos y su cancion", f"Ninguna cancion dura mas de {(2 * gap + 1) * BIN_S} s (mira --window).")
    centres = np.array([t.vec for t in tracks])
    hits = []
    for i in usable:
        seq = tracks[i].seq
        for k in range(len(seq)):
            own = centres.copy()
            own[i] = unit(seq[np.abs(np.arange(len(seq)) - k) > gap].mean(0))  # la cancion sin el tramo ni su entorno
            hits.append((own @ seq[k]).argmax() == i)
    return Check("Tramos y su cancion",
                 f"El {np.mean(hits):.0%} de los tramos de {BIN_S} s tiene como cancion mas parecida la suya, "
                 f"calculada sin ese tramo ni los {GAP_S} s de alrededor (azar: {1 / len(tracks):.0%}; "
                 f"{len(usable)} canciones de mas de {(2 * gap + 1) * BIN_S} s). Cuanto mas bajo, menos representa un "
                 "solo punto a la cancion: mira las trayectorias.")


CHECKS = [check_versions, check_remixers, check_groups, check_segments]


# --- Dibujo ---------------------------------------------------------------------------------------

def color_map(tracks, field):
    """Valor del campo -> color. Numerico: escala ordenada. Texto: paleta. Sin valor: gris."""
    values = {t.meta.get(field) for t in tracks}
    known = values - {None}
    if not known:
        fields = sorted({k for t in tracks for k in t.meta})
        raise SystemExit(f"Ninguna cancion tiene el campo '{field}'. Campos disponibles: {', '.join(fields)}")
    if all(isinstance(v, (int, float)) for v in known):
        lo, hi = min(known), max(known)
        ordered = sorted(known)
        colors = dict(zip(ordered, sample_colorscale("Viridis", [0.9 * (v - lo) / ((hi - lo) or 1) for v in ordered])))
    else:
        colors = {v: PALETTE[i % len(PALETTE)] for i, v in enumerate(sorted(known, key=str))}
    return colors | ({None: "#999"} if None in values else {})


def hover(t, seconds, many):
    m = t.meta
    line = " · ".join(str(m[k]) for k in ("artist", "release") if m.get(k)) + (f" ({m['year']})" if m.get("year") else "")
    where = f"<br>{m['catalog']}" if many else ""
    return f"<b>{html.escape(m['track'])}</b><br>{html.escape(line)}{where}" + (f"<br>{seconds // 60}:{seconds % 60:02d}" if seconds else "")


def link(t, seconds):
    if t.meta.get("url"):
        return t.meta["url"]
    yid = t.meta.get("youtube_id")
    return f"https://youtu.be/{yid}?t={seconds}" if yid else ""


def draw(view, pts, xyz, tracks, field, colors, catalogs):
    cls = go.Scatter3d if view.dims == 3 else go.Scatter
    coords = lambda idx: dict(zip("xyz", xyz[idx].T))
    value = lambda p: tracks[pts.owner[p]].meta.get(field)
    fig = go.Figure()
    for idx in pts.links:
        style = dict(color=colors[value(idx[0])], width=3) if pts.colored_links else dict(color="#bbb", width=2, dash="dot")
        fig.add_trace(cls(**coords(idx), mode="lines", line=style, hoverinfo="skip", showlegend=False,
                          legendgroup=str(value(idx[0])) if pts.colored_links else None))
    for v, color in colors.items():
        idx = [p for p in range(len(pts.x)) if value(p) == v]
        own = [tracks[pts.owner[p]] for p in idx]
        fig.add_trace(cls(
            **coords(idx), mode="markers+text" if view.labels else "markers",
            name="sin dato" if v is None else str(v), legendgroup=str(v),
            # Solo se rotula el catalogo principal: las referencias pueden ser cientos.
            text=[name(t) if t.meta["catalog"] == catalogs[0] else "" for t in own] if view.labels else None,
            textposition="top center", textfont=dict(size=9),
            marker=dict(size=view.size, color=color, line=dict(width=1, color="white"),
                        symbol=[SYMBOLS[catalogs.index(t.meta["catalog"]) % len(SYMBOLS)] for t in own]),
            hovertext=[hover(t, pts.seconds[p], len(catalogs) > 1) for t, p in zip(own, idx)], hoverinfo="text",
            customdata=[link(t, pts.seconds[p]) for t, p in zip(own, idx)]))
    return fig


def check_html(c):
    cell = lambda tag, row: "<tr>" + "".join(f"<{tag}>{html.escape(str(x))}</{tag}>" for x in row) + "</tr>"
    table = f"<table>{cell('th', c.header)}{''.join(cell('td', r) for r in c.rows)}</table>" if c.rows else ""
    return f"<h3>{c.title}</h3><p>{html.escape(c.summary)}</p>{table}"


PAGE = """<html><head><meta charset='utf-8'><style>
body{{font-family:sans-serif;margin:24px;max-width:1400px}} table{{border-collapse:collapse;font-size:13px}}
td,th{{border-bottom:1px solid #ddd;padding:3px 12px;text-align:left}} p{{max-width:900px}}
</style></head><body>{body}
<script>
document.querySelectorAll('.plotly-graph-div').forEach(div => div.on('plotly_click', e => {{
  const url = e.points[0].customdata;
  if (url) window.open(url, '_blank');
}}));
</script></body></html>"""


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("catalogs", nargs="*", type=Path, default=[Path("data/existentia")],
                   help="carpetas de catalogo; la primera es la principal, el resto referencias")
    p.add_argument("--preset", default="hendu", help="subcarpeta de embeddings/ (hendu, attune)")
    p.add_argument("--projection", default="umap", choices=PROJECTIONS,
                   help="umap (por defecto, conserva mas vecinos) o pca (lineal, instantaneo, sin semilla)")
    p.add_argument("--window", type=int, default=0, help="segundos centrales de cada cancion (0 = entera)")
    p.add_argument("--no-center", dest="center", action="store_false", default=CENTER,
                   help="no restar el centro del catalogo principal")
    p.add_argument("--color", default="who", help="campo del catalogo o derivado: who, artist, year, release, remix, catalog...")
    p.add_argument("--views", nargs="+", default=list(VIEWS), choices=VIEWS)
    p.add_argument("--out", type=Path, help="por defecto, map_<preset>_<projection>_<color>.html en el catalogo principal")
    a = p.parse_args()

    tracks, summary = load(a.catalogs, a.preset, a.window)
    catalogs = [d.name for d in a.catalogs]
    warning = duration_warning(tracks, catalogs, a.window)
    if a.center:
        tracks = centered(tracks, catalogs[0])
    colors = color_map(tracks, a.color)
    centres = np.array([t.vec for t in tracks])
    checks = [check(tracks, 1 - centres @ centres.T) for check in CHECKS]

    body = [f"<h1>{' + '.join(catalogs)} · mapa sonoro</h1>",
            f"<p>{'; '.join(summary)}. Embeddings <b>{a.preset}</b>"
            + (f", {a.window} s centrales" if a.window else "") + (", centrados" if a.center else "")
            + f", color por <b>{a.color}</b>. Cerca = suena parecido segun los embeddings de BMAT; los ejes no tienen "
            "significado ni unidades. Lineas de puntos: versiones del mismo tema. Clic en un punto: abre la cancion."
            + (" Simbolos: " + ", ".join(f"{s} = {c}" for c, s in zip(catalogs, SYMBOLS)) + "." if len(catalogs) > 1 else "")
            + f"</p><p><i>{PRESET_NOTES.get(a.preset, '')}</i></p>"
            + (f"<p><b>{html.escape(warning)}</b></p>" if warning else ""),
            "<details open><summary><b>Comprobaciones</b> (sobre los vectores originales, no sobre el dibujo)</summary>"
            + "".join(check_html(c) for c in checks) + "</details>"]
    for c in checks:
        print(f"\n{c.title}: {c.summary}")
        for row in c.rows:
            print("  " + " | ".join(row))
    print(f"\n{warning}\n" if warning else "")
    for i, key in enumerate(a.views):
        view = VIEWS[key]
        pts = LEVELS[view.level](tracks)
        xyz = project(pts.x, view.dims, a.projection, a.catalogs[0] / ".cache" / "projections")
        kept, chance = kept_neighbours(pts.x, xyz)
        fidelity = (f"{a.projection.upper()}: el dibujo conserva el {kept:.0%} de los {min(KNN, len(pts.x) - 2)} vecinos "
                    f"reales de cada punto (azar: {chance:.0%})")
        print(f"{key}: {fidelity}")
        fig = draw(view, pts, xyz, tracks, a.color, colors, catalogs)
        fig.update_layout(title=dict(text=view.title, subtitle=dict(text=fidelity)), height=750,
                          template="plotly_white", legend=dict(itemsizing="constant"))
        hidden = dict(showticklabels=False, title="")
        fig.update_xaxes(**hidden)
        fig.update_yaxes(**hidden)
        fig.update_scenes(xaxis=hidden, yaxis=hidden, zaxis=hidden)
        body.append(fig.to_html(full_html=False, include_plotlyjs="cdn" if i == 0 else False))

    refs = "".join(f"_+{c}" for c in catalogs[1:])
    window = f"_{a.window}s" if a.window else ""
    out = a.out or a.catalogs[0] / f"map_{a.preset}_{a.projection}{window}_{a.color}{refs}.html"
    out.write_text(PAGE.format(body="\n".join(body)))
    print(f"\n{out}")


if __name__ == "__main__":
    main()

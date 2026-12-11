"""Cuanto se parecen dos canciones, seccion a seccion (sobre lo que calcula structure.analyze).

compare(query, candidate) cruza cada seccion de la consulta con cada seccion del candidato
en cinco dimensiones, todas de 0 a 1:

- melodia:  la voz principal, nota a nota
- armonia:  el cromagrama (los acordes), paso a paso
- ritmo:    tempo y densidad de ataques
- timbre:   MFCC (el color del sonido: instrumentos, produccion)
- genero:   perfil de 400 estilos de Discogs

Melodia y armonia se comparan como secuencias alineadas con DTW, no como promedios: dos
canciones tonales cualesquiera usan notas parecidas, lo que delata a una version es el
orden. El DTW deja que una version vaya entre la mitad y el doble de rapido, y el
candidato se transporta antes al tono de la consulta (OTI, Serra et al. 2008).

Las escalas (`_stretch`) estan calibradas con pocos pares (una version y su original
contra canciones sin relacion). Sirven para ordenar y colorear, no son probabilidades.
"""
import numpy as np

DIMENSIONS = {
    "melody": {"label": "Melodía", "weight": 0.30},
    "harmony": {"label": "Armonía", "weight": 0.30},
    "rhythm": {"label": "Ritmo", "weight": 0.15},
    "timbre": {"label": "Timbre", "weight": 0.10},
    "genre": {"label": "Género", "weight": 0.15},
}
HIGH, LOW = 0.55, 0.30   # una pareja de secciones se parece mucho / poco (calibrado: misma obra ~0,45-0,6; sin relacion ~0,15)
MARGIN = 4.0             # segundos de mas a cada lado de la seccion del candidato: los cortes no caen igual
SILENT_COST = 0.6        # coste de alinear un paso sin voz: algo peor que la media, sin castigar del todo
MIN_VOICED = 0.25        # por debajo, la seccion no tiene melodia que comparar
# Valores crudos (1 - coste medio del DTW) entre canciones sin relacion y entre versiones de la misma obra.
RAW = {"melody": (0.52, 0.72), "harmony": (0.70, 0.85), "genre": (0.30, 0.95)}


def _cos(a, b) -> float:
    a, b = np.asarray(a, float), np.asarray(b, float)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def _stretch(value: float, dim: str) -> float:
    """Lleva un valor crudo a 0-1 segun lo tipico entre canciones sin relacion y entre versiones."""
    floor, ceiling = RAW[dim]
    return float(np.clip((value - floor) / (ceiling - floor), 0, 1))


def transposition(query: dict, candidate: dict) -> int:
    """Semitonos que hay que subir el candidato para que suene en el tono de la consulta."""
    q, c = np.array(query["chroma"]), np.array(candidate["chroma"])
    return int(np.argmax([_cos(q, np.roll(c, k)) for k in range(12)]))


# ── Alineamiento ─────────────────────────────────────────────────────────────

def _align(cost: np.ndarray) -> float:
    """Coste medio por paso de la consulta del mejor camino DTW.

    Filas: la seccion de la consulta, entera. Columnas: la ventana del candidato, donde el
    camino puede empezar y acabar en cualquier punto. Pasos (1,1), (1,2) y (2,1): el tempo
    puede ir de la mitad al doble. Cada fila cuenta una sola vez, asi que dividir por el
    numero de filas da el coste medio.
    """
    n, m = cost.shape
    D = np.full((n, m), np.inf)
    D[0] = cost[0]
    for i in range(1, n):
        best = np.full(m, np.inf)
        best[1:] = D[i - 1, :-1]
        best[2:] = np.minimum(best[2:], D[i - 1, :-2])
        if i >= 2:
            best[1:] = np.minimum(best[1:], D[i - 2, :-1] + cost[i - 1, 1:])
        D[i] = cost[i] + best
    end = D[-1].min()
    return float(end / n) if np.isfinite(end) else 1.0


def _window(song: dict, start: float, end: float, rows: int) -> slice:
    """Pasos de la secuencia entre start y end, con margen, y al menos `rows` de largo."""
    step, total = song["seq"]["step"], len(song["seq"]["chroma"])
    a, b = int((start - MARGIN) / step), int((end + MARGIN) / step)
    if b - a < rows:
        a, b = a - (rows - (b - a)) // 2 - 1, b + (rows - (b - a)) // 2 + 1
    return slice(max(0, a), min(total, b))


def _section_seq(song: dict, section: dict, kind: str) -> np.ndarray:
    step = song["seq"]["step"]
    return np.array(song["seq"][kind][int(section["start"] / step):int(section["end"] / step)])


def _sequence_score(query: dict, qsec: dict, candidate: dict, csec: dict, kind: str, shift: int) -> float | None:
    A = _section_seq(query, qsec, kind)
    B = np.array(candidate["seq"][kind][_window(candidate, csec["start"], csec["end"], len(A))])
    if len(A) < 4 or len(B) < 4:
        return None
    B = np.roll(B, shift, axis=1)
    if kind == "melody":
        voiced_a, voiced_b = A.any(1), B.any(1)
        if voiced_a.mean() < MIN_VOICED or voiced_b.mean() < MIN_VOICED:
            return None  # sin voz principal clara no hay melodia que comparar
        A, B = A / (np.linalg.norm(A, axis=1, keepdims=True) + 1e-9), B / (np.linalg.norm(B, axis=1, keepdims=True) + 1e-9)
        cost = 1 - A @ B.T
        cost[~voiced_a] = SILENT_COST
        cost[:, ~voiced_b] = SILENT_COST
    else:
        cost = 1 - A @ B.T
    return _stretch(1 - _align(np.clip(cost, 0, 1)), "harmony" if kind == "chroma" else kind)


# ── Dimensiones globales por seccion ─────────────────────────────────────────

def _tempo_gap(a: float, b: float) -> float:
    """Distancia en octavas de tempo, perdonando el doble y la mitad (errores tipicos del detector)."""
    return min(abs(np.log2(a * f / b)) for f in (0.5, 1, 2))


def _rhythm(q: dict, c: dict) -> float:
    tempo = np.exp(-(_tempo_gap(q["bpm"], c["bpm"]) / 0.12) ** 2)
    density = np.exp(-abs(np.log((q["onset_rate"] + 0.3) / (c["onset_rate"] + 0.3))) / 0.5)
    return float(0.6 * tempo + 0.4 * density)


def _timbre(q: dict, c: dict) -> float:
    return float(np.exp(-np.linalg.norm(np.array(q["mfcc"]) - np.array(c["mfcc"])) / 60))


def _genre(q: dict, c: dict) -> float | None:
    if not q.get("genre") or not c.get("genre"):
        return None
    return _stretch(_cos(q["genre"], c["genre"]), "genre")


def _total(scores: dict) -> float:
    used = {k: v for k, v in scores.items() if v is not None}
    weight = sum(DIMENSIONS[k]["weight"] for k in used)
    return sum(DIMENSIONS[k]["weight"] * v for k, v in used.items()) / weight if weight else 0.0


def pair(query: dict, i: int, candidate: dict, j: int, shift: int) -> dict:
    """Similitud entre la seccion i de la consulta y la j del candidato, por dimension y total."""
    q, c = query["sections"][i], candidate["sections"][j]
    scores = {"melody": _sequence_score(query, q, candidate, c, "melody", shift),
              "harmony": _sequence_score(query, q, candidate, c, "chroma", shift),
              "rhythm": _rhythm(q, c), "timbre": _timbre(q, c), "genre": _genre(q, c)}
    return {**{k: (None if v is None else round(v, 3)) for k, v in scores.items()}, "total": round(_total(scores), 3)}


def self_similarity(song: dict) -> list[list[float]]:
    """Secciones de una cancion entre si, solo por armonia y melodia: para ponerles letra (A, B, C...)."""
    n = len(song["sections"])
    S = [[1.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i):
            q, c = song["sections"][i], song["sections"][j]
            values = [v for v in (_sequence_score(song, q, song, c, "chroma", 0),
                                  _sequence_score(song, q, song, c, "melody", 0)) if v is not None]
            S[i][j] = S[j][i] = float(np.mean(values)) if values else 0.0
    return S


# ── Comparacion completa ─────────────────────────────────────────────────────

def _level(score: float) -> str:
    return "alta" if score >= HIGH else "baja" if score < LOW else "media"


def compare(query: dict, candidate: dict) -> dict:
    shift = transposition(query, candidate)
    qs, cs = query["sections"], candidate["sections"]
    matrix = [[pair(query, i, candidate, j, shift) for j in range(len(cs))] for i in range(len(qs))]

    # Para cada seccion de la consulta, la seccion del candidato que mas se le parece.
    best = []
    for i, row in enumerate(matrix):
        j = max(range(len(row)), key=lambda j: row[j]["total"])
        best.append({"query": i, "candidate": j, **row[j], "level": _level(row[j]["total"]),
                     "start": qs[i]["start"], "end": qs[i]["end"]})

    # Resumen por dimension: media de las mejores parejas, ponderada por lo que dura cada seccion.
    seconds = [s["end"] - s["start"] for s in qs]
    overall = {}
    for dim in DIMENSIONS:
        values = [(b[dim], w) for b, w in zip(best, seconds) if b[dim] is not None]
        overall[dim] = round(sum(v * w for v, w in values) / sum(w for _, w in values), 3) if values else None
    # El genero se compara con la cancion entera: es mas estable que seccion a seccion.
    if query.get("genre_mean") and candidate.get("genre_mean"):
        overall["genre"] = round(_stretch(_cos(query["genre_mean"], candidate["genre_mean"]), "genre"), 3)
    overall["total"] = round(_total({k: overall[k] for k in DIMENSIONS}), 3)

    return {
        "transposition": shift if shift <= 6 else shift - 12,
        "tempo": {"query": query["bpm"], "candidate": candidate["bpm"]},
        "key": {"query": f"{query['key']} {query['scale']}", "candidate": f"{candidate['key']} {candidate['scale']}"},
        "dimensions": {k: v["label"] for k, v in DIMENSIONS.items()},
        "overall": overall,
        "level": _level(overall["total"]),
        "best": best,
        "matrix": [[cell["total"] for cell in row] for row in matrix],
        "matrix_by_dimension": {dim: [[cell[dim] for cell in row] for row in matrix] for dim in DIMENSIONS},
    }

"""Presentacion HTML del analisis de identidad sonora de Flug (ver identity.py).

Uso:
    python slides.py            # escribe fullfine/flug_identidad.html
    xdg-open fullfine/flug_identidad.html

Todas las cifras se calculan aqui a partir de los embeddings, asi que la presentacion no se
desincroniza de los datos; el diseno esta en slides_template.html. El audio se reproduce desde data/ con rutas relativas: abre el HTML
desde fullfine/ dentro del repo. Teclas: flechas / espacio para pasar, F pantalla completa.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np

from identity import jamendo, load, sim, unit

OUT = Path("fullfine/flug_identidad.html")
ROOT = Path(__file__).parent


def audio(t, folder):
    """Ruta relativa al mp3 desde fullfine/ y segundo donde empezar."""
    start = 30 if t["duration"] > 60 else 0
    return f"../data/{folder}/audio/{t['key']}.mp3", start


def clip(t, folder, **extra):
    src, start = audio(t, folder)
    return {"title": t["track"], "artist": t["artist"], "release": t.get("release") or "",
            "year": t.get("year"), "src": src, "start": start} | extra


def is_remix(t):
    return "remix" in t["track"].lower() or "rework" in t["track"].lower()


def releases(rows, min_works=3):
    groups = defaultdict(list)
    for t in rows:
        groups[(t["release"], t["year"], t.get("label"))].append(t)
    return {k: g for k, g in groups.items() if k[0] and len({t["work"] for t in g}) >= min_works}


def build():
    tracks = [t for t in load("flug_tracks") if t["year"]]
    own = [t for t in tracks if not is_remix(t)]
    played = load("flug_played")
    others = [t for t in played if "Flug" not in t["artist"]]
    label = load("existentia")
    guests = [t for t in label if "Flug" not in t["artist"]]
    ref = jamendo()

    eps = releases(own)
    ep_sims = {k: sim(g, g) for k, g in eps.items()}
    scale = [
        {"name": "Un EP de Flug", "note": f"media de {len(eps)} EPs", "v": float(np.mean(list(ep_sims.values()))),
         "group": "productor"},
        {"name": "Su sello, Existentia", "note": f"{len(label)} temas, 8 EPs", "v": sim(label, label), "group": "sello"},
        {"name": "Flug productor", "note": f"{len(own)} temas, 2009–2026", "v": sim(own, own), "group": "productor"},
        {"name": "Flug DJ", "note": f"{len(others)} temas ajenos en {len({t['set_id'] for t in played})} sets",
         "v": sim(others, others), "group": "dj"},
        {"name": "Electrónica al azar", "note": f"{len(ref)} temas de MTG-Jamendo", "v": sim(ref, ref), "group": "ref"},
    ]

    # Existentia: cada EP, quien lo firma y que tan compacto es frente a temas del sello al azar.
    label_eps = []
    for (name, year, _), g in releases(label, 2).items():
        artists = sorted({a for t in g for a in t["artist"].split(", ")})
        label_eps.append({"name": re.sub(r"\s*\[.*\]", "", name), "code": (re.search(r"\[(.*)\]", name) or [""])[0],
                          "artists": ", ".join(artists), "flug": "Flug" in artists, "v": sim(g, g),
                          "tracks": [clip(t, "existentia") for t in g]})
    label_eps.sort(key=lambda e: -e["v"])
    by_artist = defaultdict(list)
    for t in label:
        for a in t["artist"].split(", "):
            by_artist[a].append(t)
    flug_in_label = by_artist["Flug"]

    # Cercania de cada tema al sonido medio de Flug productor (para sus temas, sin contarse a si mismos).
    total = np.sum([t["vec"] for t in own], 0)
    centre_own = lambda t, own_track=False: float(t["vec"] @ unit(total - t["vec"] if own_track else total))
    rng = np.random.default_rng(0)
    strip = []
    for group, rows, folder, own_track in (("productor", own, "flug_tracks", True), ("sello", guests, "existentia", False),
                                           ("dj", list({t["key"]: t for t in others}.values()), "flug_played", False),
                                           ("ref", [ref[i] for i in rng.choice(len(ref), 200, replace=False)], None, False)):
        for t in rows:
            item = {"g": group, "v": round(centre_own(t, own_track), 4), "title": t.get("track") or t.get("title"),
                    "artist": t["artist"]}
            if folder:
                item |= clip(t, folder)
            strip.append(item)

    # Gancho: dos temas de Existentia y uno de lo que pincha que el modelo pone lejos del sello. No el
    # mas lejano (es hip hop: demasiado facil), sino el del percentil 20: techno que podria colar.
    centre = np.mean([t["vec"] for t in guests], 0)
    outsider = sorted({t["key"]: t for t in others}.values(), key=lambda t: float(t["vec"] @ centre))[len(others) // 5]
    insiders = sorted(guests, key=lambda t: -float(t["vec"] @ centre))[:2]
    quiz = [clip(insiders[0], "existentia", odd=False), clip(outsider, "flug_played", odd=True),
            clip(insiders[1], "existentia", odd=False)]
    for q, t in zip(quiz, (insiders[0], outsider, insiders[1])):
        q["to_label"] = float(t["vec"] @ centre / np.linalg.norm(centre))

    return {
        "counts": {"played": len(played), "played_unique": len({t["key"] for t in played}),
                   "sets": len({t["set_id"] for t in played}), "own": len(own), "tracks": len(tracks),
                   "label": len(label), "labels": len({t["label"] for t in tracks if t["label"]})},
        "scale": scale,
        "label_vs_flug": sim(guests, flug_in_label),
        "flug_in_label": sim(flug_in_label, flug_in_label),
        "label_eps": label_eps,
        "strip": strip,
        "quiz": quiz,
    }


def main():
    data = build()
    OUT.parent.mkdir(exist_ok=True)
    html = (ROOT / "slides_template.html").read_text()
    OUT.write_text(html.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False)))
    print(OUT)


if __name__ == "__main__":
    main()

"""Parentesco entre canciones ya analizadas.

- relation(a, b): la "prueba de paternidad" entre dos canciones.
- library(results): el arbol genealogico de todo lo analizado (canciones, autores y vinculos).

Funciones puras: trabajan sobre los ADN que devuelve dna.build, sin red.
"""
import json
import re
from itertools import combinations

from .config import CACHE
from .dna import norm

VERDICTS = {
    "misma_obra": "Son la misma obra",
    "misma_obra_probable": "Probablemente son la misma obra",
    "comparten_autores": "Son parientes: comparten autores",
    "sin_parentesco": "Sin parentesco conocido",
}


def _tokens(name: str) -> frozenset[str]:
    return frozenset(t for t in norm(name).split() if len(t) > 1)


def same_person(a: str, b: str) -> bool:
    """«Lennon John Winston» y «John Lennon» son la misma persona; «A Brown» y «J Brown» no."""
    if norm(a) == norm(b):
        return True
    ta, tb = _tokens(a), _tokens(b)
    small, big = sorted((ta, tb), key=len)
    return len(small) >= 2 and small <= big


def _title_key(title: str | None) -> str:
    return norm(re.sub(r"\(.*?\)|\[.*?\]", "", title or ""))


def summary(result: dict) -> dict:
    """Lo que hace falta de una cancion para compararla y dibujarla en el arbol."""
    writers: list[str] = []
    for work in result["works"]:
        for name in work["writers"]:
            if not any(same_person(name, known) for known in writers):
                writers.append(name)
    return {
        "id": result["video"]["id"],
        "title": result["video"].get("title") or result["video"]["id"],
        "channel": result["video"].get("channel"),
        "kind": result["kind"],
        "duration": result["video"]["duration"],
        "works": [{"id": w["id"], "title": w["title"], "artist": w["artist"], "seconds": w["seconds"],
                   "by_video_artist": w["by_video_artist"]} for w in result["works"]],
        "writers": writers,
    }


def relation(a: dict, b: dict) -> dict:
    """Prueba de paternidad entre dos ADN.

    `score` va de 0 a 1: 1 si comparten obra; si no, la proporcion de autores compartidos
    sobre el total de autores de las dos (indice de Jaccard). No es una probabilidad.
    """
    writers_a, writers_b = summary(a)["writers"], summary(b)["writers"]
    shared = [name for name in writers_a if any(same_person(name, other) for other in writers_b)]
    only_a = [n for n in writers_a if n not in shared]
    only_b = [n for n in writers_b if not any(same_person(n, s) for s in shared)]

    same, probable = [], []
    for wa in a["works"]:
        for wb in b["works"]:
            if wa["id"] == wb["id"]:
                same.append(wa)
            elif _title_key(wa["title"]) and _title_key(wa["title"]) == _title_key(wb["title"]):
                # Mismo titulo no basta («Stronger» hay muchas): hace falta algo mas.
                versions_a = {norm(v["artist"]) for v in wa["versions"]} | {norm(wa["artist"])}
                versions_b = {norm(v["artist"]) for v in wb["versions"]} | {norm(wb["artist"])}
                both_credited = any(same_person(x, y) for x in wa["writers"] for y in wb["writers"])
                if both_credited or versions_a & versions_b:
                    probable.append(wa)

    if same:
        verdict, score = "misma_obra", 1.0
    elif probable:
        verdict, score = "misma_obra_probable", 1.0
    else:
        total = len(shared) + len(only_a) + len(only_b)
        score = len(shared) / total if total else 0.0
        verdict = "comparten_autores" if shared else "sin_parentesco"

    works = same or probable
    return {
        "verdict": verdict,
        "label": VERDICTS[verdict],
        "score": round(score, 3),
        "shared_works": [{"id": w["id"], "title": w["title"], "artist": w["artist"]} for w in works],
        "shared_writers": shared,
        "writers_only_a": only_a,
        "writers_only_b": only_b,
        "explanation": _explain(verdict, a, b, works, shared),
    }


def _explain(verdict: str, a: dict, b: dict, works: list[dict], shared: list[str]) -> str:
    name_a, name_b = (r["video"].get("title") or r["video"]["id"] for r in (a, b))
    if verdict in ("misma_obra", "misma_obra_probable"):
        work = works[0]
        maybe = "" if verdict == "misma_obra" else " (coinciden título y créditos, pero BMAT no las registra con el mismo código)"
        originals = [n for r, n in ((a, name_a), (b, name_b))
                     if any(w["id"] == work["id"] and w["by_video_artist"] for w in r["works"])]
        who = f" La grabación de referencia es de {work['artist']}."
        if len(originals) == 1:
            who = f" «{originals[0]}» es de {work['artist']}, el artista de la grabación de referencia; la otra es una versión."
        return f"Las dos contienen «{work['title']}»{maybe}.{who}"
    if verdict == "comparten_autores":
        people = ", ".join(shared[:6]) + ("…" if len(shared) > 6 else "")
        return (f"Son obras distintas, pero comparten {len(shared)} autor(es) acreditado(s): {people}. "
                "Suele indicar un sample, una interpolación o el mismo equipo de compositores.")
    if not a["works"] or not b["works"]:
        return "BMAT no ha reconocido ninguna obra en al menos una de las dos, así que no hay nada que comparar."
    return "Son obras distintas y no comparten ningún autor acreditado."


def cached_results() -> list[dict]:
    """Todos los analisis guardados en .cache/dna."""
    folder = CACHE / "dna"
    files = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime) if folder.exists() else []
    return [json.loads(p.read_text(encoding="utf-8")) for p in files]


def library(results: list[dict]) -> dict:
    """Arbol genealogico: canciones, autores que aparecen en mas de una, y vinculos entre canciones."""
    songs = [summary(r) for r in results]
    links = []
    for a, b in combinations(results, 2):
        rel = relation(a, b)
        if rel["verdict"] != "sin_parentesco":
            links.append({"a": a["video"]["id"], "b": b["video"]["id"],
                          **{k: rel[k] for k in ("verdict", "label", "score", "shared_works", "shared_writers")}})

    writers: list[dict] = []  # cada autor, con las canciones donde aparece
    for song in songs:
        for name in song["writers"]:
            known = next((w for w in writers if same_person(w["name"], name)), None)
            if known is None:
                writers.append({"name": name, "songs": [song["id"]]})
            elif song["id"] not in known["songs"]:
                known["songs"].append(song["id"])
                known["name"] = max(known["name"], name, key=len)  # la forma mas completa del nombre
    shared = sorted((w for w in writers if len(w["songs"]) > 1), key=lambda w: -len(w["songs"]))

    return {"songs": songs, "links": links, "shared_writers": shared,
            "totals": {"songs": len(songs), "links": len(links), "writers": len(writers)}}

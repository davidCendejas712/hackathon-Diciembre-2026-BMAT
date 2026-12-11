"""ADN de una cancion en la terminal.

Uso:
    python -m adn https://www.youtube.com/watch?v=rog8ou-ZepE
    python -m adn rog8ou-ZepE --refresh     # ignora el analisis guardado
    python -m adn compare <enlace> <enlace> # prueba de paternidad entre dos canciones
    python -m adn library                   # arbol genealogico de todo lo analizado
"""
import logging
import sys

from . import bmat, kinship
from .scan import analyze, parse_video_id


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def _result(video_id: str) -> dict:
    """ADN completo de un video (de cache si ya se analizo)."""
    result = {}
    for event in analyze(video_id):
        if event["event"] == "dna":
            result = event["dna"]
        elif event["event"] == "story":
            result["story"] = event["story"]
    return result


def compare(args: list[str]) -> int:
    ids = [parse_video_id(a) for a in args]
    if len(ids) != 2 or not all(ids):
        print(__doc__)
        return 2
    try:
        a, b = (_result(i) for i in ids)
    except bmat.BmatError as e:
        print(f"BMAT no pudo analizar uno de los videos: {e} (request_id={e.request_id})")
        return 1
    rel = kinship.relation(a, b)
    print(f"A: {a['video'].get('title')}\nB: {b['video'].get('title')}")
    print(f"\n{rel['label']}  (parentesco {rel['score']:.0%})\n{rel['explanation']}")
    if rel["shared_writers"]:
        print(f"\nAutores compartidos: {', '.join(rel['shared_writers'])}")
    print(f"Solo en A: {', '.join(rel['writers_only_a']) or '—'}\nSolo en B: {', '.join(rel['writers_only_b']) or '—'}")
    return 0


def show_library() -> int:
    lib = kinship.library(kinship.cached_results())
    titles = {s["id"]: s["title"] for s in lib["songs"]}
    print(f"{lib['totals']['songs']} canciones analizadas, {lib['totals']['links']} vínculos\n")
    for link in lib["links"]:
        detail = ", ".join(link["shared_writers"][:4]) or ", ".join(w["title"] for w in link["shared_works"])
        print(f"  {titles[link['a']][:38]:<38} ↔ {titles[link['b']][:38]:<38} {link['label']} ({detail})")
    if lib["shared_writers"]:
        print("\nAutores que aparecen en más de una canción")
        for w in lib["shared_writers"][:15]:
            print(f"  {w['name']}: {len(w['songs'])} canciones")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args and args[0] == "compare":
        return compare(args[1:])
    if args and args[0] == "library":
        return show_library()
    video_id = parse_video_id(args[0]) if args else None
    if not video_id:
        print(__doc__)
        return 2

    result = story = None
    try:
        for event in analyze(video_id, refresh="--refresh" in sys.argv):
            if event["event"] == "start":
                print(f"{event['video'].get('title') or video_id}  ({event['video'].get('channel') or '?'})")
            elif event["event"] == "window":
                print(f"  ventana {event['done']}/{event['total']}", end="\r", flush=True)
            elif event["event"] == "dna":
                result = event["dna"]
            elif event["event"] == "story":
                story = event["story"]
    except bmat.BmatError as e:
        print(f"\nBMAT no pudo analizar el video: {e} (request_id={e.request_id})")
        return 1

    works = {w["id"]: w for w in result["works"]}
    print(f"\nTipo: {result['kind']} · identificado {clock(result['identified_seconds'])} "
          f"de {clock(result['video']['duration'])} · {clock(result['overlap_seconds'])} con dos obras a la vez")
    print("\nLínea de tiempo")
    for s in result["segments"]:
        work = works[s["work"]]
        print(f"  {clock(s['start']):>5}-{clock(s['end']):<5}  {work['artist']} - {work['title']}  (conf {s['confidence']:.0f})")
    print("\nObras")
    for w in result["works"]:
        print(f"  {w['artist']} - {w['title']}  [{clock(w['seconds'])}]")
        print(f"      autores: {', '.join(w['writers']) or 'sin datos'}")
        if w["versions"]:
            print(f"      otras versiones ({w['versions_total']}): "
                  + "; ".join(f"{v['artist']} - {v['title']}" for v in w["versions"][:4]))
        origin = (story or {}).get("origins", {}).get(w["id"])
        if origin:
            source = f" ← {origin['source_artist']} - {origin['source_title']}" if origin["source_title"] else ""
            print(f"      Claude ({origin['certainty']}): {origin['relation']}{source}. {origin['explanation']}")
    if story:
        print(f"\n{story['headline']}\n{story['text']}")
    else:
        print("\n(Sin historia: Claude no estaba disponible.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""ADN de una cancion en la terminal.

Uso:
    python -m adn https://www.youtube.com/watch?v=rog8ou-ZepE
    python -m adn rog8ou-ZepE --refresh     # ignora el analisis guardado
"""
import logging
import sys

from . import bmat
from .scan import analyze, parse_video_id


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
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
          f"de {clock(result['video']['duration'])}")
    print("\nLínea de tiempo")
    for s in result["segments"]:
        work = works.get(s["work"])
        label = f"{work['artist']} - {work['title']}  (conf {s['confidence']:.0f})" if work else "·  sin identificar"
        print(f"  {clock(s['start']):>5}-{clock(s['end']):<5}  {label}")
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

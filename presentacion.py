"""Abre una presentacion de fullfine/ en el navegador.

Uso:
    python presentacion.py              # identidad sonora de Flug
    python presentacion.py techno       # la primera cuyo nombre contenga "techno"
    python presentacion.py --lista      # las que hay
"""
import sys
import webbrowser
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "fullfine"
DEFAULT = "flug_identidad"


def main():
    decks = sorted(FOLDER.glob("*.html"))
    arg = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    if arg in ("--lista", "-l"):
        for d in decks:
            print(d.stem)
        return
    match = next((d for d in decks if arg.lower() in d.stem.lower()), None)
    if not match:
        sys.exit(f"No hay ninguna presentacion con '{arg}'. Disponibles: {', '.join(d.stem for d in decks)}")
    print(match)
    webbrowser.open(match.as_uri())


if __name__ == "__main__":
    main()

"""Rutas, constantes y lectura de claves."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
WEB = ROOT / "web"

# /v1/match analiza 60 s por llamada, pero `hendu` solo devuelve tramos entre los
# segundos 10 y 50 de la ventana: con un paso de 40 s las ventanas encajan sin huecos.
WINDOW_STEP = 40
MAX_SCAN_SECONDS = 20 * 60  # de un video largo solo se escanean los primeros 20 min

CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")


def secret(*names: str) -> str:
    """Primera variable de entorno definida, sin comillas ni espacios sobrantes."""
    for name in names:
        value = os.environ.get(name, "").strip().strip('"').strip("'")
        if value:
            return value
    return ""

"""Claude cuenta de donde viene la cancion a partir de lo que identifico BMAT.

BMAT dice QUE obra suena y quien la escribio. Lo que no dice es si eso es una version
o si hay un sample detras: esa parte la deduce Claude y la web la muestra como deduccion.
"""
import json
import logging

import anthropic

from .config import CLAUDE_MODEL, secret

log = logging.getLogger(__name__)

SYSTEM = """\
Eres el narrador de «El ADN de una canción», una web que muestra de qué obras está hecha \
una canción de YouTube. Recibes en JSON lo que ha identificado el sistema de reconocimiento \
musical de BMAT al escanear el vídeo:

- `video`: título y canal de YouTube.
- `tipo`: clasificación automática (original, version, popurri o mashup; en un mashup \
dos obras suenan a la vez).
- `obras`: cada obra detectada, con su grabación más conocida (`titulo`, `artista`), los \
autores registrados de la composición (`autores`), cuántos segundos suena y otras \
grabaciones de la misma obra que también coinciden (`otras_versiones`).
- `linea_de_tiempo`: en qué tramos suena cada obra (pueden solaparse).

Tu trabajo es explicar el origen de la canción a alguien curioso, en español y sin jerga:

1. Para cada obra, decide su relación con el vídeo. Fíjate en los autores: cuando entre \
ellos hay personas ajenas al artista (por ejemplo, los miembros de otro grupo), suele \
haber un sample o una interpolación de una canción anterior; di cuál si la conoces. Si el \
artista del vídeo no es el de la grabación más conocida, probablemente es una versión.
2. El reconocimiento no es perfecto: a veces atribuye un tramo a otra canción que usa la \
misma base o el mismo sample. Si una obra detectada no encaja con el vídeo, márcala como \
`coincidencia_dudosa` y explica por qué puede haber saltado.
3. Apóyate en los datos y en lo que sabes de música. Cuando algo sea una suposición, baja \
la `certeza`; no inventes títulos ni autores que no conozcas.

El titular es una frase corta y con gancho. La historia son de dos a cuatro frases.\
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "titular": {"type": "string"},
        "historia": {"type": "string"},
        "origenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "obra": {"type": "string", "description": "El `id` de la obra tal como viene en la entrada"},
                    "relacion": {"type": "string",
                                 "enum": ["original", "version", "sample_o_interpolacion", "coincidencia_dudosa"]},
                    "fuente_titulo": {"type": "string",
                                      "description": "Canción anterior de la que procede; vacío si no aplica"},
                    "fuente_artista": {"type": "string"},
                    "autores_heredados": {"type": "array", "items": {"type": "string"},
                                          "description": "Autores de la lista que vienen de esa canción anterior"},
                    "explicacion": {"type": "string", "description": "Una frase"},
                    "certeza": {"type": "string", "enum": ["alta", "media", "baja"]},
                },
                "required": ["obra", "relacion", "fuente_titulo", "fuente_artista",
                             "autores_heredados", "explicacion", "certeza"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["titular", "historia", "origenes"],
    "additionalProperties": False,
}
# Modelos que admiten `fallbacks`: si un clasificador de seguridad rechaza la peticion,
# la API la reintenta sola en otro modelo.
_FALLBACK_PREFIXES = ("claude-fable-5", "claude-opus-5", "claude-sonnet-5-5")


def _payload(result: dict) -> dict:
    titles = {w["id"]: w["title"] for w in result["works"]}
    return {
        "video": {"titulo": result["video"].get("title"), "canal": result["video"].get("channel"),
                  "duracion_s": result["video"]["duration"]},
        "tipo": result["kind"],
        "obras": [{
            "id": w["id"], "titulo": w["title"], "artista": w["artist"], "autores": w["writers"],
            "segundos": w["seconds"], "artista_coincide_con_el_video": w["by_video_artist"],
            "otras_versiones": [f'{v["artist"]} - {v["title"]}' for v in w["versions"][:8]],
        } for w in result["works"]],
        "linea_de_tiempo": [{"de": s["start"], "a": s["end"], "obra": titles[s["work"]],
                             "fiabilidad": "debil" if s.get("weak") else "normal"}
                            for s in result["segments"]],
    }


def tell(result: dict) -> dict | None:
    """Titular, historia y origen de cada obra; None si Claude no esta disponible."""
    key = secret("ANTHROPIC_API_KEY")
    extra = {}
    if CLAUDE_MODEL.startswith(_FALLBACK_PREFIXES):
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        response = client.beta.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=16000,
            system=SYSTEM,
            messages=[{"role": "user", "content": json.dumps(_payload(result), ensure_ascii=False)}],
            output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
            **extra,
        )
    except anthropic.AuthenticationError:
        log.warning("Claude: clave no valida; el ADN se muestra sin historia")
        return None
    except anthropic.RateLimitError:
        log.warning("Claude: limite de peticiones; el ADN se muestra sin historia")
        return None
    except anthropic.APIStatusError as e:
        log.warning("Claude: error %s (%s); el ADN se muestra sin historia", e.status_code, e.message)
        return None
    except anthropic.AnthropicError as e:  # sin credenciales, red caida...
        log.warning("Claude no disponible (%s); el ADN se muestra sin historia", e)
        return None

    if response.stop_reason != "end_turn":
        log.warning("Claude termino con stop_reason=%s", response.stop_reason)
        return None
    told = json.loads(next(b.text for b in response.content if b.type == "text"))
    known = {w["id"] for w in result["works"]}
    return {
        "headline": told["titular"],
        "text": told["historia"],
        "origins": {o["obra"]: {
            "relation": o["relacion"], "source_title": o["fuente_titulo"], "source_artist": o["fuente_artista"],
            "inherited_writers": o["autores_heredados"], "explanation": o["explicacion"], "certainty": o["certeza"],
        } for o in told["origenes"] if o["obra"] in known},
        "model": response.model,
    }

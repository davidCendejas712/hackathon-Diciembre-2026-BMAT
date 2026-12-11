# Arquitectura

Cómo está construido [el ADN de una canción](idea.md). Hay un prototipo básico que hace todo el recorrido; lo que falta está en la última sección.

## Flujo

```
 navegador                    backend (Python)                         servicios
┌──────────┐  enlace   ┌────────────────────────────┐
│  web/    │──────────▶│ 1. extraer ID de YouTube   │
│          │           │ 2. descargar el audio      │──▶ BMAT  GET  /v1/youtube/{id}
│          │           │ 3. escanear en ventanas    │──▶ BMAT  POST /v1/match (×N)
│          │           │ 4. unir tramos             │
│          │           │ 5. clasificar cada tramo   │
│  tira    │◀──────────│ 6. contar la historia      │──▶ Claude (Messages API)
│  de ADN  │   JSON    │ 7. guardar en caché        │
└──────────┘           └────────────────────────────┘
```

1. **Extraer el ID.** La API de BMAT quiere el ID de 11 caracteres, no la URL.
2. **Descargar el audio una sola vez** con `GET /v1/youtube/{id}` y guardarlo en `.cache/`. Pasar `youtube_id` a cada llamada de `/v1/match` obligaría al servidor a descargar el vídeo en cada ventana (~20 s cada vez).
3. **Escanear.** `/v1/match` solo analiza 60 s por llamada, así que se sube el mp3 con `preset=hendu` y `start` avanzando por la canción; como mucho 4 llamadas en paralelo. En las pruebas, cada ventana devolvió el tramo del segundo 10 al 50, así que con pasos de 60 s quedan 20 s sin cubrir entre ventana y ventana: hay que solaparlas (paso de 40 s). Una canción de 4 minutos son unas 6 llamadas de 3–5 s.
4. **Unir tramos.** Los tramos de ventanas contiguas que son la misma obra (mismo ISWC, o mismo título y artista si no hay ISWC) se funden en uno.
5. **Clasificar** cada tramo y sacar la herencia de los créditos, con las reglas de abajo.
6. **Contar la historia.** Claude recibe el título del vídeo, los tramos ya clasificados y los autores, y hace dos cosas: deduce de qué obra anterior vienen los autores "invitados" y redacta la explicación. Qué obra suena en cada tramo no lo decide Claude: eso viene de BMAT.
7. **Caché** por ID de vídeo: la misma entrada siempre da la misma salida, y así la demo no depende de la red.

## Reglas de clasificación

La API no dice "esto es una versión" ni "esto es un sample"; lo deducimos de lo que devuelve.

**Línea de tiempo** (de los tramos):

| Tipo | Cómo se detecta | Estado |
|---|---|---|
| **Obra principal** | La obra que ocupa más segundos de la canción. | Comprobado |
| **Versión** | La obra principal tiene un `top_recording` de un artista distinto al del vídeo. | Comprobado (ejemplo de la guía) |
| **Popurrí / mashup** | Tres o más obras y ninguna pasa de la mitad de la duración. | Sin comprobar |
| **Sin identificar** | Segundos donde `matches` viene vacío. Se pintan en gris: no es un error. | — |

**Herencia** (de los créditos):

| Tipo | Cómo se detecta | Estado |
|---|---|---|
| **Sample o interpolación** | Entre los `writers` de la obra hay autores que no son el artista ni su equipo habitual. Claude propone de qué obra anterior vienen. | Visto en una canción (*Ice Ice Baby*) |

Un sample **no** aparece como tramo de otra obra: `hendu` reconoce *Ice Ice Baby* entera como *Ice Ice Baby*. Por eso la herencia sale de los autores y no de la línea de tiempo.

## Lo que devuelve el backend

```json
{
  "video": {"id": "rog8ou-ZepE", "title": "Vanilla Ice - Ice Ice Baby", "duration": 237},
  "kind": "original",
  "segments": [
    {
      "start": 10, "end": 230,
      "type": "principal",
      "work": {"title": "Ice Ice Baby", "artist": "Vanilla Ice", "iswc": "T9002450795",
               "writers": ["Mario Johnson", "Winkle Van", "Brian May", "David Jones",
                           "Frederick Mercury", "John Deacon", "Roger Taylor", "A Brown"]},
      "confidence": 119
    }
  ],
  "heritage": [
    {
      "writers": ["Brian May", "David Jones", "Frederick Mercury", "John Deacon", "Roger Taylor"],
      "probable_source": {"title": "Under Pressure", "artist": "Queen & David Bowie"},
      "source": "deducido por Claude"
    }
  ],
  "story": "Texto de Claude."
}
```

`segments` son datos de BMAT. `heritage.probable_source` es una deducción de Claude y la web lo tiene que mostrar como tal.

## Piezas

| Pieza | Qué hace |
|---|---|
| `adn/bmat.py` | Cliente de la API: token, reintentos (solo 429/502/503/504), límite de 4 llamadas simultáneas. |
| `adn/scan.py` | Del enlace al ADN: descarga, escaneo por ventanas y eventos de progreso. |
| `adn/dna.py` | Une tramos y aplica las reglas de las tablas de arriba. Funciones puras: se prueban sin red. |
| `adn/story.py` | Llamada a Claude: herencia y texto. Si falla, la web funciona igual con solo la línea de tiempo. |
| `adn/server.py` | FastAPI: `GET /api/analyze?url=…` (un evento JSON por línea) y los ficheros de `web/`. |
| `adn/__main__.py` | El mismo análisis en la terminal: `python -m adn <enlace>`. |
| `web/index.html` | HTML + JS sin build: campo para el enlace, tira de colores, obras y texto de Claude. |

## La visualización

Una tira horizontal que representa la canción de principio a fin. Cada tramo lleva el color de su obra; los huecos sin identificar van en gris. Al pasar por encima de un tramo: obra, autores, de qué segundos del original sale y la confianza. Debajo, la leyenda con las obras, la capa de herencia (los autores agrupados por la obra de la que vienen) y el texto de Claude. Hacer clic en un tramo reproduce el vídeo desde ese segundo.

## Límites de la API que condicionan el diseño

- 60 s analizados por llamada; subidas de 20 MB como máximo (un mp3 de más de ~15 min no cabe: habrá que trocearlo o usar `youtube_id`).
- `hendu` necesita unos 30 s de audio para reconocer algo, y no separa un sample de la canción que lo usa.
- El servidor dio `502` intermitentes durante las pruebas: los reintentos y la caché no son opcionales.
- Capacidad compartida entre todos los equipos: ~4 llamadas simultáneas por equipo, 120 peticiones por minuto.
- La confianza no es comparable entre `hendu` y `attune`, y no hay un umbral universal.
- `/v1/embeddings` devolvía `502 matcher_rejected` el 11 de diciembre. Este diseño no lo usa.

## Qué falta respecto a este diseño

- El JSON real usa otros nombres que el ejemplo de arriba (la herencia va en `story.origins`, por obra). El ejemplo cuenta la forma, no el contrato exacto.
- La visualización es una barra plana; la tira "de ADN", el reproductor incrustado y la capa de herencia como bloque propio están por hacer.
- Vídeos de más de ~10 minutos (mp3 de más de 20 MB): se analizan pasando `youtube_id` en cada ventana, que es mucho más lento. Solo se escanean los primeros 20 minutos.
- No hay tests automáticos.

# API del backend (para la GUI)

Servidor: `python -m adn.server` → `http://localhost:8000`. Todos los parámetros de vídeo aceptan una URL de YouTube (watch, youtu.be, shorts) o el ID de 11 caracteres. Un enlace no válido devuelve `422` con `{"detail": "..."}`.

## `GET /api/analyze?url=…` — ADN de un vídeo

Respuesta en streaming (`application/x-ndjson`): un objeto JSON por línea, en este orden.

| `event` | Campos | Cuándo |
|---|---|---|
| `start` | `video {id, title, channel}`, `cached` | Al empezar. Si `cached` es `true`, los siguientes llegan al instante. |
| `audio` | `duration`, `scanned`, `windows` | Audio descargado; se sabe cuántas ventanas hay. No llega si estaba en caché. |
| `window` | `start`, `done`, `total`, `matches[]` | Una por ventana analizada (progreso). |
| `dna` | `dna` (ver abajo) | Línea de tiempo lista. |
| `story` | `story` o `null` | Texto de Claude. `null` si Claude no está disponible o no hay obras. |
| `error` | `message`, `request_id` | BMAT ha fallado; `message` se puede enseñar tal cual. Es el último evento. |

`dna`:

```
video        {id, title, channel, duration}
kind         "original" | "version" | "popurri" | "mashup" | "desconocido"
main_work    id de la obra principal (o null)
identified_seconds, overlap_seconds, scanned_seconds, failed_windows
segments[]   {start, end, work, confidence, preset: "hendu"|"attune", weak: bool, closest {title, artist}}
works[]      {id, title, artist, iswc, writers[], seconds, by_video_artist,
              versions[] {title, artist, confidence}, versions_total,
              spotify_popularity, broadcast_plays}
```

- `segments` de obras distintas pueden solaparse en el tiempo (mashup). Lo que no cubre ningún tramo está sin identificar.
- `weak: true` = coincidencia de confianza baja; píntala apagada.
- Los análisis guardados antes de añadir `preset`/`weak`/`overlap_seconds` no traen esos campos: trátalos como opcionales.

`story`:

```
headline, text, model
origins      { <id de obra>: {relation, source_title, source_artist, inherited_writers[], explanation, certainty} }
relation     "original" | "version" | "sample_o_interpolacion" | "coincidencia_dudosa"
certainty    "alta" | "media" | "baja"
```

Todo `story` es deducción de Claude: enséñalo como tal.

## `GET /api/compare?a=…&b=…` — prueba de paternidad

Streaming igual que `analyze`: primero los eventos del vídeo A y luego los del B, cada uno con `"side": "a"` o `"b"`. El último evento:

```
event            "comparison"
verdict          "misma_obra" | "misma_obra_probable" | "comparten_autores" | "sin_parentesco"
label            texto corto del veredicto
score            0–1. Es 1 si comparten obra; si no, autores compartidos / autores totales. No es una probabilidad.
explanation      una o dos frases, sin Claude
shared_works[]   {id, title, artist}
shared_writers[], writers_only_a[], writers_only_b[]
a, b             resumen de cada canción (mismo formato que `songs` de /api/library)
```

`a` y `b` iguales devuelven `422`.

## `GET /api/library` — árbol genealógico

JSON normal (no streaming), calculado sobre todo lo que hay en `.cache/dna`.

```
songs[]           {id, title, channel, kind, duration, writers[], works[] {id, title, artist, seconds, by_video_artist}}
links[]           {a, b, verdict, label, score, shared_works[], shared_writers[]}   (a y b son ids de songs)
shared_writers[]  {name, songs[]}   autores que aparecen en más de una canción, de más a menos
totals            {songs, links, writers}
```

Solo hay vínculo entre dos canciones si el veredicto no es `sin_parentesco`.

## Miniatura y reproductor

No pasan por el backend: `https://i.ytimg.com/vi/<id>/hqdefault.jpg` y `https://www.youtube.com/embed/<id>?start=<segundos>`.

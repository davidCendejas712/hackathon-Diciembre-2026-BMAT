# Experimentos de Fullfine

Dos experimentos con los embeddings de BMAT, cada uno con su presentación en esta carpeta. El código está en la raíz del repo.

Para abrir una presentación desde la raíz:

```sh
python presentacion.py            # identidad sonora de Flug
python presentacion.py techno     # Track ID para techno
python presentacion.py --lista    # todas
```

## Puesta en marcha (uv)

```sh
uv sync                                   # crea .venv con pyproject.toml/uv.lock
printf 'ANTHROPIC_API_KEY=sk-ant-...\nHACKATHON_TOKEN=hk_...\n' > .env   # .env está en .gitignore
uv run --env-file .env test_setup.py
```

Audio y embeddings se guardan en `data/`, que no está en git: las presentaciones con audio solo suenan en una copia que los haya generado.

## Identidad sonora de Flug

¿Cuánto se parecen entre sí lo que Flug pincha, lo que produce y lo que firma en su sello, Existentia?

Presentación: [`flug_identidad.html`](flug_identidad.html).

```sh
uv run digin_catalog.py tracks 69ba1ba11eb72498ac054ccd data/flug_tracks       # su discografía (DigIN + previews de Deezer)
uv run digin_catalog.py tracklists 69ba1ba11eb72498ac054ccd data/flug_played   # lo que pincha en sus sets
uv run --env-file .env embed_catalog.py data/flug_tracks/catalog.json hendu    # embeddings BMAT
uv run --env-file .env embed_catalog.py data/flug_played/catalog.json hendu
uv run identity.py                                                             # tablas y data/flug_identity.html
uv run slides.py                                                               # fullfine/flug_identidad.html
```

- `digin_catalog.py`: catálogos de un artista desde la API pública de DigIN. DigIN no guarda audio: baja la preview de 30 s de Deezer (por link o ISRC) o, si no hay, la de Apple.
- `embed_catalog.py`: embeddings de BMAT de cada tema, por ventanas de 60 s; reanudable.
- `identity.py`: similitud coseno media entre los temas de cada grupo (set, EP, artista, sello), sin contar un tema con sus propios remixes, y su percentil frente a grupos al azar.
- `slides.py` + `slides_template.html`: la presentación; todas las cifras salen de `identity.py`.

## Track ID para techno (`techno_id.py`)

Presentación: [`techno_id_slides.html`](techno_id_slides.html), generada con `uv run --env-file .env python techno_slides.py` (plantilla `techno_slides_template.html`; las cifras salen de `data/<id>/result.json`, `<id>.apple.csv` y `<id>.external.csv`). La versión anterior, a mano: [`techno_id_presentacion.html`](techno_id_presentacion.html). Informe de ejemplo en [`GJkuTx1DQzg.html`](GJkuTx1DQzg.html).

Identifica los temas de un DJ set de techno de YouTube.

```sh
uv run --env-file .env techno_id.py GJkuTx1DQzg   # Amelie Lens @ Atomium (Cercle)
```

Por qué así: `/v1/match` no reconoce techno (probado con un set de vinilo old school y con el de
Amelie Lens: 0 aciertos, y tampoco reconoce los originales sin mezclar). Pero los **embeddings**
salen del audio, no del índice: con un catálogo propio, cada trozo del set encuentra su tema original
(6/6 en la prueba con 12 temas).

Cómo funciona:
1. Lee el tracklist de la descripción del vídeo (`mm:ss Artista - Título`).
2. Busca y descarga con yt-dlp el set y cada tema (la API rechaza audios de más de 100 MB).
3. Pide embeddings `attune` (huella fina, 0,5 s) y `hendu` (obra, 10 s) de trozos de 60 s del set y de cada tema.
4. Por cada casilla de 30 s del set, el tema con mayor similitud (attune primero, hendu si no llega al umbral; si ninguno, "ID").
5. Compara con el tracklist real y escribe `fullfine/<id>.html` (línea de tiempo y % de acierto) y `data/<id>/result.json`.

Comparar con otro tracklist (CSV `Start,End,Artist,Title`) sin volver a llamar a la API:

```sh
uv run --env-file .env techno_id.py GJkuTx1DQzg --render-only --compare fullfine/GJkuTx1DQzg.external.csv
```

Puntuar contra una referencia exacta: si el set está publicado como "DJ Mix" en Apple Music, la duración de
cada pista da el punto exacto de cada corte. `apple_ref.py` localiza las previews en el audio del set para pasar
esos tiempos al vídeo y escribe `fullfine/<id>.apple.csv`; con `--reference`, el informe puntúa segundo a segundo
nuestra herramienta, la descripción de YouTube y el CSV externo contra él (±30 s en cada corte, donde suenan dos temas):

```sh
uv run python apple_ref.py https://music.apple.com/es/album/cercle-amelie-lens-at-atomium-in-brussels-belgium-dj-mix/1558006349 GJkuTx1DQzg
uv run --env-file .env techno_id.py GJkuTx1DQzg --render-only --compare fullfine/GJkuTx1DQzg.external.csv --reference fullfine/GJkuTx1DQzg.apple.csv
```

Necesita `yt-dlp` y `ffmpeg`. Audio y embeddings se cachean en `data/` (ignorado por git).

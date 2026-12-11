# Hackathon Diciembre 2026 · BMAT

Hackathon UPF-BMAT Chair on AI & Music (11 dic 2026). Guía oficial: https://hackathon-api.bmat.me/guide
Documentación de la API para agentes: https://hackathon-api.bmat.me/llms.txt

## Puesta en marcha

```powershell
git clone https://github.com/davidCendejas712/hackathon-Diciembre-2026-BMAT.git
cd hackathon-Diciembre-2026-BMAT
pip install -r requirements.txt
```

Pide las claves a la organización y ponlas como variables de entorno (**nunca las subas al repo**):

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."   # Claude
$env:HACKATHON_TOKEN   = "hk_..."       # BMAT Music API
```

macOS/Linux: `export ANTHROPIC_API_KEY=...` y `export HACKATHON_TOKEN=...`

Comprueba que funcionan:

```powershell
python test_setup.py
```

### Con uv (alternativa)

```sh
uv sync                                   # crea .venv con pyproject.toml/uv.lock
printf 'ANTHROPIC_API_KEY=sk-ant-...\nHACKATHON_TOKEN=hk_...\n' > .env   # pon tus claves; .env está en .gitignore
uv run --env-file .env test_setup.py
uv run --env-file .env match_youtube.py 1oyOVUyNisQ
```

## Scripts

- `test_setup.py`: prueba la clave de Claude y el token de BMAT.
- `match_youtube.py <youtube_id> [hendu|attune] [start]`: identifica la canción de un vídeo.
  Ejemplo: `python match_youtube.py 1oyOVUyNisQ`
- `techno_id.py <youtube_id>`: tracklist de un DJ set de techno con embeddings (ver abajo).

## Track ID para techno (`techno_id.py`)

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

Necesita `yt-dlp` y `ffmpeg`. Audio y embeddings se cachean en `data/` (ignorado por git).

## Claude Code con la clave del equipo

```powershell
npm install -g @anthropic-ai/claude-code@latest
$env:ANTHROPIC_API_KEY = "sk-ant-..."
claude --model claude-fable-5-2
```

Usa `/status` para confirmar que usa la API key. El equipo tiene ~20 € de crédito: Fable es el modelo más caro, cambia a Sonnet con `/model` para tareas sencillas.

## Notas de la API de BMAT

- Base URL: `https://hackathon-api.bmat.me`. Cabecera: `Authorization: Bearer $HACKATHON_TOKEN`.
- `POST /v1/match`: `file` **o** `youtube_id` (ID de 11 caracteres, no URL), `preset`, `start`, `other_matches`.
- `POST /v1/embeddings`: mismos campos + `format` (`json` | `embed`).
- `GET /v1/youtube/{id}`: descarga el audio en mp3.
- Presets: `hendu` (obra: covers, directos; ≥30 s) y `attune` (grabación exacta; 10–15 s). Las confianzas no son comparables entre presets.
- Analiza 60 s por llamada; para pistas largas usa `start=60, 120, ...`.
- Máx. ~4 peticiones simultáneas por equipo (servidor compartido). Reintenta solo 429/502/503/504.
- `matches` vacío = no está en el índice (no es un error).

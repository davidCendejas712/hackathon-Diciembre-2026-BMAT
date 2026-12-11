# ADNSong · el ADN de una canción (Hackathon BMAT, diciembre 2026)

Pegas un enlace de YouTube y la canción se despliega como una tira de ADN: de qué otras obras está hecha, en qué segundos, y quién las escribió.

- **[La idea](docs/idea.md)**: qué se ve, qué hemos comprobado con la API y qué queda por validar.
- **[Arquitectura](docs/arquitectura.md)**: flujo, reglas de clasificación, piezas y límites de la API.
- **[API del backend](docs/api.md)**: lo que devuelve cada endpoint, para quien toque la web.

**Estado:** prototipo básico. Escanea el vídeo con BMAT, pinta la línea de tiempo y Claude explica el origen.

```powershell
python -m adn.server      # web en http://localhost:8000
python -m adn <enlace>                    # lo mismo en la terminal
python -m adn compare <enlace> <enlace>   # prueba de paternidad: ¿misma obra?, ¿comparten autores?
python -m adn library                     # árbol genealógico de todo lo analizado
```

Necesita `HACKATHON_TOKEN` (y `ANTHROPIC_API_KEY` para la explicación; sin ella funciona igual, sin texto). Los análisis se guardan en `.cache/`, así que un vídeo ya analizado carga al instante.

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

## Scripts

- `test_setup.py`: prueba la clave de Claude y el token de BMAT.
- `match_youtube.py <youtube_id> [hendu|attune] [start]`: identifica la canción de un vídeo.
  Ejemplo: `python match_youtube.py 1oyOVUyNisQ`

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

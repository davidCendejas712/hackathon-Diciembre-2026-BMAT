# ADNSong · el ADN de una canción (Hackathon BMAT, diciembre 2026)

Pegas un enlace de YouTube y la canción se despliega como una tira de ADN: de qué otras obras está hecha, en qué segundos y quién las escribió.

Hackathon UPF-BMAT Chair on AI & Music (11 dic 2026) · [Guía oficial](https://hackathon-api.bmat.me/guide) · [API para agentes](https://hackathon-api.bmat.me/llms.txt)

## Qué hace

La web tiene tres pestañas:

- **Analizar canción**: línea de tiempo con cada obra detectada, sus autores y la historia de su origen.
- **Prueba de paternidad**: compara dos vídeos. ¿Es la misma obra? ¿Comparten autores?
- **Árbol genealógico**: relaciona todo lo analizado hasta ahora.

**BMAT** detecta qué obras suenan y en qué segundos. **Claude** deduce, a partir de los créditos, si cada obra es una versión, un sample o una coincidencia dudosa. Sin Claude la web funciona, pero sin la historia. Es lo que destapa los samples, porque BMAT no los da como tramo aparte.

## Puesta en marcha

```powershell
pip install -r requirements.txt
$env:HACKATHON_TOKEN   = "hk_..."       # BMAT (obligatorio)
$env:ANTHROPIC_API_KEY = "sk-ant-..."   # Claude (opcional)
python test_setup.py                    # comprueba las dos claves
```

Pide las claves a la organización y **nunca las subas al repo**. En macOS/Linux, usa `export` en lugar de `$env:`.

```powershell
python -m adn.server                      # web en http://localhost:8000
python -m adn <enlace>                    # análisis en la terminal
python -m adn compare <enlace> <enlace>   # prueba de paternidad
python -m adn library                     # árbol genealógico
```

Los análisis se guardan en `.cache/`, así que un vídeo ya analizado carga al instante y no gasta crédito. El modelo por defecto es `claude-opus-5-5`; para ahorrar, cámbialo con `$env:CLAUDE_MODEL = "claude-sonnet-5-5"`.

## Cómo leer los números

- **Reconocido el X %**: parte del vídeo en la que BMAT identificó alguna obra. Es cobertura, no fiabilidad.
- **Confianza** de un tramo: valor que devuelve BMAT. No se puede comparar entre los presets `hendu` y `attune`.
- **Parentesco X %**: 100 % si las dos canciones comparten obra. Si no, es la proporción de autores compartidos (índice de Jaccard), no una probabilidad.
- **Certeza alta/media/baja**: la decide Claude. Es una deducción, no un dato de BMAT.

## Documentación

- [La idea](docs/idea.md): qué hemos comprobado con la API y qué falta validar.
- [Arquitectura](docs/arquitectura.md): flujo, reglas de clasificación y límites de la API de BMAT.
- [API del backend](docs/api.md): lo que devuelve cada endpoint.

## Claude Code con la clave del equipo

```powershell
npm install -g @anthropic-ai/claude-code@latest
claude --model claude-sonnet-5-5
```

Usa `/status` para confirmar que usa la API key. El equipo tiene unos 20 € de crédito. Reserva Fable (`/model claude-fable-5-2`), el modelo más caro, para las tareas difíciles.

# ADNSong · el ADN de una canción

Pegas un enlace de YouTube y la canción se despliega como una tira de ADN: de qué otras obras está hecha, en qué segundos y quién las escribió.

Lo hicimos en el hackathon de la UPF-BMAT Chair on AI & Music, el 11 de diciembre de 2026, con la [API musical de BMAT](https://hackathon-api.bmat.me/guide).

## Qué hace

La web tiene tres pestañas:

- **Analizar canción**: línea de tiempo con cada obra detectada, sus autores y la historia de su origen.
- **Prueba de paternidad**: compara dos vídeos. ¿Es la misma obra? ¿Comparten autores?
- **Árbol genealógico**: relaciona todo lo analizado hasta ahora.

**BMAT** detecta qué obras suenan y en qué segundos. **Claude** deduce, a partir de los créditos, si cada obra es una versión, un sample o una coincidencia dudosa. Sin Claude la web funciona, pero sin la historia. Es lo que destapa los samples, porque BMAT no los da como tramo aparte.

## Cómo leer los números

- **Reconocido el X %**: parte del vídeo en la que BMAT identificó alguna obra. Es cobertura, no fiabilidad.
- **Confianza** de un tramo: valor que devuelve BMAT. No se puede comparar entre los presets `hendu` y `attune`.
- **Parentesco X %**: 100 % si las dos canciones comparten obra. Si no, es la proporción de autores compartidos (índice de Jaccard), no una probabilidad.
- **Certeza alta/media/baja**: la decide Claude. Es una deducción, no un dato de BMAT.

## Documentación

- [La idea](docs/idea.md): qué hemos comprobado con la API y qué falta validar.
- [Arquitectura](docs/arquitectura.md): flujo, reglas de clasificación y límites de la API de BMAT.
- [API del backend](docs/api.md): lo que devuelve cada endpoint.
- [Experimentos de Fullfine](fullfine/README.md): Track ID para techno e identidad sonora de Flug. Para abrir sus presentaciones: `python presentacion.py flug` y `python presentacion.py techno`.

## Claude Code con la clave del equipo

```powershell
npm install -g @anthropic-ai/claude-code@latest
claude --model claude-sonnet-5-5
```

Usa `/status` para confirmar que usa la API key. El equipo tiene unos 20 € de crédito. Reserva Fable (`/model claude-fable-5-2`), el modelo más caro, para las tareas difíciles.

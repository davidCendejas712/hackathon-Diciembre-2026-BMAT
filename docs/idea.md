# La idea: el ADN de una canción

Pegas un enlace de YouTube y la canción se despliega como una tira de ADN: de qué otras obras está hecha, en qué segundos, y quién las escribió.

Shazam te dice qué grabación suena. Aquí la pregunta es otra: **¿de dónde viene esta canción?**

## Qué se ve

Dos capas sobre la misma canción:

1. **Línea de tiempo.** La canción de principio a fin, con cada tramo pintado del color de la obra que suena. Una versión se ve como un solo color que apunta a otro artista; un popurrí o una sesión de DJ, como una tira de muchos colores.
2. **Herencia.** Los autores acreditados de cada obra. Cuando en los créditos aparece gente ajena al artista, suele haber un sample o una interpolación detrás: es la huella de la canción de la que se tomó algo.

Encima de eso, Claude cuenta la historia en dos o tres frases: qué obra es, de dónde sale cada pieza y a quién pertenece.

## Por qué esta API

`hendu`, el modelo por defecto de BMAT, reconoce la **obra** y no la grabación: acierta con versiones, directos y remixes, y dice en qué segundos del audio aparece. Cada coincidencia trae además los autores y el código ISWC de la composición. Con eso se puede reconstruir el origen de una canción sin tener ningún dataset propio: el índice de BMAT es el dataset y YouTube es la entrada.

## Qué hemos comprobado (11 dic)

| | Resultado |
|---|---|
| ✅ | `/v1/match` identifica una canción desde un `youtube_id` o un fichero y devuelve los tramos con sus segundos. |
| ✅ | Una versión apunta al original: en el ejemplo de la guía, un vídeo de Casadilego devuelve *Yesterday* de The Beatles como grabación principal. |
| ⚠️ | **Los samples no salen como tramo aparte.** *Ice Ice Baby*, *Stronger* y *Gangsta's Paradise* se reconocen enteras como ellas mismas; la canción sampleada no aparece en la línea de tiempo. |
| ✅ | **Pero el sample sí está en los créditos.** Los autores de *Ice Ice Baby* incluyen a Brian May, Freddie Mercury, John Deacon, Roger Taylor y David Jones (Bowie). De ahí sale la capa de herencia. |
| ✅ | **Claude acierta el origen a partir de los créditos.** Con solo los datos de BMAT dedujo que *Ice Ice Baby* viene de *Under Pressure* (un caso; es una canción muy conocida). |
| ⚠️ | En *Stan*, algunos tramos se atribuyen a otras canciones construidas sobre la misma base (*Dear Stan* de Cam'ron). El prototipo lo mostrará tal cual; a Claude se le pide marcarlo como coincidencia dudosa, pero ese caso no se ha pasado aún por el prototipo. |
| ⏳ | Sin comprobar: popurrís y sesiones, donde esperamos varios tramos de obras distintas. La prueba se cortó antes de llegar a ellos. |
| ❌ | `/v1/embeddings` devuelve `502 matcher_rejected`. La idea no lo necesita. |

La capa de herencia solo se ha visto funcionar de principio a fin con una canción. Antes de fiarnos conviene repetirlo con cuatro o cinco más, y menos famosas.

## Preguntas abiertas

- **De los autores a la obra original.** La API da los nombres de los autores, no "esto viene de *Under Pressure*". El plan es que Claude lo deduzca de los créditos y que lo marquemos como deducción, no como dato de BMAT. Falta ver cuánto acierta.
- **Popurrís y sesiones de DJ.** Es el caso que debería lucir más en la línea de tiempo y aún no lo hemos visto funcionar.
- **Canciones poco conocidas.** Si la obra no está en el índice, `matches` viene vacío y no hay nada que pintar.

## Demo que queremos enseñar

1. Una versión famosa que casi nadie sabe que es una versión → un color, flecha al original.
2. Una canción con sample → la capa de herencia destapa a los autores "invitados".
3. Un popurrí o un mashup → la tira completa de colores.

## Plan B

Si la capa de herencia no convence, la línea de tiempo sola ya da un producto: **setlist automático** de conciertos, popurrís y sesiones de DJ a partir de un vídeo. Usa el mismo backend.

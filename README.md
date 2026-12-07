# RT en tu Kindle

Noticias de **política, ciencia, Latinoamérica, internacional y economía**.
Se excluyen rutas de deportes, virales y curiosidades. El filtro usa secciones,
categorías y palabras del título; es orientativo y no es una valoración editorial.

## Enlaces para QuickRSS

Solo texto, como antes:

```
https://raw.githubusercontent.com/AndVlz/rt-kindle-rss/main/rt.xml
```

Texto y **una foto editorial reducida por noticia**:

```
https://raw.githubusercontent.com/AndVlz/rt-kindle-rss/main/rt_imagenes.xml
```

También hay fuentes independientes por tema en `feeds/politica.xml`,
`feeds/ciencia.xml`, `feeds/latinoamerica.xml`, `feeds/internacional.xml` y
`feeds/economia.xml`, bajo la misma dirección base. Una nota puede pertenecer
a varios temas; suscribirse a todas estas fuentes puede duplicar artículos.
Los nuevos enlaces aparecen tras la primera ejecución programada o manual
del generador actualizado; un push solo ejecuta las pruebas.

## Ajustes recomendados para el Paperwhite 12 Signature

- **Full-text extraction: Off** para estas fuentes, que ya contienen el texto.
  Es un ajuste global: afecta también a otros feeds que necesiten FiveFilters.
- **Items per feed: 100**. Es un máximo de lectura, no una petición de noticias
  anteriores al editor.
- Para la primera prueba con fotos: **Thumbnail images: Off** y **Article images: On**.
  Primero comprobar unas pocas notas, después activar miniaturas si se desea.
- Sustituir la fuente de texto por la de imágenes y pulsar **Fetch Articles**.
  El Kindle requiere Wi-Fi para recibir novedades; después se leen sin conexión.

## Imágenes sin banners ni publicidad de la página

Solo se toma la foto principal declarada en `og:image` o `twitter:image`.
No se rastrean etiquetas de imágenes del cuerpo, barras laterales, iframes,
anuncios, botones sociales, píxeles de seguimiento ni videos. Si no se identifica
foto editorial, la nota queda sin imagen. No es posible detectar automáticamente
publicidad que el editor haya incorporado dentro de la propia foto principal.

La conversión se hace en GitHub: JPEG real, escala de grises, sin animación,
sin metadatos, sin JPEG progresivo, máximo **600 × 800 píxeles** y **100 KiB**.
El Kindle descarga únicamente estas copias desde `images/*.jpg`, nunca los
originales del CDN. Se rechazan respuestas HTML, archivos corruptos, originales
de más de 5 MiB o de más de 12 megapíxeles. Un fallo de foto conserva el texto.

Esto evita exponer a QuickRSS a formatos y extensiones problemáticos de esas
imágenes y reduce la carga. **No demuestra que el cierre de una instalación
concreta esté reparado.** Para confirmarlo hace falta probar en el Kindle; si
persiste, revisar su `crash.log` y la versión exacta del plugin. Imágenes inválidas
de otras fuentes que ya estén en la caché pueden seguir causando problemas.

## Más noticias que las diez de all.rss

Cada 15 minutos el generador combina el RSS principal con enlaces de fuentes
que RT publique en su índice RSS, portadas de las secciones encontradas y
sitemaps recientes declarados en `robots.txt`. No inventa direcciones de
canales ni páginas de archivo. Deduplica noticias entre dominios y fuentes.
Los accesos fallidos quedan en `rss_status.json`, sin borrar la colección previa.

Se conservan siete días. Cada ejecución procesa hasta 150 artículos que
necesitan extracción; las notas pendientes quedan en `discovery_queue.json`
para retomarlas aunque desaparezcan del RSS original. Las fuentes disponibles,
sus límites y posibles bloqueos determinan la cobertura: **no se garantiza todo
el archivo histórico de RT ni todas las publicaciones del sitio**.

Cada RSS tiene como máximo 100 entradas para limitar el tamaño que KOReader
debe cargar. La colección completa se mantiene en `article_archive.json` y se
publica por días en `archivo/YYYY-MM-DD-1.xml`, `-2.xml`, etc.; `archivo/index.json`
enumera esos lotes. Así se pueden añadir días anteriores como otra fuente sin
cargar miles de notas en un único XML.

`rss_status.json` informa entradas del RSS original, enlaces descubiertos,
notas filtradas, notas conservadas, cola pendiente, fotos preparadas y fallos.
Un máximo de 8 sitemaps, 20 feeds y 6 portadas de sección por consulta impide
recorrer indiscriminadamente el archivo histórico del editor.

## Ejecución

En GitHub: **Actions → Actualizar RSS de RT → Run workflow**. También se ejecuta
en los minutos 7, 22, 37 y 52. GitHub puede retrasar las ejecuciones programadas.
Los cambios de código solo ejecutan pruebas; no necesitan consultar RT para validarse.

```sh
python -m pip install -r requirements.txt
python -m unittest -v
python actualizar_rss.py
```

`config.json` contiene preferencias y límites. `FEED_URL` permite cambiar el
RSS inicial y `RETENTION_DAYS` sustituye los siete días configurados. Las
secciones y descubrimiento de este proyecto están adaptados específicamente a RT.

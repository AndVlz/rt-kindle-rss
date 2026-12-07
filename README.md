# Tinta RSS para Kindle

## Tinta: programa para varios medios e idiomas

El panel se publica en `https://andvlz.github.io/tinta-kindle-rss/` cuando GitHub
Pages está habilitado. Tiene un formulario para agregar RSS/Atom o páginas
que anuncien un RSS, prioridades temáticas, palabras clave, exclusiones,
idioma de referencia, cantidad de artículos, antigüedad y fotos por medio.
No traduce: conserva el texto del editor y etiqueta el idioma original.
Tampoco descarga, convierte ni transcribe videos.

Enlaces cortos del panel:

```
https://andvlz.github.io/tinta-kindle-rss/rt.xml
https://andvlz.github.io/tinta-kindle-rss/todos.xml
```

Cada nuevo medio obtiene `IDENTIFICADOR.xml`; el identificador no cambia al
editar sus parámetros. El panel incluye botones para copiar y un archivo
`feeds.opml` con todos los medios activos y el combinado. Suscribirse al
combinado y a los individuales a la vez puede duplicar notas en QuickRSS.

### Publicar el panel una sola vez

En **Settings → Pages → Build and deployment → Source**, seleccionar
**GitHub Actions**. Ejecutar **Actions → Tinta RSS · Medios → Run workflow**.
El workflow también genera los archivos sin Pages: quedan en `public/`.
`public/Tinta-RSS.html` es una versión descargable del programa que se puede
abrir directamente en el navegador; no necesita instalar Python para configurar.

### Agregar y guardar medios

1. Abrir el panel, pulsar **Agregar medio**, introducir nombre y dirección RSS
   o página, y ajustar sus parámetros. Guardar crea un borrador en ese navegador.
2. **Conectar GitHub** acepta un token limitado a **este repositorio** con
   **Contents: Read and write**. Se mantiene únicamente en memoria de la pestaña;
   nunca se incluye en el archivo exportado, localStorage ni el repositorio.
   No enviar ese token por chat. Las peticiones autenticadas van solo a
   `https://api.github.com/repos/AndVlz/tinta-kindle-rss/`.
3. **Publicar cambios** guarda `sources.json` y activa la generación. El botón
   **Generar ahora** necesita además **Actions: Read and write**; también se puede
   iniciar la ejecución desde GitHub sin otorgar ese permiso al panel.
4. Copiar el enlace individual o el de **Todos** a QuickRSS, o descargar OPML.

Como alternativa al token, **Exportar configuración** descarga `sources.json`
para reemplazarlo manualmente en GitHub. El repositorio es público: usar
direcciones RSS públicas, sin contraseñas ni claves privadas en las URLs.
Importar una configuración crea un borrador y nunca la publica automáticamente.

### Relevancia, cantidad e idiomas

- Los temas reciben pesos de 0 a 5. **Conservar todo** permite ordenar por
  relevancia; **Solo coincidencias** filtra los artículos que no coincidan.
  Un peso cero no excluye por sí solo. Se puede excluir deportes explícitamente.
- Incluir/excluir expresiones y palabras preferidas funciona con Unicode.
  Las reglas iniciales incluyen términos de varios idiomas; las palabras
  personalizadas permiten ampliar temas en cualquier idioma. No es clasificación
  editorial con IA y puede haber coincidencias imperfectas.
- El idioma elegido completa metadatos ausentes; nunca traduce ni convierte
  artículos de otros idiomas. El combinado puede mezclar idiomas originales.
- Se admiten de 1 a 500 artículos y 1 a 30 días por fuente. QuickRSS puede
  aplicar su propio límite; un feed mayor no crea noticias que el editor ya retiró.
- Las fotos conservan la preparación JPEG pequeña y editorial del proyecto.
  Las imágenes se validan antes de publicarse y no se incorporan anuncios laterales.

`hub_rss.py` genera los feeds y el panel; `sources.json` controla esta parte.
RT se importa de `article_archive.json`, por lo que sus enlaces originales y
su recolector siguen funcionando sin cambios. No se agregan medios externos
automáticamente: se añaden desde el formulario.

Las actualizaciones multifuente se programan cada 15 minutos y después de una
ejecución correcta del recolector de RT. Los cambios del programa compilan con
la colección guardada; publicar `sources.json` sí consulta las fuentes activadas.
Un medio que falle conserva sus notas anteriores y muestra avisos en Actividad.

Pruebas del panel: `node --test test_panel.cjs`.

---

Noticias de **política, ciencia, Latinoamérica, internacional y economía**.
Se excluyen rutas de deportes, virales y curiosidades. El filtro usa secciones,
categorías y palabras del título; es orientativo y no es una valoración editorial.

## Enlaces para QuickRSS

Solo texto, como antes:

```
https://raw.githubusercontent.com/AndVlz/tinta-kindle-rss/main/rt.xml
```

Texto y **una foto editorial reducida por noticia**:

```
https://raw.githubusercontent.com/AndVlz/tinta-kindle-rss/main/rt_imagenes.xml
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

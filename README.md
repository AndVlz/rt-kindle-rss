# Tinta Kindle RSS

Reúne artículos completos de distintos medios para leerlos en KOReader con QuickRSS. Conserva el idioma original y permite configurar temas, palabras preferidas, antigüedad, cantidad y foto principal por medio.

[Abrir Tinta](https://andvlz.github.io/tinta-kindle-rss/)

## Agregar un medio

1. En **Mis medios**, pulsa **Agregar medio**.
2. Escribe un nombre y una dirección RSS/Atom. También puedes poner una portada que anuncie su RSS mediante un enlace estándar. Si no se reconoce, usa el RSS directo. Puedes añadir varias direcciones, una por línea.
3. El identificador determina su enlace estable: `f/identificador.xml`. El idioma automático conserva el original; puedes indicar `es`, `en`, `fr`, `pt-BR`, etc. Esta selección no traduce.
4. Elige hasta 500 artículos, entre 1 y 30 días de antigüedad y si deseas una foto principal.
5. Ajusta los temas (0–5), palabras preferidas (`palabra: 3`), inclusiones y exclusiones. **Priorizar** conserva otros asuntos; **Solo los temas elegidos** exige una coincidencia. **Relevancia** ordena por puntuación y **Recientes** por fecha.
6. Guarda el borrador y pulsa **Publicar cambios**. Un borrador local todavía no modifica los feeds.
7. Espera a que finalice la generación y copia su enlace desde **Enlaces para Kindle**. **Todos** reúne los medios activos y elimina artículos repetidos. Tiene su propia cantidad máxima y orden.

Para publicar desde el panel, conecta un token limitado a este repositorio con **Contents: Read and write**. **Generar ahora** necesita además **Actions: Read and write**. El token solo permanece en memoria durante la sesión: no se guarda en la configuración ni debe compartirse por chat. Como alternativa, exporta la configuración y reemplaza `sources.json` en GitHub.

El generador se ejecuta aproximadamente cada 15 minutos, al publicar la configuración o manualmente desde [Actions](https://github.com/AndVlz/tinta-kindle-rss/actions/workflows/medios.yml). GitHub puede retrasar las ejecuciones programadas. El panel muestra artículos guardados, publicados y errores de cada medio.

## RT y la colección existente

RT es un medio configurable como los demás. Puedes quitarlo y volver a agregar su RSS o portada; la URL selecciona automáticamente las reglas de extracción y descubrimiento ya comprobadas, sin una configuración ni un recolector separado. Conserva el cuerpo completo, la entradilla y el texto fuera de párrafos. Combina RSS, secciones y mapas recientes para superar las diez entradas del RSS original y mantiene una cola entre ejecuciones. La selección editorial conserva las reglas anteriores para política, ciencia, Latinoamérica, internacional y economía, excluyendo deportes y virales.

La colección, la cola pendiente y las fotos anteriores se migraron a la misma estructura que usa cualquier fuente. RT se conserva en la configuración actual para continuar leyendo; puedes decidir qué medios activar. Los videos no se transcriben ni descargan. Una página sin cuerpo extraíble se informa como error y no se reemplaza silenciosamente por el resumen del RSS.

## QuickRSS

- Agrega el enlace individual del panel o [Todos](https://andvlz.github.io/tinta-kindle-rss/todos.xml).
- Desactiva **Full text extraction**: Tinta ya entrega el texto extraído. Una segunda extracción puede recuperar la página original y sus elementos.
- Activa la descarga de imágenes en QuickRSS si deseas la foto preparada.
- Puedes importar `feeds.opml` para añadir los feeds individuales y Todos.

Solo se usa la foto editorial principal declarada por el medio, sin recorrer banners, anuncios ni píxeles. Se convierte a JPEG en gris, sin animación, metadatos ni formato progresivo, máximo 600 × 800 y 100 KiB. Una foto inválida no impide conservar el texto. Estas medidas reducen el consumo en Kindle; la comprobación final en el dispositivo sigue siendo necesaria.

Los antiguos archivos de la raíz (`rt.xml`, `rt_imagenes.xml`, feeds temáticos y salidas de pruebas) se retiraron. Usa los enlaces del panel. Cada XML individual se genera únicamente para un medio activo; no es un archivo especial mantenido a mano.

## Estructura y ejecución

- `sources.json`: medios y preferencias.
- `hub_rss.py`: motor común, caché, clasificación y publicación.
- `extractores.py`: descubrimiento y reglas por URL.
- `imagenes_seguras.py`: preparación de fotos.
- `web/`: código fuente del panel.
- `hub_data/`: colección y cola por identificador, más una sola copia persistente de las fotos. Se conserva aunque quites un medio; reutiliza su identificador para recuperar su colección vigente.
- `.github/workflows/medios.yml`: verificación, actualización y despliegue.

`public/` se genera durante la publicación y no se guarda en Git: contiene los feeds `f/`, `todos.xml`, el panel y las imágenes de los feeds activos. El HTML portátil se ofrece como artefacto de Actions. GitHub Pages debe usar **Source: GitHub Actions**.

```sh
python -m pip install -r requirements.txt
python -m unittest -v
node --test test_panel.cjs
python hub_rss.py
```

Para compilar sin consultar medios: `python hub_rss.py --cached-only`. Añade `--preview` para generar una vista previa que no publique cambios desde el panel.

El máximo configurado no garantiza esa cantidad: depende de las noticias disponibles, su antigüedad, las reglas elegidas y lo que permita extraer cada sitio. Los medios con muro de pago, páginas solo de video o protecciones de acceso pueden necesitar una regla específica o no ser compatibles.

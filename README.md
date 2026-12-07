# RT para Kindle / QuickRSS

Este repositorio descarga el RSS de RT en español, visita cada enlace y publica
el cuerpo de las notas en `rt.xml`. No se sustituye una extracción fallida por
un resumen. No se necesita Python en el Kindle ni mantener la computadora encendida.

## Configuración en QuickRSS

Agregar como fuente:

```
https://raw.githubusercontent.com/AndVlz/rt-kindle-rss/main/rt.xml
```

- Desactivar **Full-text extraction** si se usan únicamente feeds ya completos:
  el texto está incluido y no necesita pasar otra vez por FiveFilters.
  Esta opción afecta a todos los feeds de QuickRSS.
- Aumentar **Items per feed** desde el valor predeterminado de 20 al máximo
  que permita la versión instalada. QuickRSS aplica su propio límite aunque
  el archivo RSS contenga más entradas.
- Ejecutar **Fetch Articles** y abrir una nota nueva para comprobar su cuerpo.
  Las notas ya descargadas pueden seguir mostrando el contenido guardado.

## Actualización automática

GitHub Actions ejecuta el proceso cada 15 minutos (minutos 7, 22, 37 y 52), y al cambiar
el generador. También se puede iniciar desde **Actions → Actualizar RSS de RT
→ Run workflow**. Los horarios de Actions pueden retrasarse; GitHub puede
desactivar las tareas programadas de repositorios públicos tras 60 días sin actividad.

El generador prueba los feeds `https://actualidad-rt.com/feeds/all.rss` y
`https://actualidad.rt.com/feeds/all.rss`. Descarga **todas las entradas que
entregue el RSS**, sin el recorte anterior de 20 artículos. Conserva durante
siete días las notas completas que van desapareciendo del feed original.
Esto no recupera todo el archivo histórico de RT ni puede recuperar notas que
desaparezcan del feed entre dos ejecuciones. Las notas guardadas se reutilizan
sin volver a descargarlas; correcciones posteriores del editor pueden no reflejarse.

Si no se puede obtener ninguna nota completa, el proceso falla y conserva el
archivo anterior. Si algunas notas fallan, publica las restantes, muestra una
advertencia y registra las pendientes en `rss_status.json`; las vuelve a
intentar mientras sigan apareciendo en el RSS. `published_articles` cuenta las
notas conservadas; `complete_in_current_feed` cuenta las del feed actual.

Se publican párrafos, subtítulos y entradilla en texto limpio; no se descargan
videos ni se incluyen imágenes. El nombre “Completo” se refiere al cuerpo
textual extraído de la página, cuya extracción puede requerir ajustes si RT cambia su diseño.

## Desarrollo

```sh
python -m pip install -r requirements.txt
python -m unittest -v
python actualizar_rss.py
```

Variables opcionales: `FEED_URL` para elegir un RSS concreto y `RETENTION_DAYS`
para cambiar los siete días de conservación.

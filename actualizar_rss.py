"""Generar un RSS con el cuerpo de todas las notas disponibles en el feed de RT."""

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

import feedparser
import requests
import trafilatura
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from fuentes_rt import descubrir, temas

FEED_URLS = (
    "https://actualidad-rt.com/feeds/all.rss",
    "https://actualidad.rt.com/feeds/all.rss",
)
CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
GENERATOR = "rt-kindle-rss/2"
ET.register_namespace("content", CONTENT_NS)
LOG = logging.getLogger(__name__)


def crear_sesion():
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (compatible; RTKindleRSS/1.0)"})
    retry = Retry(total=2, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def descargar(session, url):
    response = session.get(url, timeout=(10, 30))
    response.raise_for_status()
    # requests defaults to Latin-1 for some HTML pages without a charset header.
    if not response.encoding or response.encoding.lower() == "iso-8859-1":
        response.encoding = response.apparent_encoding or "utf-8"
    return response


def leer_feed(session, urls):
    errors = []
    for url in urls:
        try:
            response = descargar(session, url)
            root = ET.fromstring(response.content)
            if root.tag != "rss" and root.tag != "{http://www.w3.org/2005/Atom}feed":
                raise ValueError("La respuesta no es un RSS/Atom (podría ser una portada o bloqueo)")
            feed = feedparser.parse(response.content)
            if not feed.entries:
                raise ValueError("El feed no contiene noticias")
            return feed.entries, response.url
        except (requests.RequestException, ValueError, ET.ParseError) as exc:
            errors.append(f"{url}: {exc}")
            LOG.warning("No se pudo leer %s: %s", url, exc)
    raise RuntimeError("No se pudo descargar un feed válido. " + "; ".join(errors))


def clave(url):
    """Los dos dominios de RT representan las mismas notas; ignorar parámetros."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in {"actualidad-rt.com", "actualidad.rt.com"}:
        host = "actualidad.rt.com"
    return urlunsplit(("https", host, parts.path.rstrip("/"), "", ""))


def alternativas(url, feed_url):
    parts = urlsplit(url)
    hosts = [urlsplit(feed_url).netloc, parts.netloc, "actualidad-rt.com", "actualidad.rt.com"]
    if parts.hostname not in {"actualidad-rt.com", "actualidad.rt.com"}:
        return [url]
    return list(dict.fromkeys(urlunsplit(("https", host, parts.path, parts.query, "")) for host in hosts))


def parrafos_html(text):
    return "\n".join(f"<p>{escape(p.strip())}</p>" for p in text.splitlines() if p.strip())


def extraer_articulo(html, url):
    """Priorizar el cuerpo de RT para no confundir entradilla y artículo."""
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one(".article__text, .article__body, [itemprop='articleBody']")
    if body is not None:
        for unwanted in body.select("script, style, iframe, aside, nav, form, .article__read-more, .read-more, .advertisement, .ads, [data-ad], .article__subscribe"):
            unwanted.decompose()
        # RT también publica texto suelto con <br>, fuera de etiquetas <p>.
        # Conservarlo incluso si hay párrafos dentro de un tuit incrustado.
        for br in body.find_all("br"):
            br.replace_with("\n")
        for block in body.find_all(["p", "div", "h2", "h3", "li", "blockquote"]):
            block.insert_before("\n")
            block.insert_after("\n")
        text = "\n".join(
            " ".join(line.split()) for line in body.get_text().splitlines() if line.strip()
        )
        if text.strip():
            lead = soup.select_one(".article__summary")
            lead_text = lead.get_text(" ", strip=True) if lead else ""
            if lead_text and lead_text not in text:
                text = lead_text + "\n" + text
            return parrafos_html(text)
    text = trafilatura.extract(
        html, url=url, include_comments=False, include_tables=False,
        include_links=False, favor_recall=True,
    )
    if not text or not text.strip():
        raise ValueError("No se encontró el cuerpo del artículo")
    return parrafos_html(text)


def descargar_articulo(session, url, feed_url, details=False):
    errors = []
    for candidate in alternativas(url, feed_url):
        try:
            response = descargar(session, candidate)
            content = extraer_articulo(response.text, response.url)
            if details:
                from imagenes_seguras import foto_editorial
                soup = BeautifulSoup(response.text, "html.parser")
                published = soup.select_one("meta[property='article:published_time']")
                title = soup.select_one("meta[property='og:title']")
                return content, {
                    "photo": foto_editorial(response.text, response.url),
                    "published": published.get("content", "") if published else "",
                    "title": title.get("content", "") if title else "",
                }
            return content
        except (requests.RequestException, ValueError) as exc:
            errors.append(str(exc))
    raise ValueError("; ".join(errors))


def fecha(value):
    try:
        result = parsedate_to_datetime(value)
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result
    except (TypeError, ValueError, OverflowError):
        return None


def leer_anteriores(path):
    if not path.exists():
        return {}
    root = ET.parse(path).getroot()
    # Invalidar la caché si cambia el extractor; así se corrigen notas antiguas.
    if root.findtext("./channel/generator") != GENERATOR:
        return {}
    articles = {}
    for item in root.findall("./channel/item"):
        # Solo reutilizar contenido marcado como completo por este generador.
        content = item.findtext(f"{{{CONTENT_NS}}}encoded")
        link = item.findtext("link")
        if content and link:
            articles[clave(link)] = {
                "title": item.findtext("title", ""), "link": link,
                "date": item.findtext("pubDate", ""), "content": content,
            }
    return articles


def generar_xml(articles, now, images=False, public_base="", title="RT en Español (Completo)"):
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    for tag, value in {
        "title": title, "link": "https://actualidad.rt.com",
        "description": "Cuerpos de noticias de RT, preparados para lectura en Kindle",
        "language": "es", "lastBuildDate": format_datetime(now), "generator": GENERATOR,
    }.items():
        ET.SubElement(channel, tag).text = value
    for article in articles:
        item = ET.SubElement(channel, "item")
        content = article["content"]
        if images and article.get("image"):
            image_url = urljoin(public_base, "images/" + article["image"])
            content = f'<p><img src="{escape(image_url, quote=True)}" alt="Foto principal de la noticia" /></p>\n' + content
        for tag, value in {
            "title": article["title"], "link": article["link"], "pubDate": article["date"],
            "description": content, f"{{{CONTENT_NS}}}encoded": content,
        }.items():
            ET.SubElement(item, tag).text = value
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = clave(article["link"])
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def escribir_xml(path, articles, now, **kwargs):
    payload = generar_xml(articles, now, **kwargs)
    ET.fromstring(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".xml.tmp")
    temporary.write_bytes(payload)
    temporary.replace(path)


def publicar_variantes(ordered, output, now, options):
    limit = max(1, min(int(options.get("items_per_output", 100)), 100))
    common = {"images": options.get("images", False), "public_base": options.get("public_base", "")}
    escribir_xml(output.with_name("rt_imagenes.xml"), ordered[:limit], now, **common)
    for topic in options.get("topics", []):
        selected = [article for article in ordered if topic in article.get("topics", [])]
        escribir_xml(output.parent / "feeds" / (topic + ".xml"), selected[:limit], now,
                     title="RT — " + topic.capitalize(), **common)
    # El archivo completo queda dividido en lotes de 100, para no cargar
    # miles de notas y fotos a la vez en la memoria de KOReader.
    days = {}
    for article in ordered:
        day = (fecha(article["date"]) or now).strftime("%Y-%m-%d")
        days.setdefault(day, []).append(article)
    index = []
    for day, articles in days.items():
        for number, offset in enumerate(range(0, len(articles), limit), start=1):
            name = f"{day}-{number}.xml"
            path = output.parent / "archivo" / name
            chunk = articles[offset:offset + limit]
            escribir_xml(path, chunk, now, title="RT — " + day, **common)
            index.append({"file": name, "articles": len(chunk)})
    archive_dir = output.parent / "archivo"
    archive_dir.mkdir(exist_ok=True)
    live_files = {entry["file"] for entry in index}
    for old in archive_dir.glob("*.xml"):
        if old.name not in live_files:
            old.unlink()
    (archive_dir / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    # Imágenes que ya no corresponden a ninguna nota retenida.
    image_dir = output.parent / "images"
    live_images = {article.get("image") for article in ordered}
    if image_dir.exists():
        for old in image_dir.glob("*.jpg"):
            if old.name not in live_images:
                old.unlink()


def generar_rss(session=None, output=Path("rt.xml"), urls=None, retention_days=7, delay=0.25, options=None):
    session = session or crear_sesion()
    urls = urls or FEED_URLS
    now = datetime.now(timezone.utc)
    deadline = time.monotonic() + int((options or {}).get("time_budget_seconds", 720))
    entries, feed_url = leer_feed(session, urls)
    original_count = len(entries)
    current_feed_keys = {clave(urljoin(feed_url, entry.get("link", ""))) for entry in entries if entry.get("link")}
    discovery = {}
    queue_path = output.with_name("discovery_queue.json")
    if options and options.get("discover_sources"):
        entries, discovery = descubrir(session, entries, feed_url, descargar, retention_days)
    if options:
        if queue_path.exists():
            entries.extend(json.loads(queue_path.read_text(encoding="utf-8")))
    previous = leer_anteriores(output)
    archive_path = output.with_name("article_archive.json")
    if options and archive_path.exists():
        previous.update({clave(article["link"]): article for article in json.loads(archive_path.read_text(encoding="utf-8"))})
    articles = {}
    failed = []
    seen = set()
    excluded = 0
    processed = 0
    pending_queue = []
    image_failures = []
    cutoff = now - timedelta(days=retention_days)
    for entry in entries:  # Todas las entradas, sin recortar a 20.
        link = urljoin(feed_url, entry.get("link", "")) if entry.get("link") else ""
        if not link:
            failed.append({"title": entry.get("title", "Sin título"), "error": "Falta enlace"})
            continue
        key = clave(link)
        if key in seen:
            continue
        seen.add(key)
        article_topics = temas(entry) if options else []
        if options and not set(article_topics).intersection(options.get("topics", [])):
            excluded += 1
            continue
        entry_date = fecha(entry.get("published", ""))
        if entry_date and entry_date < cutoff:
            continue
        if key in previous and (not options or not options.get("images") or previous[key].get("image_checked")):
            articles[key] = previous[key]
            if options:
                articles[key]["topics"] = article_topics
            continue
        if options and (processed >= int(options.get("max_new_articles", 150)) or time.monotonic() >= deadline):
            pending_queue.append({field: entry[field] for field in ("title", "link", "published", "tags", "source_label", "discovered") if field in entry})
            continue
        processed += 1
        try:
            details = {}
            if options:
                content, details = descargar_articulo(session, link, feed_url, details=True)
            else:
                content = descargar_articulo(session, link, feed_url)
            published = fecha(entry.get("published", ""))
            if published is None and entry.get("published_parsed"):
                published = datetime(*entry["published_parsed"][:6], tzinfo=timezone.utc)
            if published is None and details.get("published"):
                from fuentes_rt import fecha_iso
                published = fecha_iso(details["published"])
            if published and published < cutoff:
                continue
            articles[key] = {
                "title": details.get("title") or entry.get("title", "Sin título"), "link": link,
                "date": format_datetime(published or now), "content": content,
            }
            if options:
                articles[key]["topics"] = article_topics
                articles[key]["image_checked"] = not options.get("images")
                if options.get("images"):
                    photo = details.get("photo")
                    if not photo:
                        articles[key]["image_checked"] = True
                    else:
                        try:
                            from imagenes_seguras import guardar_foto
                            articles[key]["image"] = guardar_foto(session, photo, output.parent / "images")
                            articles[key]["image_checked"] = True
                        except (requests.RequestException, ValueError, OSError) as exc:
                            image_failures.append({"link": link, "error": str(exc)[:240]})
            LOG.info("Artículo completo (%s): %s", len(content), link)
        except ValueError as exc:
            failed.append({"link": link, "error": str(exc)})
            LOG.warning("Pendiente; no se publica un resumen en su lugar: %s: %s", link, exc)
            if key in previous:
                articles[key] = previous[key]
            if options:
                pending_queue.append({field: entry[field] for field in ("title", "link", "published", "tags", "source_label", "discovered") if field in entry})
        if delay:
            time.sleep(delay)
    # Conservar notas de días anteriores aunque desaparezcan del feed original.
    for key, article in previous.items():
        if key not in articles and (fecha(article["date"]) or cutoff) >= cutoff:
            if options:
                article_topics = temas(article)
                if not set(article_topics).intersection(options.get("topics", [])):
                    continue
                article["topics"] = article_topics
            articles[key] = article
    if not articles and (not options or failed):
        raise RuntimeError("No se obtuvo ninguna nota completa; se conserva el rt.xml anterior")
    ordered = sorted(articles.values(), key=lambda item: fecha(item["date"]) or now, reverse=True)
    visible = ordered
    if options:
        visible = ordered[:max(1, min(int(options.get("items_per_output", 100)), 100))]
        publicar_variantes(ordered, output, now, options)
        archive_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        queue_path.write_text(json.dumps(pending_queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    escribir_xml(output, visible, now)
    report = {
        "updated_at": now.isoformat(), "source": feed_url, "feed_entries": original_count,
        "complete_in_current_feed": len(current_feed_keys & articles.keys()),
        "published_articles": len(articles), "pending": failed,
    }
    if options:
        report.update(discovery)
        report.update({"discovered_unique": len(seen), "excluded_by_topics": excluded,
                       "queued": len(pending_queue), "visible_in_main_feed": len(visible),
                       "images_ready": sum(bool(article.get("image")) for article in ordered),
                       "image_failures": image_failures, "topics": options.get("topics", [])})
    output.with_name("rss_status.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    LOG.info("%s entradas del feed; %s notas publicadas; %s pendientes", len(entries), len(articles), len(failed))
    if failed:
        print(f"::warning::{len(failed)} notas pendientes; se reintentarán en la próxima actualización.")
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    configured_url = os.environ.get("FEED_URL")
    config_path = Path("config.json")
    options = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else None
    generar_rss(
        urls=[configured_url] if configured_url else None,
        retention_days=int(os.environ.get("RETENTION_DAYS", str((options or {}).get("retention_days", 7)))),
        options=options,
    )

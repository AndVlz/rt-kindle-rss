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
        for unwanted in body.select("script, style, iframe, aside, nav, form, .article__read-more, .read-more"):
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


def descargar_articulo(session, url, feed_url):
    errors = []
    for candidate in alternativas(url, feed_url):
        try:
            response = descargar(session, candidate)
            return extraer_articulo(response.text, response.url)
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


def generar_xml(articles, now):
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    for tag, value in {
        "title": "RT en Español (Completo)", "link": "https://actualidad.rt.com",
        "description": "Cuerpos de noticias de RT, preparados para lectura en Kindle",
        "language": "es", "lastBuildDate": format_datetime(now), "generator": GENERATOR,
    }.items():
        ET.SubElement(channel, tag).text = value
    for article in articles:
        item = ET.SubElement(channel, "item")
        for tag, value in {
            "title": article["title"], "link": article["link"], "pubDate": article["date"],
            "description": article["content"], f"{{{CONTENT_NS}}}encoded": article["content"],
        }.items():
            ET.SubElement(item, tag).text = value
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = clave(article["link"])
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def generar_rss(session=None, output=Path("rt.xml"), urls=None, retention_days=7, delay=0.25):
    session = session or crear_sesion()
    urls = urls or FEED_URLS
    now = datetime.now(timezone.utc)
    entries, feed_url = leer_feed(session, urls)
    previous = leer_anteriores(output)
    articles = {}
    failed = []
    seen = set()
    for entry in entries:  # Todas las entradas, sin recortar a 20.
        link = urljoin(feed_url, entry.get("link", "")) if entry.get("link") else ""
        if not link:
            failed.append({"title": entry.get("title", "Sin título"), "error": "Falta enlace"})
            continue
        key = clave(link)
        if key in seen:
            continue
        seen.add(key)
        if key in previous:
            articles[key] = previous[key]
            continue
        try:
            content = descargar_articulo(session, link, feed_url)
            published = fecha(entry.get("published", ""))
            if published is None and entry.get("published_parsed"):
                published = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
            articles[key] = {
                "title": entry.get("title", "Sin título"), "link": link,
                "date": format_datetime(published or now), "content": content,
            }
            LOG.info("Artículo completo (%s): %s", len(content), link)
        except ValueError as exc:
            failed.append({"link": link, "error": str(exc)})
            LOG.warning("Pendiente; no se publica un resumen en su lugar: %s: %s", link, exc)
        if delay:
            time.sleep(delay)
    if not articles:
        raise RuntimeError("No se obtuvo ninguna nota completa; se conserva el rt.xml anterior")
    # Conservar notas de días anteriores aunque desaparezcan del feed original.
    cutoff = now - timedelta(days=retention_days)
    for key, article in previous.items():
        if key not in articles and (fecha(article["date"]) or cutoff) >= cutoff:
            articles[key] = article
    ordered = sorted(articles.values(), key=lambda item: fecha(item["date"]) or now, reverse=True)
    payload = generar_xml(ordered, now)
    ET.fromstring(payload)  # No reemplazar el feed con XML inválido.
    temporary = output.with_suffix(".xml.tmp")
    temporary.write_bytes(payload)
    temporary.replace(output)
    report = {
        "updated_at": now.isoformat(), "source": feed_url, "feed_entries": len(entries),
        "complete_in_current_feed": len(seen & articles.keys()),
        "published_articles": len(articles), "pending": failed,
    }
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
    generar_rss(
        urls=[configured_url] if configured_url else None,
        retention_days=int(os.environ.get("RETENTION_DAYS", "7")),
    )

"""Descubrimiento y extracción por URL para el motor multifuente.

Incluye las reglas ya verificadas de RT y permite conservarlas sin un
recolector, configuración ni archivos de salida separados para ese medio.
"""

import gzip
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

import feedparser
import trafilatura
from html import escape
from bs4 import BeautifulSoup

HOSTS = {"actualidad-rt.com", "actualidad.rt.com"}
EXCLUDED = {"viral", "deporte", "deportes", "curiosidades"}
TOPICS = {
    "politica": ("politic", "president", "gobiern", "eleccion", "parlament", "ministro", "congreso", "diplomac", "sancion", "trump", "putin", "mandatari", "canciller", "senad"),
    "ciencia": ("cienci", "cientif", "investig", "estudio", "descubri", "espacial", "nasa", "astronom", "fisic", "biolog", "tecnolog", "inteligencia artificial", "salud", "tratamiento"),
    "economia": ("econom", "finanz", "banco", "banca", "mercado", "inflacion", "petroleo", "bitcoin", "bitc", "comercio", "arancel", "dolar", "moneda", "empleo", "salario", "deuda", "inversion", "industrial", "industria", "empresa"),
    "latinoamerica": ("latinoamer", "america latina", "mexic", "brasil", "argentin", "colombia", "venezuel", "ecuador", "bolivia", "peru", "chile", "uruguay", "paraguay", "costa rica", "cuba", "panama", "honduras", "guatemala", "salvador", "nicaragua", "dominican", "haiti", "boric", "milei", "sheinbaum", "lula", "maduro", "petro"),
    "internacional": ("internacional", "geopolit", "rusia", "ruso", "ucrani", "israel", "palestin", "iran", "china", "ee.uu", "ee uu", "estados unidos", "europa", "otan", "onu", "guerra", "conflicto", "misil", "militar", "paz", "francia", "aleman", "japon", "corea", "india", "reino unido", "turquia", "trump", "putin"),
}
SECTION_TOPICS = {"ciencias": "ciencia", "ciencia": "ciencia", "economia": "economia", "politica": "politica", "internacional": "internacional", "america_latina": "latinoamerica", "latinoamerica": "latinoamerica"}


def normalizar(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def temas(entry):
    section = urlsplit(entry.get("link", "")).path.strip("/").split("/")[0]
    if section in EXCLUDED:
        return []
    categories = " ".join(str(x.get("term", "")) for x in entry.get("tags", []))
    text = normalizar(entry.get("title", "") + " " + categories + " " + entry.get("source_label", "") + " " + urlsplit(entry.get("link", "")).path.replace("-", " "))
    if re.search(r"\b(futbol|fifa|baloncesto|tenis|nba|goleador|champions)\b", text):
        return []
    result = {topic for topic, words in TOPICS.items() if any(word in text for word in words)}
    if section in SECTION_TOPICS:
        result.add(SECTION_TOPICS[section])
    return sorted(result)


def url_editorial(url):
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or parts.hostname not in HOSTS:
        return False
    segments = parts.path.strip("/").split("/")
    return len(segments) == 2 and segments[0] not in EXCLUDED and bool(re.match(r"^\d+-", segments[1]))


def fecha_iso(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result
    except (ValueError, TypeError):
        return None


def descubrir(session, initial, base_url, fetch, retention_days=7):
    """Unir RSS de secciones, portadas y sitemaps declarados por el editor.

    Solo sigue enlaces publicados por RT; no inventa rutas de secciones ni
    paginas de archivo. Los límites controlan páginas de índices, no las diez
    entradas que entrega all.rss. Los avisos se incluyen en el estado general de Tinta.
    """
    root_url = urlunsplit(("https", urlsplit(base_url).netloc, "/", "", ""))
    entries = list(initial)
    warnings = []
    sources = []
    feed_links = set()
    section_links = set()
    maps = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    deadline = time.monotonic() + 90

    def fetch_index(session, url):
        if time.monotonic() >= deadline:
            raise TimeoutError("Se agotó el tiempo reservado para índices")
        return fetch(session, url)

    def warn(url, exc):
        warnings.append({"url": url, "error": str(exc)[:240]})

    for page in (urljoin(root_url, "feeds/"), root_url):
        try:
            response = fetch_index(session, page)
            soup = BeautifulSoup(response.text, "html.parser")
            sources.append(page)
            for tag in soup.select("a[href], link[href][type]"):
                url = urljoin(page, tag.get("href", ""))
                parts = urlsplit(url)
                if parts.hostname not in HOSTS:
                    continue
                section = parts.path.strip("/").split("/")[0]
                if section in EXCLUDED or any(word in parts.path.lower() for word in ("sport", "viral")):
                    continue
                label = tag.get_text(" ", strip=True) or tag.get("title", "")
                if re.search(r"\.(rss|xml)(?:$|\?)", url) or tag.get("type") in {"application/rss+xml", "application/atom+xml"}:
                    feed_links.add(url)
                elif url_editorial(url) and label:
                    entries.append({"link": url, "title": label, "discovered": True})
                elif section in SECTION_TOPICS and parts.path.rstrip("/").count("/") == 1:
                    section_links.add(url)
        except Exception as exc:
            warn(page, exc)

    for url in sorted(feed_links)[:20]:
        try:
            response = fetch_index(session, url)
            parsed = feedparser.parse(response.content)
            if not parsed.entries:
                raise ValueError("El enlace de sección no devolvió entradas RSS")
            sources.append(url)
            entries.extend(parsed.entries)
        except Exception as exc:
            warn(url, exc)

    for url in sorted(section_links)[:6]:
        try:
            response = fetch_index(session, url)
            soup = BeautifulSoup(response.text, "html.parser")
            sources.append(url)
            label = SECTION_TOPICS.get(urlsplit(url).path.strip("/"), "")
            for tag in soup.select("a[href]"):
                link = urljoin(url, tag["href"])
                title = tag.get_text(" ", strip=True)
                if title and url_editorial(link):
                    entries.append({"link": link, "title": title, "source_label": label, "discovered": True})
        except Exception as exc:
            warn(url, exc)

    robots_url = urljoin(root_url, "robots.txt")
    try:
        response = fetch_index(session, robots_url)
        for line in response.text.splitlines():
            if line.lower().startswith("sitemap:"):
                url = line.split(":", 1)[1].strip()
                if urlsplit(url).hostname in HOSTS:
                    maps.append(url)
    except Exception as exc:
        warn(robots_url, exc)
    visited = set()
    # Priorizar mapas de noticias; no recorrer archivos históricos completos.
    while maps and len(visited) < 8:
        maps.sort(key=lambda url: ("news" not in url.lower(), url))
        url = maps.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            response = fetch_index(session, url)
            data = response.content
            if data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            root = ET.fromstring(data)
            sources.append(url)
            for node in root:
                fields = {child.tag.rsplit("}", 1)[-1]: child.text for child in node}
                loc = fields.get("loc", "")
                modified = fecha_iso(fields.get("lastmod", ""))
                if modified and modified < cutoff:
                    continue
                if root.tag.endswith("sitemapindex"):
                    if urlsplit(loc).hostname in HOSTS and loc not in visited:
                        maps.append(loc)
                    continue
                if not url_editorial(loc):
                    continue
                title, published = "", None
                for field in node.iter():
                    name = field.tag.rsplit("}", 1)[-1]
                    if name == "title":
                        title = field.text or ""
                    elif name == "publication_date":
                        published = fecha_iso(field.text or "")
                published = published or modified
                if published and published < cutoff:
                    continue
                # Sin fecha, un sitemap puede representar todo el archivo histórico.
                if not published:
                    continue
                entries.append({"link": loc, "title": title or loc.rsplit("/", 1)[-1],
                                "published": published.strftime("%a, %d %b %Y %H:%M:%S %z"), "discovered": True})
        except Exception as exc:
            warn(url, exc)
    return entries, {"sources": sorted(set(sources)), "source_warnings": warnings}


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

def es_fuente_ampliada(url):
    return urlsplit(url).hostname in HOSTS


def normalizar_fuente(url):
    parts = urlsplit(url)
    if es_fuente_ampliada(url) and parts.path.rstrip("/") in {"", "/feeds"}:
        return urljoin(url, "/feeds/all.rss")
    return url


def entrada_editorial(entry):
    return not es_fuente_ampliada(entry.get("link", "")) or bool(temas(entry))


def descubrir_fuente(session, entries, base_url, fetch, days=7):
    if not es_fuente_ampliada(base_url):
        return list(entries), {"sources": [base_url], "source_warnings": []}
    expanded, report = descubrir(session, entries, base_url, fetch, days)
    return expanded, report


def etiquetas_editoriales(entry):
    if not es_fuente_ampliada(entry.get("link", "")):
        return []
    return temas(entry)


def cuerpo_especifico(html, url):
    if es_fuente_ampliada(url):
        return extraer_articulo(html, url)
    return None

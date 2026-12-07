"""RSS multifuente: conservar idioma original y publicar feeds para QuickRSS.

No usa traducción ni transcripción. Todas las fuentes usan el mismo flujo;
las reglas específicas de una web se seleccionan por su URL.
"""

import argparse
import hashlib
import ipaddress
import json
import logging
import re
import shutil
import socket
import time
import unicodedata
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
from xml.etree import ElementTree as ET

import feedparser
import requests
import trafilatura
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from descubrimiento import discover_web
from perfiles import collection, validate_profiles

from imagenes_seguras import foto_editorial, guardar_foto
from extractores import cuerpo_especifico, descubrir_fuente, etiquetas_editoriales, entrada_editorial, normalizar_fuente

LOG = logging.getLogger(__name__)
CONTENT = "http://purl.org/rss/1.0/modules/content/"
XML = "http://www.w3.org/XML/1998/namespace"
ET.register_namespace("content", CONTENT)
MAX_RESPONSE = 8 * 1024 * 1024
TOPICS = {
    "politica": "politic politics election president government parliament minister diplomacie politique gouvernement élection eleição governo parlamento politik regierung wahl 政治 選挙 政府 انتخابات سياسة", 
    "ciencia": "ciencia cientific science scientific research discovery space nasa technologie technologie scientifique recherche découverte ciência cientista pesquisa wissenschaft forschung weltraum 科学 研究 宇宙 علوم بحث", 
    "latinoamerica": "latinoamer latinoamérica latin-america mexico méxico brasil brazil argentina colombia venezuela ecuador bolivia peru perú chile uruguay paraguay costa-rica cuba panama panamá honduras guatemala nicaragua dominicana latinamerika amérique-latine ラテンアメリカ 拉丁美洲 أمريكا-اللاتينية", 
    "internacional": "international internacional world global geopolit conflict guerra war ukraine russia china europe nato onu un nations monde mondial monde guerre weltweit international ukraine russland 世界 国際 国际 دولي عالم", 
    "economia": "econom economia economía economy economic finance financial market inflation bank trade business economía banque marché bourse financeiro mercado comércio wirtschaft finanzen handel markt 経済 经济 اقتصاد تجارة", 
    "deportes": "deporte sport sports football soccer fifa basketball nba tennis futebol esporte deportivo champions olympic olympique olympisch スポーツ 体育 رياضة"
}


def norm(text):
    return "".join(c for c in unicodedata.normalize("NFKD", str(text).casefold()) if not unicodedata.combining(c))


def matches(text, term):
    word = norm(term).replace("-", " ").strip()
    if not word:
        return False
    if any(ord(char) > 0x2ff for char in word):
        return word in text
    return re.search(r"(?<!\w)" + re.escape(word), text) is not None


def score_article(article, source):
    labels = " ".join(article.get("tags", []))
    text = norm(article.get("title", "") + " " + labels + " " + article.get("summary", "")).replace("-", " ")
    if any(matches(text, word) for word in source.get("exclude", [])):
        return None
    if any(any(matches(text, term) for term in TOPICS.get(topic, "").split()) for topic in source.get("excluded_topics", [])):
        return None
    if source.get("include") and not any(matches(text, word) for word in source["include"]):
        return None
    score = 0
    found = []
    for topic, weight in source.get("weights", {}).items():
        if weight > 0 and any(matches(text, term) for term in TOPICS.get(topic, "").split()):
            score += weight
            found.append(topic)
    for word, weight in source.get("keywords", {}).items():
        if matches(text, word):
            score += weight
    active_filter = any(source.get("weights", {}).values()) or any(source.get("keywords", {}).values())
    if source.get("mode") == "only" and active_filter and score <= 0:
        return None
    return score, found


def validate_config(config):
    if config.get('version') == 2:
        return validate_profiles(config, validate_config)
    if config.get("version") != 1 or not isinstance(config.get("sources"), list):
        raise ValueError("Configuración no válida: se necesita version=1 y una lista sources")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", config.get("repository", "")):
        raise ValueError("El repositorio debe tener el formato usuario/repositorio")
    sources = config["sources"]
    if len(sources) > 30:
        raise ValueError("Se permiten hasta 30 medios por configuración")
    ids = set()
    for source in sources:
        sid = source.get("id", "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", sid) or sid in ids or sid == "todos":
            raise ValueError("Cada medio necesita un identificador único de hasta 40 letras minúsculas, números o guiones")
        ids.add(sid)
        if not source.get("name") or len(source["name"]) > 150:
            raise ValueError("El medio necesita un nombre de hasta 150 caracteres")
        if not 1 <= int(source.get("limit", 100)) <= 500 or not 1 <= int(source.get("days", 7)) <= 30:
            raise ValueError("Cantidad válida: 1–500 artículos; antigüedad: 1–30 días")
        if source.get("mode", "prioritize") not in {"prioritize", "only"} or source.get("order", "recent") not in {"recent", "relevance"}:
            raise ValueError("Modo de selección u orden no válido")
        lang = source.get("language", "auto")
        if not re.fullmatch(r"auto|[A-Za-z]{2,8}(?:-[A-Za-z0-9]{2,8})*", lang):
            raise ValueError("Idioma no válido: usa auto o una etiqueta como es, en, pt-BR o zh-Hant")
        for key in ("include", "exclude"):
            if not isinstance(source.get(key, []), list) or any(not isinstance(word, str) or len(word) > 150 for word in source.get(key, [])):
                raise ValueError("Las palabras clave deben ser listas de textos de hasta 150 caracteres")
        for word, weight in source.get("keywords", {}).items():
            if not isinstance(word, str) or not word or len(word) > 150 or not isinstance(weight, (float, int)) or not 0 <= weight <= 10:
                raise ValueError("Cada palabra preferida necesita un peso de 0 a 10")
        for topic, weight in source.get("weights", {}).items():
            if topic not in TOPICS or not isinstance(weight, (float, int)) or not 0 <= weight <= 5:
                raise ValueError("Los temas admiten pesos de 0 a 5")
        if any(topic not in TOPICS for topic in source.get("excluded_topics", [])):
            raise ValueError("Tema excluido no reconocido")
        urls = source.get("urls", [])
        if not isinstance(source.get('link_selector', ''), str) or len(source.get('link_selector', '')) > 500:
            raise ValueError('El selector de enlaces admite hasta 500 caracteres')
        if not isinstance(urls, list) or not urls or len(urls) > 10:
            raise ValueError("Cada medio necesita de 1 a 10 direcciones RSS o páginas")
        for url in urls:
            if not isinstance(url, str) or urlsplit(url).scheme not in {"http", "https"} or not urlsplit(url).hostname:
                raise ValueError("Las fuentes deben ser direcciones web http o https completas")
    if not 1 <= int(config.get("combined", {}).get("limit", 100)) <= 500:
        raise ValueError("El combinado admite de 1 a 500 artículos")
    base = config.get("public_base", "")
    if urlsplit(base).scheme != "https" or not urlsplit(base).hostname:
        raise ValueError("La dirección pública debe usar HTTPS")
    return config


def clean_url(url):
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid"}]
    host = parts.netloc.lower()
    if parts.hostname in {"actualidad-rt.com", "actualidad.rt.com"}:
        host = "actualidad.rt.com"
    return urlunsplit((parts.scheme.lower(), host, parts.path, urlencode(query), ""))


def public_url(url):
    parts = urlsplit(url)
    if parts.scheme not in {"https", "http"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("Se necesita una URL pública HTTP/HTTPS sin credenciales")
    if parts.port not in {None, 80, 443}:
        raise ValueError("Solo se admiten puertos web estándar")
    addresses = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(addr[4][0]).is_global for addr in addresses):
        raise ValueError("No se admiten direcciones de red local ni reservadas")


def make_session():
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (compatible; TintaRSS/1.0)"})
    session.mount("https://", HTTPAdapter(max_retries=Retry(total=1, backoff_factor=0.5, status_forcelist=(429, 502, 503, 504))))
    return session


def fetch(session, url):
    for _ in range(5):
        public_url(url)
        response = session.get(url, timeout=(8, 20), stream=True, allow_redirects=False)
        try:
            if response.status_code in {301, 302, 303, 307, 308}:
                url = urljoin(url, response.headers.get("Location", ""))
                continue
            response.raise_for_status()
            chunks = bytearray()
            for chunk in response.iter_content(65536):
                chunks.extend(chunk)
                if len(chunks) > MAX_RESPONSE:
                    raise ValueError("La respuesta supera el límite de 8 MiB")
            return bytes(chunks), response.url
        finally:
            response.close()
    raise ValueError("Demasiadas redirecciones")


class ImageSession:
    """Validar también el destino de cada redirección de una foto."""
    def __init__(self, session):
        self.session = session

    def get(self, url, **kwargs):
        for _ in range(5):
            public_url(url)
            response = self.session.get(url, allow_redirects=False, **kwargs)
            if response.status_code not in {301, 302, 303, 307, 308}:
                return response
            try:
                url = urljoin(url, response.headers.get("Location", ""))
            finally:
                response.close()
        raise ValueError("Demasiadas redirecciones en la foto")


def parse_date(value, default=None):
    try:
        result = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (AttributeError, ValueError, TypeError):
            return default
    return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result


def parse_source(session, url, *, days=7, selector="", deadline=None):
    url = normalizar_fuente(url)
    data, resolved = fetch(session, url)
    parsed = feedparser.parse(data)
    if parsed.entries:
        return parsed, resolved
    soup = BeautifulSoup(data, "html.parser")
    # Aceptar una portada solo cuando publica un enlace RSS/Atom real.
    for tag in soup.select("link[rel~='alternate'][href]"):
        if tag.get("type") in {"application/rss+xml", "application/atom+xml", "application/rdf+xml"}:
            feed_url = urljoin(resolved, tag["href"])
            feed_data, feed_url = fetch(session, feed_url)
            parsed = feedparser.parse(feed_data)
            if parsed.entries:
                return parsed, feed_url
    entries = discover_web(session, data, resolved, fetch, days=days, selector=selector, deadline=deadline)
    if entries:
        html = soup.find('html')
        return feedparser.FeedParserDict(entries=entries, feed={'language': html.get('lang', '') if html else ''}), resolved
    raise ValueError('No se encontraron RSS ni enlaces de artículos reconocibles; revisa la dirección o configura un selector de enlaces')


def language_tag(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{2,8})*", value) else ""


def extract_page(data, url, fallback_language=""):
    # Pasar bytes conserva el charset declarado por HTML; nunca traducir.
    soup = BeautifulSoup(data, "html.parser")
    specific = cuerpo_especifico(str(soup), url)
    for tag in soup.select("script, style, iframe, form, aside, nav, .advertisement, [data-ad]"):
        tag.decompose()
    text = None
    if specific is None:
        text = trafilatura.extract(str(soup), url=url, include_comments=False, include_tables=True,
                                   include_links=False, favor_recall=True)
        if not text or not text.strip():
            raise ValueError("No se pudo extraer el cuerpo escrito; no se sustituye por un resumen")
    html_tag = soup.find("html")
    lang = language_tag(html_tag.get("lang", "") if html_tag else "") or fallback_language
    content = specific if specific is not None else "\n".join(f'<p dir="auto">{escape(line.strip())}</p>' for line in text.splitlines() if line.strip())
    title_tag = soup.select_one("meta[property='og:title']")
    date_tag = soup.select_one("meta[property='article:published_time']")
    return {"content": content, "language": lang,
            "page_title": title_tag.get("content", "") if title_tag else "",
            "page_date": date_tag.get("content", "") if date_tag else "",
            "photo": foto_editorial(str(soup), url)}


def xml_text(value):
    return "".join(char for char in str(value) if char in "\t\r\n" or 0x20 <= ord(char) <= 0xD7FF or 0xE000 <= ord(char) <= 0xFFFD or 0x10000 <= ord(char) <= 0x10FFFF)


def render_rss(articles, title, base, images=True, combined=False, language=""):
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = xml_text(title)
    ET.SubElement(channel, "link").text = base
    ET.SubElement(channel, "description").text = "Artículos en su idioma original · Tinta RSS"
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(datetime.now(timezone.utc))
    if language_tag(language):
        ET.SubElement(channel, "language").text = language
    for article in articles:
        item = ET.SubElement(channel, "item")
        lang = language_tag(article.get("language", ""))
        if lang:
            item.set(f"{{{XML}}}lang", lang)
        label = article["title"]
        if combined:
            label = f'[{article["source_name"]}] {label}'
        ET.SubElement(item, "title").text = xml_text(label)
        ET.SubElement(item, "link").text = xml_text(article["link"])
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = clean_url(article["link"])
        ET.SubElement(item, "pubDate").text = article["date"]
        ET.SubElement(item, "source", {"url": article.get("feed_url", article["link"])}).text = article["source_name"]
        for topic in article.get("matched_topics", []):
            ET.SubElement(item, "category").text = topic
        content = article["content"]
        if images and article.get("image"):
            image_url = urljoin(base, "i/" + article["image"])
            content = f'<p><img src="{escape(image_url, quote=True)}" alt="" /></p>\n' + content
        ET.SubElement(item, "description").text = xml_text(content)
        ET.SubElement(item, f"{{{CONTENT}}}encoded").text = xml_text(content)
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def ordered_articles(articles, source, now):
    cutoff = now - timedelta(days=int(source.get("days", 7)))
    result = []
    for article in articles:
        published = parse_date(article.get("date"), now)
        if published < cutoff:
            continue
        result_score = score_article(article, source)
        if result_score is None:
            continue
        copy = dict(article)
        copy["score"], copy["matched_topics"] = result_score
        copy["source_name"] = source["name"]
        copy["source_id"] = source["id"]
        result.append(copy)
    if source.get("order") == "relevance":
        result.sort(key=lambda article: (article["score"], parse_date(article["date"], now)), reverse=True)
    else:
        result.sort(key=lambda article: parse_date(article["date"], now), reverse=True)
    return result


def update_source(source, repository, cache_dir, image_dir, session, deadline, fetch_new=True):
    now = datetime.now(timezone.utc)
    cached = read_json(cache_dir / (source["id"] + ".json"), [])
    articles = {clean_url(article["link"]): article for article in cached}
    queue_path = cache_dir / (source["id"] + ".queue.json")
    candidates = []
    errors, warnings, discovered_sources = [], [], []
    feed_count = 0
    added = 0
    batch_size = 150
    if fetch_new:
        def discovery_fetch(current_session, url):
            data, resolved = fetch(current_session, url)
            return SimpleNamespace(content=data, text=str(BeautifulSoup(data, "html.parser")), url=resolved)

        for url in source["urls"]:
            if time.monotonic() >= deadline:
                errors.append("Se agotó el tiempo de esta ejecución; se conservan las notas anteriores")
                break
            try:
                parsed, feed_url = parse_source(session, url, days=int(source.get("days", 7)), selector=source.get("link_selector", ""), deadline=deadline)
                feed_count += len(parsed.entries)
                feed_language = language_tag(parsed.feed.get("language", ""))
                expanded, discovery = descubrir_fuente(session, parsed.entries, feed_url, discovery_fetch, int(source.get("days", 7)))
                discovered_sources.extend(discovery.get("sources", []))
                warnings.extend(discovery.get("source_warnings", []))
                for entry in expanded:
                    if not entry.get("link"):
                        continue
                    record = {
                        "link": urljoin(feed_url, entry["link"]),
                        "title": entry.get("title", entry["link"]),
                        "feed_url": feed_url,
                        "date": entry.get("published", entry.get("updated", "")),
                        "summary": BeautifulSoup(entry.get("summary", ""), "html.parser").get_text(" ", strip=True)[:1500],
                        "tags": [tag.get("term", "") for tag in entry.get("tags", [])],
                        "source_label": entry.get("source_label", ""),
                        "feed_language": feed_language,
                    }
                    candidates.append(record)
            except (requests.RequestException, ValueError, OSError) as exc:
                errors.append(f'{url}: {str(exc)[:200]}')
        candidates.extend(read_json(queue_path, []))
    seen = set()
    pending = []
    image_attempted = set()
    for record in candidates:
        key = clean_url(record["link"])
        if key in seen:
            continue
        seen.add(key)
        editorial_entry = {"link": record["link"], "title": record["title"],
                           "tags": [{"term": tag} for tag in record.get("tags", [])],
                           "source_label": record.get("source_label", "")}
        if not entrada_editorial(editorial_entry):
            continue
        record["tags"] = sorted(set(record.get("tags", [])) | set(etiquetas_editoriales(editorial_entry)))
        if score_article(record, source) is None:
            continue
        published = parse_date(record.get("date"))
        if published and published < now - timedelta(days=int(source.get("days", 7))):
            continue
        if key in articles:
            continue
        if time.monotonic() >= deadline or added >= batch_size:
            pending.append(record)
            continue
        try:
            data, resolved = fetch(session, record["link"])
            extracted = extract_page(data, resolved, record.get("feed_language", ""))
            published = parse_date(record.get("date"), parse_date(extracted["page_date"], now))
            if published < now - timedelta(days=int(source.get("days", 7))):
                continue
            record["content"] = extracted["content"]
            record["language"] = extracted["language"] or ("" if source.get("language") == "auto" else source.get("language", ""))
            record["photo"] = extracted["photo"]
            record["title"] = extracted["page_title"] or record["title"]
            record["date"] = format_datetime(published)
            if source.get("images") and extracted["photo"]:
                image_attempted.add(key)
                try:
                    record["image"] = guardar_foto(ImageSession(session), extracted["photo"], image_dir)
                except (requests.RequestException, ValueError, OSError) as exc:
                    warnings.append({"url": record["link"], "error": f'Foto: {str(exc)[:140]}'})
            articles[key] = record
            added += 1
        except (requests.RequestException, ValueError, OSError) as exc:
            errors.append(f'{record["link"]}: {str(exc)[:200]}')
            pending.append(record)
    retained = [record for record in articles.values() if parse_date(record.get("date"), now) >= now - timedelta(days=int(source.get("days", 7)))]
    if source.get("images") and fetch_new:
        for record in retained:
            if time.monotonic() >= deadline:
                break
            if record.get("photo") and not record.get("image") and clean_url(record["link"]) not in image_attempted:
                try:
                    record["image"] = guardar_foto(ImageSession(session), record["photo"], image_dir)
                except (requests.RequestException, ValueError, OSError) as exc:
                    warnings.append({"url": record["link"], "error": f'Foto: {str(exc)[:140]}'})
    write_json(cache_dir / (source["id"] + ".json"), retained)
    if fetch_new:
        write_json(queue_path, pending)
    selected = ordered_articles(retained, source, now)[:int(source.get("limit", 100))]
    if not source.get("images"):
        selected = [{key: value for key, value in record.items() if key != "image"} for record in selected]
    return selected, {"id": source["id"], "name": source["name"], "feed_entries": feed_count,
                      "available": len(retained), "published": len(selected), "new": added,
                      "images": sum(bool(record.get("image")) for record in selected), "errors": errors,
                      "queued": len(pending) if fetch_new else len(read_json(queue_path, [])),
                      "source_warnings": warnings, "discovered_sources": sorted(set(discovered_sources)),
                      "state": "warning" if errors else ("ready" if selected else "empty"),
                      "updated_at": now.isoformat()}




def write_panel(config, repository, output, preview=False):
    if (repository / "web").is_dir():
        shutil.copytree(repository / "web", output, dirs_exist_ok=True)
        boot = {"config": config, "status": read_json(output / "status.json", {}), "preview": preview}
        serialized = json.dumps(boot, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        bootstrap = "window.TINTA_BOOTSTRAP=" + serialized + ";\n"
        (output / "bootstrap.js").write_text(bootstrap, encoding="utf-8")
        standalone = (repository / "web/index.html").read_text(encoding="utf-8")
        css = (repository / "web/style.css").read_text(encoding="utf-8")
        standalone = standalone.replace('<link rel="stylesheet" href="style.css">', "<style>" + css + "</style>")
        for name in ("bootstrap.js", "core.js", "app.js"):
            code = bootstrap if name == "bootstrap.js" else (repository / "web" / name).read_text(encoding="utf-8")
            standalone = standalone.replace(f'<script src="{name}"></script>', "<script>" + code.replace("</script", "<\\/script") + "</script>")
        (output / "Tinta-RSS.html").write_text(standalone, encoding="utf-8")
        # Una pestaña con scripts antiguos puede seguir mostrando enlaces retirados.
        # Cambiar la versión de cada recurso al cambiar su contenido evita esa mezcla.
        index = (repository / "web/index.html").read_text(encoding="utf-8")
        for name in ("style.css", "bootstrap.js", "core.js", "app.js"):
            version = hashlib.sha256((output / name).read_bytes()).hexdigest()[:12]
            index = index.replace('"' + name + '"', '"' + name + '?v=' + version + '"')
        (output / "index.html").write_text(index, encoding="utf-8")


def generate_collection(config, repository=Path("."), output=Path("public"), fetch_new=True, session=None, preview=False, cache_namespace=None, publish_panel=True, deadline=None):
    validate_config(config)
    repository, output = Path(repository), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    cache_dir = repository / "hub_data"
    image_cache = cache_dir / "images"
    if cache_namespace:
        cache_dir = cache_dir / "profiles" / cache_namespace
    image_dir = output / "i"
    feed_dir = output / "f"
    feed_dir.mkdir(parents=True, exist_ok=True)
    base = config["public_base"].rstrip("/") + "/"
    active = [source for source in config["sources"] if source.get("enabled", True)]
    session = session or make_session()
    deadline = deadline or time.monotonic() + 600
    combined = {}
    reports = []
    opml = ET.Element("opml", {"version": "2.0"})
    ET.SubElement(ET.SubElement(opml, "head"), "title").text = "Tinta RSS · Mis medios"
    opml_body = ET.SubElement(opml, "body")
    for source in active:
        articles, report = update_source(source, repository, cache_dir, image_cache, session, deadline, fetch_new)
        for article in articles:
            key = clean_url(article["link"])
            if key not in combined or article.get("score", 0) > combined[key].get("score", 0):
                combined[key] = article
        (feed_dir / (source["id"] + ".xml")).write_bytes(render_rss(articles, source["name"], base,
              images=source.get("images", True), language="" if source.get("language", "auto") == "auto" else source.get("language", "")))
        report["url"] = urljoin(base, "f/" + source["id"] + ".xml")
        reports.append(report)
        ET.SubElement(opml_body, "outline", {"text": source["name"], "title": source["name"], "type": "rss", "xmlUrl": report["url"]})
    combined_settings = config.get("combined", {})
    all_articles = list(combined.values())
    now = datetime.now(timezone.utc)
    if combined_settings.get("order") == "relevance":
        all_articles.sort(key=lambda record: (record.get("score", 0), parse_date(record["date"], now)), reverse=True)
    else:
        all_articles.sort(key=lambda record: parse_date(record["date"], now), reverse=True)
    maximum = int(combined_settings.get("limit", 100))
    if combined_settings.get('balance_sources'):
        buckets = {}
        for record in all_articles:
            buckets.setdefault(record['source_id'], []).append(record)
        balanced = []
        while buckets and len(balanced) < maximum:
            for sid in list(buckets):
                balanced.append(buckets[sid].pop(0))
                if not buckets[sid]:
                    del buckets[sid]
                if len(balanced) == maximum:
                    break
        # Keep the chosen global order within the balanced selection.
        chosen = {clean_url(record['link']) for record in balanced}
        all_articles = [record for record in all_articles if clean_url(record['link']) in chosen]
    else:
        all_articles = all_articles[:maximum]
    (output / "todos.xml").write_bytes(render_rss(all_articles, combined_settings.get("title", "Mis noticias · Todos"), base, combined=True))
    ET.SubElement(opml_body, "outline", {"text": "Todos los medios", "type": "rss", "xmlUrl": urljoin(base, "todos.xml")})
    ET.indent(opml)
    (output / "feeds.opml").write_bytes(ET.tostring(opml, encoding="utf-8", xml_declaration=True))
    write_json(output / "status.json", {"updated_at": now.isoformat(), "sources": reports,
                  "combined": {"published": len(all_articles), "url": urljoin(base, "todos.xml")},
                  "network_updated": fetch_new})
    # Retirar solamente feeds/fotos generados por este programa que ya no se usan.
    active_ids = {source["id"] for source in active}
    for sid in active_ids:
        alias = output / (sid + ".xml")
        if alias.exists():
            alias.unlink()
    for old in feed_dir.glob("*.xml"):
        if old.stem not in active_ids:
            alias = output / old.name
            if alias.exists():
                alias.unlink()
            old.unlink()
    live_images = {record.get("image") for record in combined.values()}
    image_dir.mkdir(parents=True, exist_ok=True)
    for filename in live_images:
        if filename and (image_cache / filename).is_file():
            shutil.copy2(image_cache / filename, image_dir / filename)
    if image_dir.exists():
        for old in image_dir.glob("*.jpg"):
            if old.name not in live_images:
                old.unlink()
    if publish_panel:
        write_panel(config, repository, output, preview)
    (output / ".nojekyll").touch()
    return reports


def generate(config, repository=Path('.'), output=Path('public'), fetch_new=True, session=None, preview=False):
    if config.get('version') != 2:
        return generate_collection(config, repository, output, fetch_new, session, preview)
    validate_config(config)
    repository, output = Path(repository), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    session = session or make_session()
    reports = []
    # Each library receives time to fetch; one busy source cannot exhaust the other library.
    per_profile_budget = min(600, max(90, 1100 // len(config['profiles'])))
    for profile in config['profiles']:
        target = output / 'p' / profile['id']
        # Reuse the existing collection for the principal library without duplicating it.
        namespace = None if profile['id'] == 'principal' else profile['id']
        selected = generate_collection(collection(config, profile), repository, target, fetch_new, session, preview,
                                      cache_namespace=namespace, publish_panel=False,
                                      deadline=time.monotonic()+per_profile_budget)
        state = read_json(target/'status.json', {})
        reports.append({'id': profile['id'], 'name': profile['name'], 'sources': selected,
                        'combined': state.get('combined', {}), 'updated_at': state.get('updated_at')})
        if profile['id'] == config['default_profile']:
            # Existing subscriptions keep working while personal links are adopted.
            for filename in ('todos.xml', 'feeds.opml'):
                shutil.copy2(target/filename, output/filename)
            (output/'f').mkdir(exist_ok=True)
            for old in (output/'f').glob('*.xml'):
                old.unlink()
            for path in (target/'f').glob('*.xml'):
                shutil.copy2(path, output/'f'/path.name)
    now = datetime.now(timezone.utc)
    write_json(output/'status.json', {'updated_at': now.isoformat(), 'profiles': reports, 'network_updated': fetch_new})
    write_panel(config, repository, output, preview)
    (output/'.nojekyll').touch()
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cached-only", action="store_true", help="Compilar el panel y los feeds existentes sin consultar páginas externas")
    parser.add_argument("--preview", action="store_true", help="Generar una vista previa que no publique cambios desde el panel")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    generate(read_json(Path("sources.json"), {}), fetch_new=not arguments.cached_only, preview=arguments.preview)

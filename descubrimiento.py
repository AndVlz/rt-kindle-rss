"""Descubrir artículos publicados en una portada sin depender de un RSS."""

import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

SKIP = re.compile(r'/(?:tag|tags|category|categories|author|authors|login|signin|search|privacy|cookies|contact|about|subscribe|subscription|page|wp-json)(?:/|$)', re.I)
ASSET = re.compile(r'\.(?:jpg|jpeg|png|gif|svg|webp|pdf|mp4|mp3|zip|css|js)(?:$|\?)', re.I)


def same_site(url, base):
    return (urlsplit(url).hostname or '').removeprefix('www.') == (urlsplit(base).hostname or '').removeprefix('www.')


def article_url(url, base):
    part = urlsplit(url)
    return part.scheme in {'https', 'http'} and same_site(url, base) and not SKIP.search(part.path) and not ASSET.search(url) and part.path.rstrip('/') != urlsplit(base).path.rstrip('/') and bool(part.path.strip('/')) and not part.query


def iso_date(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (ValueError, TypeError, AttributeError):
        return None


def page_entries(data, base, selector=''):
    """Preferir enlaces de artículos, encabezados y datos estructurados del editor."""
    soup = BeautifulSoup(data, 'html.parser')
    result = {}

    def add(url, title, date=''):
        url = urljoin(base, str(url))
        part = urlsplit(url)
        url = urlunsplit((part.scheme, part.netloc, part.path, part.query, ''))
        if article_url(url, base):
            result.setdefault(url, {'link': url, 'title': str(title).strip() or part.path.rsplit('/', 1)[-1], 'published': date or '', 'discovered': True})

    def structured(value):
        if isinstance(value, list):
            for item in value:
                structured(item)
        elif isinstance(value, dict):
            kinds = value.get('@type', [])
            kinds = [kinds] if isinstance(kinds, str) else kinds
            if any(kind in {'NewsArticle', 'Article', 'BlogPosting'} for kind in kinds):
                address = value.get('url') or value.get('mainEntityOfPage')
                if isinstance(address, dict):
                    address = address.get('@id')
                if address:
                    add(address, value.get('headline', value.get('name', '')), value.get('datePublished', ''))
            if 'ListItem' in kinds:
                item = value.get('item')
                if isinstance(item, dict):
                    add(item.get('url', item.get('@id', value.get('url', ''))), item.get('name', value.get('name', '')))
                elif isinstance(item, str):
                    add(item, value.get('name', ''))
                elif value.get('url'):
                    add(value['url'], value.get('name', ''))
            for child in value.values():
                if isinstance(child, (list, dict)):
                    structured(child)

    for script in soup.select('script[type="application/ld+json"]'):
        try:
            structured(json.loads(script.string or script.get_text()))
        except (ValueError, TypeError):
            continue
    try:
        links = soup.select(selector) if selector else soup.select('a[href]')
    except Exception as exc:
        raise ValueError('El selector de enlaces no es válido') from exc
    for tag in links:
        if not tag.get('href'):
            continue
        if not selector and tag.find_parent(['nav', 'footer', 'header', 'aside']):
            continue
        title = tag.get_text(' ', strip=True) or tag.get('aria-label', '') or tag.get('title', '')
        address = urljoin(base, tag['href'])
        slug = urlsplit(address).path.rstrip('/').rsplit('/', 1)[-1]
        heading = bool(tag.find_parent(['h1', 'h2', 'h3', 'h4']) or tag.find(['h1', 'h2', 'h3', 'h4']))
        editorial = bool(tag.find_parent('article'))
        slug_like = len(slug) >= 18 and ('-' in slug or '_' in slug)
        dated = bool(re.search(r'/20\d{2}/\d{1,2}/|\d{5,}', urlsplit(address).path))
        if selector or (len(title) >= 20 and (heading or editorial or (slug_like and dated))):
            context = tag.find_parent('article')
            stamp = context.find('time') if context else None
            add(address, title, stamp.get('datetime', '') if stamp else '')
    return list(result.values())[:300]


def discover_web(session, data, base, fetch, days=7, selector='', deadline=None):
    entries = page_entries(data, base, selector)
    soup = BeautifulSoup(data, 'html.parser')
    kind = soup.select_one('meta[property="og:type"][content="article"]')
    title = soup.find('h1')
    if kind and title:
        stamp = soup.select_one('meta[property="article:published_time"]')
        entries.insert(0, {'link': base, 'title': title.get_text(' ', strip=True), 'published': stamp.get('content', '') if stamp else '', 'discovered': True})
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    deadline = min(deadline or float('inf'), time.monotonic()+30)
    maps, visited = [], set()
    root = urljoin(base, '/robots.txt')
    try:
        if time.monotonic() < deadline:
            body, _ = fetch(session, root)
            for line in body.decode('utf-8', errors='replace').splitlines():
                if line.lower().startswith('sitemap:'):
                    address = line.split(':', 1)[1].strip()
                    if same_site(address, base):
                        maps.append(address)
    except (ValueError, OSError):
        pass
    while maps and len(visited) < 3 and time.monotonic() < deadline:
        maps.sort(key=lambda address: ('news' not in address.lower(), address))
        address = maps.pop(0)
        if address in visited:
            continue
        visited.add(address)
        try:
            body, _ = fetch(session, address)
            if len(body) > 2*1024*1024:
                continue
            document = ET.fromstring(body)
            for node in document:
                values = {field.tag.rsplit('}', 1)[-1]: field.text for field in node.iter()}
                loc = values.get('loc', '') or ''
                stamp = iso_date(values.get('publication_date') or values.get('lastmod'))
                if document.tag.endswith('sitemapindex'):
                    if same_site(loc, base) and (not stamp or stamp >= cutoff):
                        maps.append(loc)
                elif article_url(loc, base) and stamp and stamp >= cutoff:
                    entries.append({'link': loc, 'title': values.get('title') or loc.rstrip('/').rsplit('/', 1)[-1], 'published': stamp.isoformat(), 'discovered': True})
        except (ValueError, OSError, ET.ParseError):
            continue
    unique = {record['link']: record for record in entries}
    return list(unique.values())[:500]

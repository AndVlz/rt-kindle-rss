import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch

import feedparser
import requests
from types import SimpleNamespace

from extractores import cuerpo_especifico, normalizar_fuente, descubrir, temas
from hub_rss import extract_page, generate, parse_source, update_source

DOCUMENTS = [
    '<html lang="es"><body><div class="article__summary">Entradilla &amp; ciencia.</div><div class="article__text"><p>Primer párrafo con <strong>datos científicos</strong>.</p><p>Segundo párrafo completo.</p><aside>Publicidad</aside><script>anuncio()</script></div></body></html>',
    '<html lang="es"><body><div class="article__text">Texto sin etiqueta de párrafo.<br>Segunda parte con <b>énfasis</b>.<blockquote><p>Una cita incorporada.</p></blockquote></div></body></html>',
    '<html lang="es"><body><article><h1>Una investigación científica</h1><p>' + ('La investigación reúne nuevas observaciones y resultados sobre el universo. ' * 10) + '</p><p>Los especialistas presentan los resultados de su investigación y anuncian los siguientes pasos.</p></article></body></html>',
]
URL = 'https://actualidad-rt.com/actualidad/123-ciencia'


def settings(sid='medio'):
    return {'id': sid, 'name': 'Mi medio', 'urls': ['https://actualidad-rt.com/feeds/all.rss'],
            'language': 'auto', 'limit': 500, 'days': 7, 'images': False,
            'mode': 'prioritize', 'order': 'recent', 'weights': {'ciencia': 3},
            'include': [], 'exclude': [], 'keywords': {}}


class ExtractorCompatibilityTests(unittest.TestCase):

    def test_full_paragraphs_and_unwrapped_text_are_preserved(self):
        first = cuerpo_especifico(DOCUMENTS[0], URL)
        self.assertEqual(first, '<p>Entradilla &amp; ciencia.</p>\n<p>Primer párrafo con datos científicos.</p>\n<p>Segundo párrafo completo.</p>')
        second = cuerpo_especifico(DOCUMENTS[1], URL)
        self.assertEqual(second, '<p>Texto sin etiqueta de párrafo.</p>\n<p>Segunda parte con énfasis.</p>\n<p>Una cita incorporada.</p>')

    def test_homepage_and_rss_are_recognized_without_a_special_source_type(self):
        self.assertEqual(normalizar_fuente('https://actualidad-rt.com/'), 'https://actualidad-rt.com/feeds/all.rss')
        self.assertEqual(normalizar_fuente('https://actualidad.rt.com/feeds/'), 'https://actualidad.rt.com/feeds/all.rss')
        self.assertIsNone(cuerpo_especifico('<html>Original English</html>', 'https://example.org/story'))

    def test_adding_rt_as_an_ordinary_source_extracts_full_text(self):
        parsed = feedparser.FeedParserDict(feed={'language': 'es'}, entries=[{'title': 'Científicos presentan resultados', 'link': URL}])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch('hub_rss.parse_source', return_value=(parsed, settings()['urls'][0])), \
                 patch('hub_rss.descubrir_fuente', return_value=(parsed.entries, {'sources': [], 'source_warnings': []})) as discovery, \
                 patch('hub_rss.fetch', return_value=(DOCUMENTS[0].encode(), URL)):
                articles, report = update_source(settings(), root, root/'hub_data', root/'hub_data/images', None, time.monotonic()+30)
            self.assertEqual(report['new'], 1)
            self.assertIn('Segundo párrafo completo.', articles[0]['content'])
            self.assertNotIn('Publicidad', articles[0]['content'])
            self.assertTrue(discovery.called)

    def test_queue_survives_when_notes_leave_the_original_rss(self):
        entries = [{'title': f'Ciencia y resultados {index}', 'link': f'https://actualidad-rt.com/ciencias/{index}-ciencia'} for index in range(151)]
        parsed = feedparser.FeedParserDict(feed={'language': 'es'}, entries=entries)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch('hub_rss.parse_source', return_value=(parsed, settings()['urls'][0])), \
                 patch('hub_rss.descubrir_fuente', return_value=(entries, {})), \
                 patch('hub_rss.fetch', return_value=(DOCUMENTS[0].encode(), URL)):
                articles, report = update_source(settings(), root, root/'hub_data', root/'hub_data/images', None, time.monotonic()+60)
            self.assertEqual(report['queued'], 1)
            self.assertEqual(len(articles), 150)
            one = feedparser.FeedParserDict(feed={'language': 'es'}, entries=entries[:1])
            with patch('hub_rss.parse_source', return_value=(one, settings()['urls'][0])), \
                 patch('hub_rss.descubrir_fuente', return_value=(one.entries, {})), \
                 patch('hub_rss.fetch', return_value=(DOCUMENTS[0].encode(), URL)):
                articles, report = update_source(settings(), root, root/'hub_data', root/'hub_data/images', None, time.monotonic()+60)
            self.assertEqual(report['queued'], 0)
            self.assertEqual(len(articles), 151)

    def test_cached_image_bytes_survive_without_a_legacy_collector(self):
        source = settings()
        source['images'] = True
        cfg = {'version': 1, 'repository': 'AndVlz/tinta-kindle-rss', 'public_base': 'https://andvlz.github.io/tinta-kindle-rss/',
               'sources': [source], 'combined': {'limit': 100}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root/'hub_data'
            (cache/'images').mkdir(parents=True)
            image = b'unchanged prepared JPEG bytes'
            (cache/'images/foto.jpg').write_bytes(image)
            article = {'title': 'Ciencia', 'link': URL, 'date': format_datetime(datetime.now(timezone.utc)),
                       'content': '<p>El texto completo original.</p>', 'language': 'es', 'image': 'foto.jpg'}
            (cache/'medio.json').write_text(json.dumps([article]), encoding='utf-8')
            generate(cfg, root, root/'public', fetch_new=False)
            self.assertEqual((root/'public/i/foto.jpg').read_bytes(), image)
            self.assertTrue((root/'public/f/medio.xml').is_file())
            self.assertFalse((root/'public/medio.xml').exists())
            self.assertFalse((root/'article_archive.json').exists())

    def test_bad_photo_keeps_full_article_without_a_remote_image(self):
        source = settings()
        source['images'] = True
        parsed = feedparser.FeedParserDict(feed={'language': 'es'}, entries=[{'title': 'Ciencia', 'link': URL}])
        page = '<meta property="og:image" content="https://cdn.example/broken.jpg">' + DOCUMENTS[0]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch('hub_rss.parse_source', return_value=(parsed, source['urls'][0])), \
                 patch('hub_rss.descubrir_fuente', return_value=(parsed.entries, {})), \
                 patch('hub_rss.fetch', return_value=(page.encode(), URL)), \
                 patch('hub_rss.guardar_foto', side_effect=ValueError('Invalid image')):
                articles, report = update_source(source, root, root/'hub_data', root/'hub_data/images', None, time.monotonic()+30)
            self.assertEqual(len(articles), 1)
            self.assertIn('Segundo párrafo completo.', articles[0]['content'])
            self.assertNotIn('image', articles[0])
            self.assertEqual(report['images'], 0)
            self.assertEqual(len(report['source_warnings']), 1)


class Session:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        if url not in self.routes:
            raise requests.HTTPError('404')
        body = self.routes[url]
        return SimpleNamespace(content=body.encode('utf-8'), text=body, url=url)


class DiscoveryTests(unittest.TestCase):
    def test_topics_exclude_sports_and_viral_even_if_the_title_matches(self):
        self.assertEqual(temas({"link": "https://actualidad-rt.com/deportes/10-rusia", "title": "Rusia y Argentina"}), [])
        self.assertEqual(temas({"link": "https://actualidad-rt.com/viral/10-trump", "title": "Trump y el presidente"}), [])
        self.assertIn("ciencia", temas({"title": "Científicos descubren nueva galaxia", "link": "https://actualidad-rt.com/ciencias/10-galaxia"}))
        self.assertIn("latinoamerica", temas({"title": "Elecciones en Ecuador", "link": "https://actualidad-rt.com/actualidad/11-ecuador"}))

    def test_discovery_unions_feed_homepage_and_recent_sitemap_entries(self):
        base = "https://actualidad-rt.com/"
        now = datetime.now(timezone.utc).isoformat()
        old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        routes = {
            base + "feeds/": '<a href="/feeds/science.rss">Ciencia</a><a href="/feeds/sport.rss">Deportes</a>',
            base: '<a href="/actualidad/101-elecciones">Elecciones en Ecuador</a><a href="/viral/999">Viral</a>',
            base + "feeds/science.rss": '<rss><channel><item><title>Investigación espacial</title><link>https://actualidad-rt.com/ciencias/102-luna</link></item></channel></rss>',
            base + "robots.txt": "Sitemap: https://actualidad-rt.com/news-sitemap.xml",
            base + "news-sitemap.xml": f'<urlset xmlns:news="urn:news"><url><loc>{base}economia/103-banco</loc><news:news><news:title>Banco central</news:title><news:publication_date>{now}</news:publication_date></news:news></url><url><loc>{base}actualidad/104-archivo</loc><lastmod>{old}</lastmod></url></urlset>',
        }
        session = Session(routes)
        entries, report = descubrir(session, [], base + "feeds/all.rss", lambda s, u: s.get(u))
        urls = {entry["link"] for entry in entries}
        self.assertIn(base + "actualidad/101-elecciones", urls)
        self.assertIn(base + "ciencias/102-luna", urls)
        self.assertIn(base + "economia/103-banco", urls)
        self.assertNotIn(base + "actualidad/104-archivo", urls)
        self.assertNotIn(base + "feeds/sport.rss", session.calls)
        self.assertEqual(report["source_warnings"], [])


if __name__ == '__main__':
    unittest.main()

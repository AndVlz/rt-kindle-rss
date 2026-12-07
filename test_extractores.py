import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch

import feedparser

from extractores import cuerpo_especifico, normalizar_fuente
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
    def test_original_extractor_and_general_dispatcher_are_equal(self):
        from actualizar_rss import extraer_articulo
        for html in DOCUMENTS:
            self.assertEqual(extract_page(html.encode(), URL)['content'], extraer_articulo(html, URL))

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


if __name__ == '__main__':
    unittest.main()

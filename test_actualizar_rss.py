import tempfile
import unittest
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import requests

from actualizar_rss import CONTENT_NS, extraer_articulo, generar_rss, generar_xml, leer_feed


ARTICLE = """<html><body><nav>Menú que no debe aparecer</nav>
<div class="article__summary">Esta es la entradilla.</div>
<div class="article__text"><p>Primer párrafo del cuerpo completo.</p>
<p>Segundo párrafo con <strong>información adicional</strong> y signos &amp; tildes.</p>
<aside>Publicidad</aside><script>alert('no')</script></div></body></html>"""


class Response:
    def __init__(self, text, url):
        self.content = text.encode("utf-8")
        self.text = text
        self.url = url
        self.encoding = "utf-8"

    def raise_for_status(self):
        pass


class Session:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        result = self.routes.get(url, requests.HTTPError("404"))
        if isinstance(result, Exception):
            raise result
        return Response(result, url)


def feed(count):
    items = "".join(
        f"<item><title>Noticia {i}</title><link>https://actualidad-rt.com/actualidad/{i}</link>"
        "<description>Solo resumen</description></item>" for i in range(count)
    )
    return f"<rss version='2.0'><channel><title>RT</title>{items}</channel></rss>"


class RSSFullTextTests(unittest.TestCase):
    def test_body_includes_all_paragraphs_and_omits_navigation(self):
        content = extraer_articulo(ARTICLE, "https://actualidad-rt.com/actualidad/1")
        self.assertIn("entradilla", content)
        self.assertIn("Primer párrafo", content)
        self.assertIn("Segundo párrafo", content)
        self.assertIn("&amp;", content)
        self.assertNotIn("Publicidad", content)
        self.assertNotIn("alert", content)
        self.assertNotIn("Menú", content)

    def test_feed_fallback_rejects_homepage_and_empty_rss(self):
        session = Session({"https://a": "<html><body>Portada</body></html>",
                           "https://b": feed(0), "https://c": feed(1)})
        entries, url = leer_feed(session, ["https://a", "https://b", "https://c"])
        self.assertEqual(len(entries), 1)
        self.assertEqual(url, "https://c")

    def test_unwrapped_article_text_is_not_lost_when_embed_has_paragraphs(self):
        html = """<div class='article__text'>Texto inicial sin etiqueta p.<br>
        Segundo párrafo con <strong>contenido importante</strong>.<br>
        <blockquote><p>Texto de un tuit incrustado.</p></blockquote></div>"""
        content = extraer_articulo(html, "https://actualidad-rt.com/viral/1")
        self.assertIn("Texto inicial sin etiqueta p.", content)
        self.assertIn("Segundo párrafo con contenido importante.", content)
        self.assertEqual(content.count("Texto de un tuit"), 1)

    def test_all_entries_are_published_and_cached_not_only_twenty(self):
        source = "https://actualidad-rt.com/feeds/all.rss"
        routes = {source: feed(25)}
        routes.update({f"https://actualidad-rt.com/actualidad/{i}": ARTICLE for i in range(25)})
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "rt.xml"
            report = generar_rss(Session(routes), output, [source], delay=0)
            self.assertEqual(report["complete_in_current_feed"], 25)
            items = ET.parse(output).findall("./channel/item")
            self.assertEqual(len(items), 25)
            self.assertIn("Segundo párrafo", items[0].findtext(f"{{{CONTENT_NS}}}encoded"))
            self.assertEqual(items[0].findtext("description"), items[0].findtext(f"{{{CONTENT_NS}}}encoded"))
            # Todas las notas ya procesadas se reutilizan sin consultar sus páginas.
            cached_session = Session({source: feed(25)})
            generar_rss(cached_session, output, [source], delay=0)
            self.assertEqual(cached_session.calls, [source])
            # El feed solo muestra una nota; las otras se conservan siete días.
            generar_rss(Session({source: feed(1)}), output, [source], delay=0)
            self.assertEqual(len(ET.parse(output).findall("./channel/item")), 25)

    def test_total_failure_preserves_existing_output(self):
        source = "https://actualidad-rt.com/feeds/all.rss"
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "rt.xml"
            original = b"<rss><channel><title>Anterior</title></channel></rss>"
            output.write_bytes(original)
            with self.assertRaises(RuntimeError):
                generar_rss(Session({source: feed(1)}), output, [source], delay=0)
            self.assertEqual(output.read_bytes(), original)

    def test_partial_failure_is_reported_without_summary_substitution(self):
        source = "https://actualidad-rt.com/feeds/all.rss"
        session = Session({source: feed(2), "https://actualidad-rt.com/actualidad/0": ARTICLE})
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "rt.xml"
            with patch("builtins.print"):
                report = generar_rss(session, output, [source], delay=0)
            self.assertEqual(len(report["pending"]), 1)
            self.assertEqual(len(ET.parse(output).findall("./channel/item")), 1)
            self.assertNotIn("Solo resumen", output.read_text(encoding="utf-8"))

    def test_unknown_layout_uses_extractor_not_rss_summary(self):
        with patch("actualizar_rss.trafilatura.extract", return_value="Texto extraído del cuerpo"):
            content = extraer_articulo("<html><main>Texto</main></html>", "https://example.com")
            self.assertEqual(content, "<p>Texto extraído del cuerpo</p>")

    def test_xml_escapes_titles_links_and_literal_cdata_closing(self):
        now = datetime.now(timezone.utc)
        article = {"title": "A & B < C", "link": "https://example.com/?a=1&b=2",
                   "date": format_datetime(now), "content": "<p>Texto ]]> &amp; válido</p>"}
        root = ET.fromstring(generar_xml([article], now))
        self.assertEqual(root.findtext("./channel/item/title"), article["title"])
        self.assertEqual(root.findtext(f"./channel/item/{{{CONTENT_NS}}}encoded"), article["content"])


if __name__ == "__main__":
    unittest.main()

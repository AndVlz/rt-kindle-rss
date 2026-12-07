import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from PIL import Image

from actualizar_rss import CONTENT_NS, generar_rss
from fuentes_rt import descubrir, temas
from imagenes_seguras import MAX_OUTPUT, convertir_jpeg, foto_editorial, guardar_foto
from test_actualizar_rss import ARTICLE, Response, Session


def picture_bytes(size=(1600, 1200), fmt="PNG"):
    stream = BytesIO()
    Image.new("RGBA", size, (20, 100, 180, 180)).save(stream, fmt)
    return stream.getvalue()


class ImageResponse:
    def __init__(self, data, content_type="image/png", declared_size=None):
        self.data = data
        self.headers = {"Content-Type": content_type}
        if declared_size is not None:
            self.headers["Content-Length"] = str(declared_size)
        self.closed = False

    def raise_for_status(self):
        pass

    def iter_content(self, size):
        yield self.data

    def close(self):
        self.closed = True


class PhotoSession:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        return self.response


class SmallImageTests(unittest.TestCase):
    def test_output_is_real_small_grayscale_baseline_jpeg(self):
        result = convertir_jpeg(picture_bytes())
        self.assertLessEqual(len(result), MAX_OUTPUT)
        with Image.open(BytesIO(result)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.mode, "L")
            self.assertLessEqual(image.width, 600)
            self.assertLessEqual(image.height, 800)
            self.assertFalse(image.info.get("progressive"))
            self.assertNotIn("exif", image.info)

    def test_html_and_huge_dimensions_are_rejected(self):
        with self.assertRaises(ValueError):
            convertir_jpeg(b"<html>Error del CDN</html>")
        with self.assertRaises(ValueError):
            convertir_jpeg(picture_bytes((4000, 3100)))

    def test_only_editorial_metadata_not_banners_or_tracking_images(self):
        html = '<img src="https://ads.example/banner.jpg"><img src="https://ads.example/pixel.gif">'
        self.assertIsNone(foto_editorial(html, "https://actualidad-rt.com/actualidad/1"))
        html += '<meta property="og:image" content="https://media.example/editorial.png">'
        self.assertEqual(foto_editorial(html, "https://actualidad-rt.com/actualidad/1"), "https://media.example/editorial.png")

    def test_mislabeled_html_is_not_written_and_stream_is_closed(self):
        response = ImageResponse(b"<html>anuncio</html>", content_type="text/html")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                guardar_foto(PhotoSession(response), "https://cdn.example/image.jpg", directory)
            self.assertEqual(list(Path(directory).iterdir()), [])
            self.assertTrue(response.closed)

    def test_cache_contains_only_jpeg_and_avoids_repeated_download(self):
        response = ImageResponse(picture_bytes())
        session = PhotoSession(response)
        with tempfile.TemporaryDirectory() as directory:
            filename = guardar_foto(session, "https://cdn.example/photo.php", directory)
            self.assertTrue(filename.endswith(".jpg"))
            self.assertEqual(filename, guardar_foto(session, "https://cdn.example/photo.php", directory))
            self.assertEqual(session.calls, 1)
            with Image.open(Path(directory) / filename) as image:
                self.assertEqual(image.format, "JPEG")


class CoverageTests(unittest.TestCase):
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

    def test_complete_pipeline_keeps_text_feed_clean_and_builds_image_feed(self):
        source = "https://actualidad-rt.com/feeds/all.rss"
        page_url = "https://actualidad-rt.com/actualidad/100-elecciones"
        xml = f'<rss><channel><item><title>Elecciones en Ecuador</title><link>{page_url}</link></item></channel></rss>'
        page = '<meta property="og:image" content="https://cdn.example/foto.png">' + ARTICLE
        options = {"topics": ["politica", "latinoamerica"], "images": True, "discover_sources": False,
                   "items_per_output": 100, "public_base": "https://raw.githubusercontent.com/AndVlz/rt-kindle-rss/main/"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "rt.xml"

            def save_photo(session, url, image_dir):
                image_dir.mkdir(exist_ok=True)
                (image_dir / "photo.jpg").write_bytes(convertir_jpeg(picture_bytes()))
                return "photo.jpg"

            with patch("imagenes_seguras.guardar_foto", side_effect=save_photo):
                report = generar_rss(Session({source: xml, page_url: page}), output, [source], delay=0, options=options)
            self.assertEqual(report["images_ready"], 1)
            plain = ET.parse(output).findtext(f"./channel/item/{{{CONTENT_NS}}}encoded")
            self.assertNotIn("<img", plain)
            with_images = ET.parse(output.with_name("rt_imagenes.xml")).findtext(f"./channel/item/{{{CONTENT_NS}}}encoded")
            self.assertEqual(with_images.count("<img"), 1)
            self.assertIn("/images/photo.jpg", with_images)
            self.assertNotIn("cdn.example", with_images)
            self.assertIn("Segundo párrafo", with_images)
            self.assertTrue((Path(directory) / "feeds/politica.xml").exists())
            self.assertEqual(len(json.loads((Path(directory) / "article_archive.json").read_text())), 1)
            # No se vuelven a descargar página ni imagen una vez verificadas.
            cached = Session({source: xml})
            generar_rss(cached, output, [source], delay=0, options=options)
            self.assertEqual(cached.calls, [source])

    def test_bad_image_keeps_article_text_and_reports_failure(self):
        source = "https://actualidad-rt.com/feeds/all.rss"
        link = "https://actualidad-rt.com/actualidad/200-politica"
        xml = f'<rss><channel><item><title>El presidente anuncia elecciones</title><link>{link}</link></item></channel></rss>'
        page = '<meta property="og:image" content="https://cdn.example/broken.jpg">' + ARTICLE
        options = {"topics": ["politica"], "images": True}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "rt.xml"
            with patch("imagenes_seguras.guardar_foto", side_effect=ValueError("Respuesta HTML")):
                report = generar_rss(Session({source: xml, link: page}), output, [source], delay=0, options=options)
            self.assertEqual(report["published_articles"], 1)
            self.assertEqual(len(report["image_failures"]), 1)
            self.assertIn("Segundo párrafo", output.read_text(encoding="utf-8"))
            self.assertNotIn("broken.jpg", output.with_name("rt_imagenes.xml").read_text(encoding="utf-8"))

    def test_large_archive_is_split_into_small_feeds_without_losing_notes(self):
        source = "https://actualidad-rt.com/feeds/all.rss"
        now = datetime.now(timezone.utc)
        articles = [{"title": f"El presidente anuncia la medida {i}", "link": f"https://actualidad-rt.com/actualidad/{i}-politica",
                     "date": format_datetime(now), "content": "<p>Texto completo</p>", "topics": ["politica"]} for i in range(110)]
        xml = f'<rss><channel><item><title>{articles[0]["title"]}</title><link>{articles[0]["link"]}</link></item></channel></rss>'
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "rt.xml"
            (Path(directory) / "article_archive.json").write_text(json.dumps(articles), encoding="utf-8")
            report = generar_rss(Session({source: xml}), output, [source], delay=0, options={"topics": ["politica"], "images": False})
            self.assertEqual(report["published_articles"], 110)
            self.assertEqual(len(ET.parse(output).findall("./channel/item")), 100)
            parts = list((Path(directory) / "archivo").glob("*.xml"))
            counts = [len(ET.parse(path).findall("./channel/item")) for path in parts]
            self.assertEqual(sum(counts), 110)
            self.assertTrue(all(count <= 100 for count in counts))

    def test_queue_survives_when_a_note_leaves_the_original_feed(self):
        source = "https://actualidad-rt.com/feeds/all.rss"
        links = [f"https://actualidad-rt.com/actualidad/{i}-politica" for i in (300, 301)]
        items = [f'<item><title>El presidente presenta la medida {i}</title><link>{link}</link></item>' for i, link in enumerate(links)]
        options = {"topics": ["politica"], "images": False, "max_new_articles": 1}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "rt.xml"
            first = '<rss><channel>' + ''.join(items) + '</channel></rss>'
            report = generar_rss(Session({source: first, links[0]: ARTICLE}), output, [source], delay=0, options=options)
            self.assertEqual(report["queued"], 1)
            second = '<rss><channel>' + items[0] + '</channel></rss>'
            report = generar_rss(Session({source: second, links[1]: ARTICLE}), output, [source], delay=0, options=options)
            self.assertEqual(report["published_articles"], 2)
            self.assertEqual(report["queued"], 0)
            self.assertEqual(report["complete_in_current_feed"], 1)


if __name__ == "__main__":
    unittest.main()

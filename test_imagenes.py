import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from PIL import Image
from imagenes_seguras import MAX_OUTPUT, convertir_jpeg, foto_editorial, guardar_foto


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

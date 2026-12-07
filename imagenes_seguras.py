"""Preparar una foto editorial pequeña; nunca enviar la imagen original al Kindle."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_DOWNLOAD = 5 * 1024 * 1024
MAX_PIXELS = 12_000_000
MAX_OUTPUT = 100 * 1024
MAX_SIZE = (600, 800)


def foto_editorial(html, page_url):
    """Solo metadatos editoriales: no rastrear <img>, banners ni anuncios."""
    soup = BeautifulSoup(html, "html.parser")
    for selector in ("meta[property='og:image']", "meta[name='twitter:image']"):
        tag = soup.select_one(selector)
        value = tag.get("content", "").strip() if tag else ""
        if value:
            url = urljoin(page_url, value)
            if urlsplit(url).scheme == "https":
                return url
    return None


def convertir_jpeg(data):
    if not data or len(data) > MAX_DOWNLOAD:
        raise ValueError("Imagen vacía o mayor de 5 MiB")
    try:
        with Image.open(BytesIO(data)) as original:
            if original.width * original.height > MAX_PIXELS:
                raise ValueError("La imagen supera 12 megapíxeles")
            # Un solo fotograma; no conservar animación ni metadatos del original.
            original.seek(0)
            image = ImageOps.exif_transpose(original)
            image.thumbnail(MAX_SIZE, Image.Resampling.LANCZOS)
            if "A" in image.getbands() or "transparency" in image.info:
                rgba = image.convert("RGBA")
                background = Image.new("RGBA", rgba.size, "white")
                image = Image.alpha_composite(background, rgba).convert("L")
            else:
                image = image.convert("L")
            for quality in (65, 50, 35):
                target = BytesIO()
                image.save(target, "JPEG", quality=quality, optimize=True, progressive=False)
                if target.tell() <= MAX_OUTPUT:
                    return target.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("No es una imagen válida y compatible") from exc
    raise ValueError("No se pudo reducir la imagen a 100 KiB")


def guardar_foto(session, url, directory):
    if urlsplit(url).scheme != "https":
        raise ValueError("La foto debe utilizar HTTPS")
    filename = sha256(("jpeg600-v1:" + url).encode()).hexdigest()[:24] + ".jpg"
    directory = Path(directory)
    target = directory / filename
    if target.exists():
        return filename
    response = session.get(url, stream=True, timeout=(10, 25))
    try:
        response.raise_for_status()
        if not response.headers.get("Content-Type", "").lower().startswith("image/"):
            raise ValueError("El servidor no devolvió una imagen")
        if int(response.headers.get("Content-Length") or 0) > MAX_DOWNLOAD:
            raise ValueError("La descarga supera 5 MiB")
        data = bytearray()
        for chunk in response.iter_content(64 * 1024):
            data.extend(chunk)
            if len(data) > MAX_DOWNLOAD:
                raise ValueError("La descarga supera 5 MiB")
        jpeg = convertir_jpeg(bytes(data))
    finally:
        response.close()
    directory.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_bytes(jpeg)
    temporary.replace(target)
    return filename

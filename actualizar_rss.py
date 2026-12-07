import feedparser
import trafilatura
import requests
from xml.sax.saxutils import escape
from datetime import datetime, timezone

FEED_URL = "https://actualidad-rt.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

def generar_rss():
    resp = requests.get(FEED_URL, headers=HEADERS, timeout=20)
    feed = feedparser.parse(resp.content)
    
    items_xml = []
    # Procesa las 20 noticias más recientes para mantener el archivo ligero en el Kindle
    for entry in feed.entries[:20]:
        titulo = escape(entry.get("title", "Sin título"))
        link = escape(entry.get("link", ""))
        pub_date = escape(entry.get("published", datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")))
        
        # Extrae el texto completo del artículo
        texto_completo = ""
        try:
            art_resp = requests.get(entry.link, headers=HEADERS, timeout=15)
            extraido = trafilatura.extract(art_resp.text, include_comments=False, include_tables=False)
            if extraido:
                parrafos = [f"<p>{escape(p.strip())}</p>" for p in extraido.split("\n") if p.strip()]
                texto_completo = "\n".join(parrafos)
        except Exception:
            pass
            
        # Si falla la extracción de la web, usa el resumen limpio sin imágenes
        if not texto_completo:
            resumen = entry.get("summary", "")
            texto_completo = f"<p>{escape(trafilatura.extract(resumen) or 'Sin contenido disponible.')}</p>"

        item = f"""    <item>
        <title>{titulo}</title>
        <link>{link}</link>
        <guid>{link}</guid>
        <pubDate>{pub_date}</pubDate>
        <description><![CDATA[{texto_completo}]]></description>
    </item>"""
        items_xml.append(item)

    rss_final = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
    <title>RT en Español (Completo)</title>
    <link>https://actualidad-rt.com</link>
    <description>Noticias completas limpias para Kindle</description>
    <language>es</language>
{chr(10).join(items_xml)}
</channel>
</rss>"""

    with open("rt.xml", "w", encoding="utf-8") as f:
        f.write(rss_final)

if __name__ == "__main__":
    generar_rss()

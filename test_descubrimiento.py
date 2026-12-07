import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from descubrimiento import discover_web, page_entries
from hub_rss import parse_source


class WebDiscoveryTests(unittest.TestCase):
    def test_page_without_rss_finds_editorial_links_and_ignores_navigation_and_ads(self):
        html = '''<html lang="de"><body><nav><h2><a href="/about/team-and-history">Our company team and history</a></h2></nav>
        <main><article><h2><a href="/science/new-observations-of-the-universe">Neue Beobachtungen des Universums</a></h2><time datetime="2026-12-07T10:00:00Z"></time></article>
        <h2><a href="/politics/new-policy-proposal">Ein neuer politischer Vorschlag</a></h2>
        <a href="https://ads.example.org/advertising/banner">External advertising link with a long title</a></main></body></html>'''
        entries = page_entries(html, 'https://example.org/news/')
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(record['link'].startswith('https://example.org/') for record in entries))
        self.assertEqual(entries[0]['title'], 'Neue Beobachtungen des Universums')
        self.assertEqual(entries[0]['published'], '2026-12-07T10:00:00Z')

    def test_custom_selector_and_structured_articles(self):
        data = {'@type': 'ItemList', 'itemListElement': [{'@type': 'ListItem', 'url': 'https://example.org/news/structured-story', 'name': 'Structured original title'}]}
        html = '<script type="application/ld+json">'+json.dumps(data)+'</script><a class="story" href="/news/another-story">Another original article</a>'
        entries = page_entries(html, 'https://example.org/', 'a.story')
        self.assertEqual(len(entries), 2)
        with self.assertRaises(ValueError):
            page_entries(html, 'https://example.org/', '[')

    def test_only_recent_dated_sitemap_entries_are_added(self):
        now = datetime.now(timezone.utc)
        recent, old = now.isoformat(), (now-timedelta(days=40)).isoformat()
        routes = {'https://example.org/robots.txt': b'Sitemap: https://example.org/news.xml',
                  'https://example.org/news.xml': f'<urlset><url><loc>https://example.org/science/new-result</loc><lastmod>{recent}</lastmod></url><url><loc>https://example.org/science/old-result</loc><lastmod>{old}</lastmod></url><url><loc>https://external.org/a</loc><lastmod>{recent}</lastmod></url><url><loc>https://example.org/undated</loc></url></urlset>'.encode()}
        entries = discover_web(None, b'<html></html>', 'https://example.org/', lambda s,u:(routes[u],u))
        self.assertEqual([entry['link'] for entry in entries], ['https://example.org/science/new-result'])

    def test_full_parse_pipeline_accepts_a_page_without_rss(self):
        body = b'<html lang="en"><main><article><h2><a href="/science/original-research-article">Original scientific research article</a></h2></article></main></html>'
        def get(session, url):
            return (b'' if url.endswith('robots.txt') else body), url
        with patch('hub_rss.fetch', side_effect=get):
            parsed, url = parse_source(None, 'https://example.org/')
        self.assertEqual(len(parsed.entries), 1)
        self.assertEqual(parsed.feed['language'], 'en')

    def test_unrecognized_page_reports_an_actionable_error(self):
        with patch('hub_rss.fetch', return_value=(b'<html><body>No news</body></html>', 'https://example.org/')):
            with self.assertRaisesRegex(ValueError, 'selector'):
                parse_source(None, 'https://example.org/')

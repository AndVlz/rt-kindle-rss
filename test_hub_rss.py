import copy
import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import feedparser
import requests

from hub_rss import CONTENT, XML, clean_url, extract_page, generate, ordered_articles, parse_source, public_url, render_rss, score_article, update_source, validate_config


def config():
    return {"version": 1, "repository": "AndVlz/tinta-kindle-rss", "branch": "main",
            "public_base": "https://andvlz.github.io/tinta-kindle-rss/",
            "combined": {"title": "Todos", "limit": 100, "order": "recent"}, "sources": [source()]}


def source():
    return {"id": "example", "name": "Original English", "enabled": True, "kind": "web",
            "urls": ["https://example.org/feed.xml"], "language": "auto", "limit": 100, "days": 7,
            "images": False, "mode": "prioritize", "order": "recent",
            "weights": {"ciencia": 3, "politica": 2}, "include": [], "exclude": [], "keywords": {}}


def article(title="Original text", language="en", link="https://example.org/story"):
    return {"title": title, "language": language, "link": link, "date": format_datetime(datetime.now(timezone.utc)),
            "content": "<p>Original body — no translation.</p>", "source_name": "Example", "source_id": "example"}


class ConfigAndRankingTests(unittest.TestCase):
    def test_valid_config_and_bounds(self):
        value = config()
        self.assertIs(validate_config(value), value)
        value["sources"][0]["limit"] = 500
        validate_config(value)
        value["sources"][0]["id"] = "../escape"
        with self.assertRaises(ValueError):
            validate_config(value)

    def test_duplicate_ids_and_invalid_urls_are_rejected(self):
        value = config()
        value["sources"].append(copy.deepcopy(value["sources"][0]))
        with self.assertRaises(ValueError):
            validate_config(value)
        value = config()
        value["sources"][0]["urls"] = ["file:///etc/passwd"]
        with self.assertRaises(ValueError):
            validate_config(value)

    def test_priorities_work_in_english_spanish_french_and_japanese(self):
        s = source()
        for title in ("Scientific research in space", "Científicos presentan una investigación de ciencia", "Recherche scientifique", "科学と宇宙の研究"):
            self.assertGreater(score_article({"title": title}, s)[0], 0)
        self.assertEqual(score_article({"title": "Other subjects"}, s)[0], 0)
        s["mode"] = "only"
        self.assertIsNone(score_article({"title": "Other subjects"}, s))

    def test_custom_words_support_other_languages_and_exclusions(self):
        s = source()
        s.update({"keywords": {"العلم": 5}, "include": ["العلم"], "exclude": ["إعلان"]})
        self.assertEqual(score_article({"title": "العلم اليوم"}, s)[0], 5)
        self.assertIsNone(score_article({"title": "العلم إعلان"}, s))
        s = source()
        s["excluded_topics"] = ["deportes"]
        self.assertIsNone(score_article({"title": "Football president discusses FIFA"}, s))

    def test_relevance_and_freshness_are_distinct_orders(self):
        s = source()
        s["order"] = "relevance"
        low = article("Other subjects", link="https://example.org/low")
        high = article("Scientific research", link="https://example.org/high")
        high["date"] = format_datetime(datetime.now(timezone.utc) - timedelta(days=1))
        ordered = ordered_articles([low, high], s, datetime.now(timezone.utc))
        self.assertEqual(ordered[0]["link"], high["link"])
        s["order"] = "recent"
        ordered = ordered_articles([low, high], s, datetime.now(timezone.utc))
        self.assertEqual(ordered[0]["link"], low["link"])


class OriginalLanguageTests(unittest.TestCase):
    def test_rss_roundtrip_keeps_multilingual_text_and_correct_language(self):
        originals = [("en", "Scientific discovery", "The original English article stays in English."),
                     ("fr", "Découverte scientifique", "L’article original reste en français."),
                     ("ja", "科学のニュース", "元の記事は日本語のままです。"),
                     ("ar", "أخبار العلم", "يبقى النص الأصلي باللغة العربية.")]
        articles = []
        for index, (lang, title, text) in enumerate(originals):
            record = article(title, lang, f"https://example.org/{index}")
            record["content"] = "<p>" + text + "</p>"
            articles.append(record)
        root = ET.fromstring(render_rss(articles, "Todos", "https://example.org/", combined=True))
        self.assertIsNone(root.find("./channel/language"))
        for item, (lang, title, text) in zip(root.findall("./channel/item"), originals):
            self.assertEqual(item.get(f"{{{XML}}}lang"), lang)
            self.assertEqual(item.findtext("title"), "[Example] " + title)
            self.assertIn(text, item.findtext(f"{{{CONTENT}}}encoded"))

    def test_extraction_preserves_text_and_strips_ads_scripts_and_iframes(self):
        text = "Research explores the origins of the universe and explains new observations. " * 10
        html = f'<html lang="en"><head><meta property="og:title" content="A scientific discovery"></head><body><nav>MENU WORDS</nav><article><h1>A scientific discovery</h1><p>{text}</p><p>{text}</p></article><aside>ADVERTISING WORDS</aside><iframe src="https://ads.example"></iframe><script>TRACKER</script></body></html>'.encode()
        result = extract_page(html, "https://example.org/science", "es")
        self.assertEqual(result["language"], "en")
        self.assertIn("Research explores", result["content"])
        self.assertNotIn("ADVERTISING", result["content"])
        self.assertNotIn("TRACKER", result["content"])
        self.assertNotIn("iframe", result["content"])

    def test_editorial_photo_points_to_prepared_jpeg_only(self):
        record = article()
        record["image"] = "safe.jpg"
        data = render_rss([record], "Example", "https://andvlz.github.io/tinta-kindle-rss/")
        body = ET.fromstring(data).findtext(f"./channel/item/{{{CONTENT}}}encoded")
        self.assertEqual(body.count("<img"), 1)
        self.assertIn('/i/safe.jpg', body)
        self.assertNotIn("iframe", body)


class CollectionTests(unittest.TestCase):
    def test_published_panel_versions_assets_and_portable_program_stays_self_contained(self):
        import hashlib
        import shutil
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(Path(__file__).parent / 'web', root / 'web')
            value = config()
            value['sources'] = []
            generate(value, root, root/'public', fetch_new=False)
            index = (root/'public/index.html').read_text(encoding='utf-8')
            portable = (root/'public/Tinta-RSS.html').read_text(encoding='utf-8')
            for name in ('style.css', 'bootstrap.js', 'core.js', 'app.js'):
                version = hashlib.sha256((root/'public'/name).read_bytes()).hexdigest()[:12]
                self.assertIn('"' + name + '?v=' + version + '"', index)
                self.assertNotIn('src="' + name, portable)
            self.assertNotIn('href="style.css', portable)

    def test_discover_rss_only_from_real_alternate_link(self):
        homepage = b'<html><head><link rel="alternate" type="application/rss+xml" href="/feed.xml"></head></html>'
        rss = b'<rss><channel><title>Example</title><item><title>Original English</title><link>https://example.org/story</link></item></channel></rss>'
        with patch("hub_rss.fetch", side_effect=[(homepage, "https://example.org/"), (rss, "https://example.org/feed.xml")]):
            parsed, url = parse_source(None, "https://example.org/")
        self.assertEqual(len(parsed.entries), 1)
        self.assertEqual(url, "https://example.org/feed.xml")

    def test_fetch_failure_preserves_existing_collection(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            cache = repository / "hub_data"
            cache.mkdir()
            original = article("Scientific research")
            (cache / "example.json").write_text(json.dumps([original]), encoding="utf-8")
            with patch("hub_rss.parse_source", side_effect=requests.ConnectionError("offline")):
                selected, report = update_source(source(), repository, cache, repository / "public/i", None, time.monotonic() + 30)
            self.assertEqual(len(selected), 1)
            self.assertEqual(selected[0]["content"], original["content"])
            self.assertEqual(report["state"], "warning")

    def test_combined_deduplicates_and_uses_enabled_sources_only(self):
        value = config()
        second = copy.deepcopy(value["sources"][0])
        second.update({"id": "second", "name": "Otro medio"})
        disabled = copy.deepcopy(second)
        disabled.update({"id": "disabled", "enabled": False})
        value["sources"].extend([second, disabled])
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            record = article("Scientific research", "en")
            (repository / "hub_data").mkdir()
            for sid in ("example", "second"):
                (repository / "hub_data" / (sid + ".json")).write_text(json.dumps([record]), encoding="utf-8")
            generate(value, repository, repository / "public", fetch_new=False)
            self.assertEqual(len(ET.parse(repository / "public/todos.xml").findall("./channel/item")), 1)
            self.assertTrue((repository / "public/f/example.xml").exists())
            self.assertTrue((repository / "public/f/second.xml").exists())
            self.assertFalse((repository / "public/f/disabled.xml").exists())
            self.assertEqual(len(ET.parse(repository / "public/feeds.opml").findall("./body/outline")), 3)

    def test_tracking_parameters_are_removed_but_meaningful_query_survives(self):
        self.assertEqual(clean_url("https://example.org/story?id=4&utm_source=rss&fbclid=x"), "https://example.org/story?id=4")

    def test_private_network_targets_are_rejected(self):
        with patch("hub_rss.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaises(ValueError):
                public_url("https://example.org/")
        with self.assertRaises(ValueError):
            public_url("file:///etc/passwd")


if __name__ == "__main__":
    unittest.main()

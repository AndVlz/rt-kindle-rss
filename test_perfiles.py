import copy
import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from perfiles import with_profiles
from hub_rss import generate, validate_config, CONTENT
from test_hub_rss import config, article


class PersonalLibraryTests(unittest.TestCase):
    def test_migration_keeps_current_sources_preferences_and_links(self):
        before = config()
        after = with_profiles(before)
        self.assertEqual(after['profiles'][0]['sources'], before['sources'])
        self.assertEqual(after['profiles'][0]['combined'], before['combined'])
        self.assertEqual(after['public_base'], before['public_base'])
        self.assertIs(validate_config(after), after)

    def test_two_libraries_with_same_source_id_have_independent_collections_and_combined_feeds(self):
        value = with_profiles(config())
        second = copy.deepcopy(value['profiles'][0])
        second.update(id='persona-2', name='Persona 2')
        second['sources'][0]['name'] = 'Original Deutsch'
        second['sources'][0]['urls'] = ['https://example.org/de-feed']
        value['profiles'].append(second)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            one, two = article('Original Spanish text', 'es'), article('Original German text', 'de')
            two['link'] = 'https://example.org/german-story'
            for folder, record in [(root/'hub_data', one), (root/'hub_data/profiles/persona-2', two)]:
                folder.mkdir(parents=True, exist_ok=True)
                (folder/'example.json').write_text(json.dumps([record]), encoding='utf-8')
            reports = generate(value, root, root/'public', fetch_new=False)
            a = ET.parse(root/'public/p/principal/todos.xml').findtext('./channel/item/title')
            b = ET.parse(root/'public/p/persona-2/todos.xml').findtext('./channel/item/title')
            self.assertIn('Spanish', a)
            self.assertNotIn('German', a)
            self.assertIn('German', b)
            self.assertNotIn('Spanish', b)
            self.assertEqual((root/'public/todos.xml').read_bytes(), (root/'public/p/principal/todos.xml').read_bytes())
            self.assertTrue((root/'public/f/example.xml').is_file())
            self.assertTrue((root/'public/p/persona-2/f/example.xml').is_file())
            self.assertEqual(len(reports), 2)

    def test_duplicate_profile_ids_are_rejected(self):
        value = with_profiles(config())
        value['profiles'].append(copy.deepcopy(value['profiles'][0]))
        with self.assertRaises(ValueError):
            validate_config(value)

    def test_balanced_combined_feed_keeps_both_media_when_one_publishes_more_recent_notes(self):
        from datetime import datetime, timedelta, timezone
        from email.utils import format_datetime
        value = config()
        value['combined'].update(limit=4, balance_sources=True)
        second = copy.deepcopy(value['sources'][0])
        second.update(id='second', name='Second medium')
        value['sources'].append(second)
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root/'hub_data'
            cache.mkdir()
            recent = [article('Recent news', link=f'https://example.org/recent-{i}') for i in range(10)]
            older = [article('German news', 'de', link=f'https://example.org/german-{i}') for i in range(3)]
            for record in older:
                record['date'] = format_datetime(now-timedelta(days=1))
            (cache/'example.json').write_text(json.dumps(recent), encoding='utf-8')
            (cache/'second.json').write_text(json.dumps(older), encoding='utf-8')
            generate(value, root, root/'public', fetch_new=False)
            titles = [item.findtext('title') for item in ET.parse(root/'public/todos.xml').findall('./channel/item')]
            self.assertEqual(len(titles), 4)
            self.assertEqual(sum('German news' in title for title in titles), 2)

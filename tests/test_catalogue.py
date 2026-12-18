import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from catalogue import catalogue


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.web = Path(self.tmp.name)
        self.data = json.loads((ROOT/'web/venues.json').read_text())

    def render(self, data):
        (self.web/'venues.json').write_text(json.dumps(data))
        return catalogue(self.web, {'url':'/cinematrail/'})

    def test_unsafe_and_inconsistent_records_stop_the_build(self):
        for changes in ({'schedule':'https://example.org/'}, {'record':'javascript:alert(1)'},
                        {'history':[]}, {'history':[[2012,'A'], [1987,'B']]},
                        {'kind':'made-up'}, {'related':['Something','https://example.org/']},
                        {'id':'rio'}, {'province':'YY'}, {'status':'programme'}):
            with self.subTest(changes=changes):
                data = deepcopy(self.data)
                next(v for v in data['venues'] if v['id']=='twilight').update(changes)
                with self.assertRaises(ValueError):
                    self.render(data)

    def test_more_venues_change_directory_counts_and_metadata(self):
        more = self.data['venues']
        more.append(dict(more[0], id='example', name='<b>Example</b>', province='YT'))
        coverage, directory, meta = self.render(self.data)
        self.assertIn(f'{len(more)} venues', coverage)
        self.assertEqual(directory.count('<li>'), len(more))
        self.assertIn('&lt;b&gt;Example&lt;/b&gt;',directory)
        self.assertEqual(meta['dateModified'], self.data['reviewed'])
        self.assertEqual(meta['distribution']['contentUrl'],'https://coolcode.ca/cinematrail/venues.json')
        self.assertEqual(set(meta['isBasedOn']),{v[k] for v in more for k in ('record','schedule') if k in v})

    def test_unsupported_presets_rejected(self):
        self.data['pairs'].append(['Unknown', 'test', 'rio'])
        with self.assertRaises(ValueError):
            self.render(self.data)

import csv
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import import_survey as src


class HistoricalSurvey(unittest.TestCase):
    def test_reproduction(self):
        data = src.SOURCE.read_bytes()
        result = src.build(data)
        self.assertEqual(json.loads(src.OUTPUT.read_text()), result)
        with self.assertRaises(ValueError):
            src.build(data[:-10])
        with ZipFile(src.SOURCE) as z:
            rows = list(csv.DictReader(StringIO(z.read(src.TABLE+'.csv').decode('utf-8-sig'))))
        with self.assertRaises(ValueError):
            src.extract(rows[:10])
        with self.assertRaises(ValueError):
            src.extract(rows+rows)
        expected = [(value[:2]) for value in data_points(result)]
        self.assertEqual(expected, [v[:2] for v in data_points(src.extract(reversed(rows)))])

    def test_price_and_scale(self):
        r = src.build(src.SOURCE.read_bytes())
        self.assertEqual(r['2003/2004']['indoor']['cents'][0],745)
        self.assertEqual(r['2003/2004']['outdoor']['people'][0],1477000)
        self.assertIsNone(r['2001/2002']['indoor']['people'][0])


def data_points(result):
    for season in result.values():
        for venue in ['indoor','outdoor']:
            for key in ['cents','people']:
                yield season[venue][key]

"""Validate the past Canadian programmes without using the live API."""
import csv
import gzip
import io
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import refresh_showtimes as refresh

DAY = '2026-12-08'


def archive(rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(('country', 'showing_at', 'showtime_id', 'film_id', 'cinema_id',
                     'film_title', 'cinema_name', 'chain', 'release_year', 'billing_position'))
    for show, film, venue, start, position in rows:
        writer.writerow(('CA', DAY + 'T' + start, show, film, venue, film, venue, '', '2026', position))
    return gzip.compress(buf.getvalue().encode(), mtime=0)


class CanadaArchive(unittest.TestCase):
    def test_billing_order_duplicate_rows_parallel_screens_and_local_time(self):
        rows = [('1', 'A', 'East', '23:30:00-03:30', 2),
                ('1', 'B', 'East', '23:30:00-03:30', 1),
                ('1', 'B', 'East', '23:30:00-03:30', 1),
                ('2', 'A', 'West', '21:00:00-08:00', 1),
                ('3', 'A', 'West', '21:00:00-08:00', 1),
                ('4', 'A', 'West', '10:05:00-08:00', 1)]
        day = refresh.archive_summary(archive(rows), DAY)
        self.assertEqual(day['programmes'], [
            ['East', ['B', 'A'], ['23:30']],
            ['West', ['A'], ['10:05', '21:00', '21:00']],
        ])
        self.assertEqual((day['rows'], day['screenings'], day['filmScreenings']), (6, 4, 5))

    def test_conflicts_prevent_incorrect_pairings(self):
        base = ('1', 'A', 'East', '11:30:00-03:30', 1)
        for bad in [('1', 'B', 'West', base[3], 2),
                    ('1', 'B', 'East', '12:00:00-03:30', 2),
                    ('1', 'A', 'East', base[3], 2)]:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'Conflicting'):
                refresh.archive_summary(archive([base, bad]), DAY)

    def test_backfill_summary_only_once_and_preserve_changed_source(self):
        raw = archive([('1', 'A', 'West', '10:05:00-08:00', 1)])
        summary = refresh.archive_summary(raw, DAY)
        old = {k: v for k, v in summary.items() if k != 'programmes'}
        with tempfile.TemporaryDirectory() as temp, patch.object(refresh, 'OUT', Path(temp)), \
                patch.object(refresh, 'urlopen') as fetch:
            path = Path(temp) / 'archive' / (DAY + '.json')
            refresh.write(path, old)
            fetch.return_value = io.BytesIO(archive([('1', 'B', 'West', '10:05:00-08:00', 1)]))
            with self.assertRaisesRegex(ValueError, 'Source archive changed'):
                refresh.download_day(DAY)
            self.assertEqual(json.loads(path.read_text()), old)
            fetch.return_value = io.BytesIO(raw)
            refresh.download_day(DAY)
            self.assertEqual(json.loads(path.read_text()), summary)
            self.assertFalse(fetch.call_args.args[0].has_header('Authorization'))
            fetch.reset_mock()
            refresh.download_day(DAY)
            fetch.assert_not_called()

    def test_every_published_programme_balances_by_venue_film_and_hour(self):
        root = ROOT / 'web' / 'showtimes'
        for item in json.loads((root / 'archive-index.json').read_text())['days']:
            with self.subTest(date=item['date']):
                day = json.loads((root / 'archive' / (item['date'] + '.json')).read_text(encoding='utf8'))
                self.assertEqual(item, {k: day[k] for k in item})
                venues, films, hours = Counter(), Counter(), Counter()
                for venue, titles, times in day['programmes']:
                    self.assertTrue(times and titles)
                    self.assertEqual(len(titles), len(set(titles)))
                    self.assertEqual(times, sorted(times))
                    venues[venue] += len(times)
                    hours.update(t[:2] for t in times)
                    for film in titles:
                        films[film] += len(times)
                self.assertEqual(venues, {v['id']: v['count'] for v in day['venues']})
                self.assertEqual(films, {f['id']: f['count'] for f in day['titles']})
                self.assertEqual(hours, day['hourCounts'])
                self.assertEqual(sum(venues.values()), item['screenings'])
                self.assertEqual(sum(films.values()), item['filmScreenings'])

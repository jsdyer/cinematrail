"""Run the live collector against synthetic responses and a temporary archive."""
import io
import json
import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import refresh_showtimes as refresh


class Clock(datetime):
    @classmethod
    def now(cls, tz):
        return cls(2026, 12, 23, 4, 28, tzinfo=timezone.utc).astimezone(tz)


def response(data, cursor=None, **meta):
    stream = io.BytesIO(json.dumps({"data": data, "meta": dict(meta, next_cursor=cursor)}).encode())
    stream.headers = {"X-RateLimit-Limit": "200", "X-RateLimit-Remaining": "100"}
    return stream


class PilotSimulation(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.snapshot = self.root / "live.json"
        self.enterContext(patch.object(refresh, "OUT", self.root))
        self.enterContext(patch.object(refresh, "datetime", Clock))
        self.enterContext(patch.object(refresh.time, "sleep"))
        # Simulated captures must not look like real API usage in Actions logs.
        self.enterContext(patch("builtins.print"))
        self.enterContext(patch.dict(refresh.os.environ, SHOWTIMES_API_TOKEN="offline"))
        self.http = self.enterContext(patch.object(refresh, "urlopen"))
        self.config = {"days_ahead": 7, "max_requests_per_refresh": 65,
                       "pilot": {"latitude": 45.42, "longitude": -75.697, "radius_km": 25}}
        self.show = {"id": 1, "country": "CA", "cinema_id": 42, "film_ids": [7, 8],
                     "starts_at": "2026-12-23T01:00:00Z"}

    def test_current_catalogue_and_single_film_lookup_preserve_double_feature(self):
        refresh.write(self.root / "archive" / "2026-12-21.json", {"titles": [
            {"id": "7", "title": "Archived name"}, {"id": "8", "title": "Short"}]})
        late = dict(self.show, id=2, film_ids=[9], starts_at="2026-12-29T04:30:00Z")
        outside = dict(late, id=3, starts_at="2026-12-29T05:00:00Z", film_ids=[10])
        self.http.side_effect = [
            response([late, self.show, self.show, outside]),
            response([{"id": 42, "name": "Local Cinema"}]),
            response([{"id": 7, "title": "Updated name"}, {"id": 8, "title": "Short"}]),
            response({"id": 9, "title": "Premiere"}),
        ]
        refresh.live_refresh(self.config)
        saved = json.loads(self.snapshot.read_text())
        self.assertEqual((saved["from"], saved["through"]), ("2026-12-22", "2026-12-28"))
        self.assertEqual(saved["requests"], 4)
        self.assertEqual(urlsplit(self.http.call_args.args[0].full_url).path, "/v5/films/9")
        self.assertEqual([(s["id"], s["titles"]) for s in saved["showtimes"]],
                         [("1", ["Updated name", "Short"]), ("2", ["Premiere"])])
        self.assertEqual(saved["showtimes"][1]["startsAt"], "2026-12-28T23:30:00-05:00")

    def test_failed_metadata_lookup_keeps_last_complete_capture(self):
        previous = b'{"captured_at":"2026-12-19T04:30:00+00:00","showtimes":[]}'
        self.snapshot.write_bytes(previous)
        self.http.side_effect = [response([self.show]), response([{"id": 42, "name": "Cinema"}]),
                                 HTTPError("offline", 429, "Too Many Requests", {}, None)]
        with self.assertRaisesRegex(ValueError, "HTTP 429"):
            refresh.live_refresh(self.config)
        self.assertEqual(self.http.call_count, 3)
        self.assertEqual(self.snapshot.read_bytes(), previous)

    def test_live_titles_refresh_even_if_all_ids_are_archived(self):
        path = self.root / 'archive' / '2026-12-21.json'
        refresh.write(path, {'titles': [
            {'id': '7', 'title': 'Old title'}, {'id': '8', 'title': 'Short'}]})
        original = path.read_bytes()
        self.http.side_effect = [
            response([self.show]), response([{'id':42,'name':'Local Cinema'}]),
            response([{'id':7,'title':'Corrected'},{'id':8,'title':'Short'}], 'p2'),
            response([{'id':9,'title':'Another film'}])]
        refresh.live_refresh(self.config)
        saved = json.loads(self.snapshot.read_text())
        self.assertEqual(saved['requests'], 4)
        self.assertEqual(saved['showtimes'][0]['titles'], ['Corrected', 'Short'])
        self.assertEqual(saved['showtimes'][0]['filmIds'], ['7', '8'])
        self.assertEqual(path.read_bytes(), original)

    def test_retired_film_id_never_reuses_stale_titles_or_partial_listings(self):
        refresh.write(self.root / 'archive' / '2026-12-21.json', {'titles': [
            {'id': '7', 'title': 'Old title'}, {'id': '8', 'title': 'Short'}]})
        self.snapshot.write_bytes(b'{"showtimes":[]}')
        self.http.side_effect = [
            response([self.show]), response([{'id':42,'name':'Local Cinema'}]),
            response([{'id':8,'title':'Short'}, {'id':9,'title':'Old title'}]),
            HTTPError('offline', 404, 'Not Found', {}, None)]
        now = Clock.now(timezone.utc)
        with self.assertRaisesRegex(ValueError, 'HTTP 404'):
            refresh.refresh_if_due(self.config, now)
        self.assertEqual(self.snapshot.read_bytes(), b'{"showtimes":[]}')
        self.assertEqual(urlsplit(self.http.call_args.args[0].full_url).path, '/v5/films/7')
        self.assertEqual(refresh.active_pause(now), now+timedelta(days=1))
        self.assertEqual(self.http.call_count, 4)

    def test_ottawa_scale_capture_follows_69_showtime_and_two_film_pages(self):
        settings = json.loads(refresh.CONFIG.read_text())
        self.assertLess(2 * settings['max_requests_per_refresh'], refresh.WEEKLY_LIMIT)
        cinemas = [{'id': i, 'name': f'Cinema {i}'} for i in range(1, 13)]
        films = [{'id': i, 'title': f'Film {i}'} for i in range(1, 92)]
        shows = [dict(self.show, id=i, cinema_id=i%12+1, film_ids=[i%91+1])
                 for i in range(3413)]
        def pages(rows):
            for i in range(0, len(rows), 50):
                cursor = str(i+50) if i+50 < len(rows) else None
                yield response(rows[i:i+50], cursor, total_count=len(rows))
        self.http.side_effect = [*pages(shows), response(cinemas), *pages(films)]
        evidence = refresh.live_refresh(settings)
        self.assertEqual(evidence['by_endpoint'], dict(showtimes=69, cinemas=1, films=2))
        saved = json.loads(self.snapshot.read_text())
        self.assertEqual(len(saved['showtimes']), len(shows))
        self.assertEqual(len({x['id'] for x in saved['showtimes']}), len(shows))
        self.assertEqual(saved['requests'], 72)
        for i, call in enumerate(self.http.call_args_list[-2:]):
            url = urlsplit(call.args[0].full_url)
            query = parse_qs(url.query)
            self.assertEqual(url.path, '/v5/films')
            self.assertEqual(query['country'], ['CA'])
            self.assertEqual(query['per_page'], ['50'])
            self.assertEqual(set(query['cinema_id'][0].split(',')), {str(x['id']) for x in cinemas})
            self.assertEqual(query.get('cursor'), ['50'] if i else None)

    def test_schedule_uses_ottawa_afternoons_in_winter_and_summer(self):
        for day, utc_hour in [('2026-12-23', 18), ('2026-07-08', 17)]:
            wednesday = datetime.fromisoformat(day).replace(hour=utc_hour, tzinfo=timezone.utc)
            sunday = wednesday + timedelta(days=4)
            last = (wednesday - timedelta(days=3)).isoformat()
            self.assertFalse(refresh.live_due(wednesday - timedelta(minutes=1), last))
            self.assertTrue(refresh.live_due(wednesday, last))
            self.assertFalse(refresh.live_due(sunday - timedelta(minutes=1), wednesday.isoformat()))
            self.assertTrue(refresh.live_due(sunday, wednesday.isoformat()))
            self.assertFalse(refresh.live_due(sunday + timedelta(hours=6), sunday.isoformat()))
            self.assertTrue(refresh.live_due(sunday + timedelta(days=1), wednesday.isoformat()))
            self.assertFalse(refresh.live_due(sunday, (sunday-timedelta(hours=8)).isoformat()))

    def test_reject_truncated_or_repeated_pages(self):
        self.snapshot.write_bytes(b'{"showtimes":[]}')
        for pages in ([response([self.show], total_count=2)],
                      [response([self.show], 'p2'), response([self.show], 'p2')],
                      [response([self.show], 'p2', total_count=2),
                       response([self.show], total_count=2)]):
            self.http.side_effect = pages
            with self.assertRaisesRegex(ValueError, 'Incomplete|Repeated'):
                refresh.live_refresh(self.config)
            self.assertEqual(self.snapshot.read_bytes(), b'{"showtimes":[]}')

    def test_quota_pause_survives_watchdog_and_resumes_with_complete_capture(self):
        now=Clock.now(timezone.utc)
        prior=b'{"captured_at":"2026-12-16T04:30:00+00:00","showtimes":[]}'
        self.snapshot.write_bytes(prior)
        low = response([self.show])
        low.headers['X-RateLimit-Remaining']='11'
        self.http.side_effect=[low, response([self.show]), response([{'id':42,'name':'Local Cinema'}]),
                              response([{'id':7,'title':'Movie'}, {'id':8,'title':'Extra'}])]
        with self.assertRaises(refresh.WeeklyAllowance):
            refresh.refresh_if_due(self.config,now)
        for force in [True,False]:
            with self.assertRaisesRegex(refresh.WeeklyAllowance,'No live requests'):
                refresh.refresh_if_due(self.config,now+timedelta(hours=6),force)
        self.assertEqual(self.http.call_count,1)
        self.assertEqual(self.snapshot.read_bytes(),prior)
        refresh.refresh_if_due(self.config,now+timedelta(hours=24))
        self.assertEqual(json.loads((self.root/'pilot-status.json').read_text())['state'],'complete')
        self.assertEqual(len(json.loads(self.snapshot.read_text())['showtimes']),1)

    def test_large_set_of_new_films_still_prefers_current_titles(self):
        refresh.write(self.root / 'archive' / '2026-12-21.json', {'titles': [
            {'id': '7', 'title': 'Archived name'}]})
        self.http.side_effect = [response([dict(self.show,film_ids=[7,8,9,10,11])]),
            response([{'id':42,'name':'Local Cinema'}]),
            response([{'id':i,'title':str(i)} for i in range(7,12)])]
        refresh.live_refresh(self.config)
        saved=json.loads(self.snapshot.read_text())
        self.assertEqual(saved['showtimes'][0]['titles'],['7','8','9','10','11'])

    def test_unrelated_film_response_keeps_previous_capture(self):
        self.snapshot.write_text('previous')
        refresh.write(self.root / 'archive' / '2026-12-21.json', {'titles': [
            {'id': '7', 'title': 'Archive'}]})
        self.http.side_effect = [response([self.show]), response([{'id':42,'name':'Local Cinema'}]),
                                 response([{'id':7,'title':'Feature'}]), response({'id':9,'title':'Unrelated'})]
        with self.assertRaisesRegex(ValueError,'film ID'):
            refresh.live_refresh(self.config)
        self.assertEqual(self.snapshot.read_text(), 'previous')


    def test_weekly_balance_and_first_credit_are_saved_without_an_api_probe(self):
        now = Clock.now(timezone.utc)
        low = response([self.show])
        low.headers.update({'X-RateLimit-Remaining':'18', 'X-RateLimit-Reset':'172800'})
        self.http.return_value = low
        with self.assertRaisesRegex(refresh.WeeklyAllowance, 'remaining 18, needed 66'):
            refresh.refresh_if_due(self.config, now, force=True)
        path = self.root/'pilot-status.json'
        data = json.loads(path.read_text())
        self.assertEqual(data['state'], 'insufficient_weekly_allowance')
        self.assertEqual((data['weekly_limit'], data['weekly_remaining'], data['required_remaining']),
                         (200, 18, 66))
        self.assertEqual((data['requests'], data['by_endpoint']), (1, {'showtimes':1}))
        self.assertEqual(data['next_credit_at'], (now+timedelta(days=2)).isoformat())
        self.assertEqual(data['retry_after'], (now+timedelta(days=2, seconds=5)).isoformat())
        with self.assertRaisesRegex(refresh.WeeklyAllowance, 'No live requests'):
            refresh.refresh_if_due(self.config, now+timedelta(days=1), force=True)
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(json.loads(path.read_text()), data)
        self.assertNotIn('offline', path.read_text())
        self.assertFalse(self.snapshot.exists())

    def test_429_honours_longer_retry_after_and_keeps_the_previous_snapshot(self):
        now = Clock.now(timezone.utc)
        prior = b'{"captured_at":"2026-12-16T04:30:00+00:00","showtimes":[]}'
        self.snapshot.write_bytes(prior)
        busy = HTTPError('offline', 429, 'Too Many Requests', {
            'X-RateLimit-Limit':'200', 'X-RateLimit-Remaining':'0',
            'X-RateLimit-Reset':'3600', 'Retry-After':'100000'}, None)
        self.http.side_effect = [response([self.show]), busy]
        with self.assertRaisesRegex(refresh.WeeklyAllowance, 'HTTP 429'):
            refresh.refresh_if_due(self.config, now)
        data = json.loads((self.root/'pilot-status.json').read_text())
        self.assertEqual(data['weekly_remaining'], 0)
        self.assertEqual(data['by_endpoint'], {'showtimes':1, 'cinemas':1})
        self.assertEqual(data['retry_after'], (now+timedelta(seconds=100005)).isoformat())
        self.assertEqual(self.snapshot.read_bytes(), prior)
        self.assertEqual(self.http.call_count, 2)

    def test_per_second_429_does_not_manufacture_a_weekly_balance(self):
        now = Clock.now(timezone.utc)
        self.http.side_effect = HTTPError('offline', 429, 'Too Many Requests', {
            'X-RateLimit-Limit':'1','X-RateLimit-Remaining':'0',
            'X-RateLimit-Reset':'1','Retry-After':'1'}, None)
        with self.assertRaisesRegex(refresh.WeeklyAllowance,'HTTP 429'):
            refresh.refresh_if_due(self.config,now)
        data = json.loads((self.root/'pilot-status.json').read_text())
        self.assertEqual(data['state'],'provider_rate_limited')
        self.assertNotIn('weekly_remaining',data)
        self.assertNotIn('next_credit_at',data)

    def test_scheduled_pause_check_preserves_data_and_expires_at_boundary(self):
        now = Clock.now(timezone.utc)
        self.assertIsNone(refresh.active_pause(now))
        status = self.root / 'pilot-status.json'
        until = now + timedelta(hours=24)
        refresh.write(status, dict(state='provider_rate_limited', retry_after=until.isoformat()))
        previous = status.read_bytes()
        self.assertEqual(refresh.active_pause(until - timedelta(seconds=1)), until)
        self.assertIsNone(refresh.active_pause(until))
        self.assertEqual(status.read_bytes(), previous)
        self.assertFalse(self.snapshot.exists())
        refresh.write(status, dict(state='complete'))
        self.assertIsNone(refresh.active_pause(now))
        refresh.write(status, dict(state='provider_rate_limited', retry_after='bad time'))
        with self.assertRaises(ValueError):
            refresh.active_pause(now)
        self.http.assert_not_called()

    def test_local_manual_flags_cannot_skip_a_saved_pause(self):
        now = Clock.now(timezone.utc)
        refresh.write(self.root/'pilot-status.json', dict(
            state='insufficient_weekly_allowance', retry_after=(now+timedelta(hours=1)).isoformat()))
        for flag in ('--live-only', '--live', '--scheduled-live'):
            with self.subTest(flag=flag), patch.object(sys,'argv',['collector',flag]), \
                    patch.object(refresh,'archive_refresh'), self.assertRaisesRegex(
                        refresh.WeeklyAllowance,'No live requests'):
                refresh.main()
        self.http.assert_not_called()

    def test_cinema_metadata_can_stop_after_all_venues_are_known(self):
        now = Clock.now(timezone.utc)
        def more(rows):
            stream = io.BytesIO(json.dumps({'data':rows, 'meta':{'next_cursor':'another'}}).encode())
            stream.headers = {'X-RateLimit-Limit':'200','X-RateLimit-Remaining':'150'}
            return stream
        late = dict(self.show,id=2,film_ids=[9])
        outside = dict(late,id=3,cinema_id=99,film_ids=[10],starts_at='2026-12-29T05:00:00Z')
        self.http.side_effect = [more([self.show]), response([late,outside]),
            more([{'id':42,'name':'Theatre'}]),more([{'id':7,'title':'Featured'}]),
            response([{'id':8,'title':'Also showing'},{'id':9,'title':'Second screening'}])]
        refresh.refresh_if_due(self.config,now,force=True)
        saved = json.loads(self.snapshot.read_text())
        self.assertEqual([s['id'] for s in saved['showtimes']],['1','2'])
        self.assertEqual(saved['showtimes'][0]['titles'],['Featured','Also showing'])
        status = json.loads((self.root/'pilot-status.json').read_text())
        self.assertEqual(status['by_endpoint'],{'showtimes':2,'cinemas':1,'films':2})
        self.assertEqual(status['requests'],5)
        self.assertEqual(status['state'],'complete')
        self.assertEqual(status['weekly_remaining'],100)
        self.assertNotIn('retry_after',status)

    def test_per_capture_guard_fails_before_any_request(self):
        for invalid in (0, True, 86, 200):
            with self.subTest(limit=invalid), self.assertRaisesRegex(ValueError,'Pilot budget'):
                refresh.live_refresh(dict(self.config,max_requests_per_refresh=invalid))
        self.http.assert_not_called()

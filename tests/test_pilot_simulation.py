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
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import refresh_showtimes as refresh


class Clock(datetime):
    @classmethod
    def now(cls, tz):
        return cls(2026, 12, 23, 4, 28, tzinfo=timezone.utc).astimezone(tz)


def response(data):
    stream = io.BytesIO(json.dumps({"data": data}).encode())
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

    def test_archive_and_single_film_fallback_preserve_double_feature(self):
        refresh.write(self.root / "archive" / "2026-12-21.json", {"titles": [
            {"id": "7", "title": "Archived name"}, {"id": "8", "title": "Short"}]})
        late = dict(self.show, id=2, film_ids=[9], starts_at="2026-12-29T04:30:00Z")
        outside = dict(late, id=3, starts_at="2026-12-29T05:00:00Z", film_ids=[10])
        self.http.side_effect = [
            response([late, self.show, self.show, outside]),
            response([{"id": 42, "name": "Local Cinema"}]),
            response({"id": 9, "title": "Premiere"}),
        ]
        refresh.live_refresh(self.config)
        saved = json.loads(self.snapshot.read_text())
        self.assertEqual((saved["from"], saved["through"]), ("2026-12-22", "2026-12-28"))
        self.assertEqual(saved["requests"], 3)
        self.assertEqual(urlsplit(self.http.call_args.args[0].full_url).path, "/v5/films/9")
        self.assertEqual([(s["id"], s["titles"]) for s in saved["showtimes"]],
                         [("1", ["Archived name", "Short"]), ("2", ["Premiere"])])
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

    def test_archive_ids_avoid_large_venue_film_queries(self):
        refresh.write(self.root / 'archive' / '2026-12-21.json', {'titles': [
            {'id': '7', 'title': 'Feature'}, {'id': '8', 'title': 'Short'}]})
        self.http.side_effect = [response([self.show]), response([{'id':42,'name':'Local Cinema'}])]
        refresh.live_refresh(self.config)
        saved=json.loads(self.snapshot.read_text())
        self.assertEqual(saved['requests'], 2)
        self.assertEqual(saved['showtimes'][0]['titles'], ['Feature','Short'])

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
                                 response({'id':9,'title':'Unrelated'})]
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

    def test_lookups_stop_on_completed_metadata_but_keep_every_screening_page(self):
        now = Clock.now(timezone.utc)
        def more(rows):
            stream = io.BytesIO(json.dumps({'data':rows, 'meta':{'next_cursor':'another'}}).encode())
            stream.headers = {'X-RateLimit-Limit':'200','X-RateLimit-Remaining':'150'}
            return stream
        late = dict(self.show,id=2,film_ids=[9])
        outside = dict(late,id=3,cinema_id=99,film_ids=[10],starts_at='2026-12-29T05:00:00Z')
        self.http.side_effect = [more([self.show]), response([late,outside]),
            more([{'id':42,'name':'Theatre'}]),more([{'id':7,'title':'Featured'}]),
            more([{'id':8,'title':'Also showing'},{'id':9,'title':'Second screening'}])]
        refresh.refresh_if_due(self.config,now,force=True)
        saved = json.loads(self.snapshot.read_text())
        self.assertEqual([s['id'] for s in saved['showtimes']],['1','2'])
        self.assertEqual(saved['showtimes'][0]['titles'],['Featured','Also showing'])
        status = json.loads((self.root/'pilot-status.json').read_text())
        self.assertEqual(status['by_endpoint'],{'showtimes':2,'cinemas':1,'films':2})
        self.assertEqual(status['requests'],5)
        self.assertEqual(status['state'],'complete')
        self.assertEqual(status['weekly_remaining'],150)
        self.assertNotIn('retry_after',status)

    def test_per_capture_guard_fails_before_any_request(self):
        for invalid in (0, True, 66, 200):
            with self.subTest(limit=invalid), self.assertRaisesRegex(ValueError,'Pilot budget'):
                refresh.live_refresh(dict(self.config,max_requests_per_refresh=invalid))
        self.http.assert_not_called()

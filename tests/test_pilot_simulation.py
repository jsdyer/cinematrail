"""Run the live collector against synthetic responses and a temporary archive."""
import io
import json
import sys
import unittest
from datetime import datetime, timezone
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
            response([{"id": 7, "title": "Feature"}]),
            response({"id": 9, "title": "Premiere"}),
        ]
        refresh.live_refresh(self.config)
        saved = json.loads(self.snapshot.read_text())
        self.assertEqual((saved["from"], saved["through"]), ("2026-12-22", "2026-12-28"))
        self.assertEqual(saved["requests"], 4)
        self.assertEqual(urlsplit(self.http.call_args.args[0].full_url).path, "/v5/films/9")
        self.assertEqual([(s["id"], s["titles"]) for s in saved["showtimes"]],
                         [("1", ["Feature", "Short"]), ("2", ["Premiere"])])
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

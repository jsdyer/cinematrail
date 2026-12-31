"""Exercise Free-plan budgets without calling Showtimes API."""
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import refresh_showtimes as refresh


def page(data, remaining, cursor=None, limit=200):
    body = io.BytesIO(json.dumps({"data": data, "meta": {"next_cursor": cursor}}).encode())
    body.headers = {"X-RateLimit-Limit": str(limit), "X-RateLimit-Remaining": str(remaining)}
    return body


class PilotRequests(unittest.TestCase):
    def setUp(self):
        self.geo = {"country": "CA", "latitude": 45.42, "longitude": -75.697, "radius_km": 25}
        self.client = refresh.Client("test-only", 65)

    @patch.object(refresh.time, "sleep")
    @patch.object(refresh, "urlopen")
    def test_filtered_metadata_and_pagination(self, open_url, sleep):
        open_url.side_effect = [
            page([{"id": 12}, {"id": 25}, {"id": 36}], 143),
            page([{"id": 1, "title": "Feature"}], 142, "next page"),
            page([{"id": 2, "name": "Short"}], 141),
        ]
        venues, titles = refresh.pilot_metadata(
            self.client, self.geo, [{"cinema_id": n} for n in [25, 12, 25]]
        )
        self.assertEqual(titles, {"1": "Feature", "2": "Short"})
        self.assertIn("25", venues)
        calls = [urlsplit(c.args[0].full_url) for c in open_url.call_args_list]
        self.assertEqual([c.path for c in calls], ["/v5/cinemas", "/v5/films", "/v5/films"])
        self.assertEqual(parse_qs(calls[0].query), {k: [str(v)] for k, v in dict(self.geo, per_page=50).items()})
        for call in calls[1:]:
            params = parse_qs(call.query)
            self.assertEqual(params["cinema_id"], ["12,25"])
            self.assertEqual(params["country"], ["CA"])
            self.assertEqual(params["per_page"], ["50"])
        self.assertEqual(parse_qs(calls[2].query)["cursor"], ["next page"])
        self.assertEqual(self.client.by_endpoint, {"cinemas": 1, "films": 2})
        self.assertEqual(sleep.call_count, 2)
        sleep.assert_called_with(1.1)

    def test_larger_pilot_groups_ids_and_fails_on_missing_cinema(self):
        client = Mock()
        shows = [{"cinema_id": v} for v in range(1, 52)]
        venues = [{"id": v} for v in range(1, 52)]
        client.pages.side_effect = [venues, [], []]
        refresh.pilot_metadata(client, self.geo, shows)
        groups = [call.args[1]["cinema_id"].split(",") for call in client.pages.call_args_list[1:]]
        self.assertEqual(list(map(len, groups)), [50, 1])
        self.assertEqual(set(groups[0] + groups[1]), {str(n) for n in range(1, 52)})
        client.pages.side_effect = [venues[:-1]]
        with self.assertRaisesRegex(ValueError, 'Missing pilot cinema'):
            refresh.pilot_metadata(client, self.geo, shows)

    @patch.object(refresh, "urlopen")
    def test_low_weekly_quota_stops_after_first_real_page(self, open_url):
        open_url.return_value = page([{"id": 7}], 65, "would cost another request")
        with self.assertRaisesRegex(ValueError, "weekly allowance"):
            self.client.pages("showtimes", self.geo)
        self.assertEqual(open_url.call_count, 1)
        self.assertEqual(self.client.calls, 1)

    @patch.object(refresh.time, "sleep")
    @patch.object(refresh, "urlopen")
    def test_budget_includes_first_request_and_reserve(self, open_url, sleep):
        open_url.side_effect = [page([], 66), page([], 65)]
        self.client.pages("showtimes", self.geo)
        self.client.pages("cinemas", self.geo)
        self.assertEqual(open_url.call_count, 2)

    @patch.object(refresh, "urlopen")
    def test_second_limit_never_treated_as_weekly_and_per_run_cap_still_applies(self, open_url):
        open_url.return_value = page([{"id":1}], 0, "more", limit=1)
        client = refresh.Client("test-only", 1)
        with self.assertRaisesRegex(ValueError, 'request budget'):
            client.pages("showtimes", self.geo)
        self.assertEqual(open_url.call_count, 1)
        self.assertIsNone(client.remaining)

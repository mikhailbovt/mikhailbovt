"""Behaviour tests for ReadmeOS data semantics, using no network."""
import copy
import io
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from readmeos import stats


NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def repository(name, **overrides):
    result = {"name": name, "owner": {"login": "octocat"}, "private": False,
              "visibility": "public", "stargazers_count": 3, "forks_count": 1,
              "fork": False, "archived": False, "description": None, "language": "Python",
              "updated_at": "2026-12-27T12:00:00Z"}
    result.update(overrides)
    return result


def minimal_snapshot():
    return {"schema_version": 1, "username": "octocat", "fetched_at": NOW.isoformat(),
            "source": "github", "profile": {"name": "Octocat"}, "repositories": [],
            "totals": {"public_repos": 0, "stars_received": 0, "followers": 1, "following": 0},
            "languages": [], "contributions": stats.empty_contributions(), "warnings": []}


class RepositoryTests(unittest.TestCase):
    def test_paginates_and_filters_private_and_nonowned_repositories(self):
        page1 = [repository(f"repo-{i}") for i in range(100)]
        page2 = [repository("last"), repository("secret", private=True),
                 repository("someone-else", owner={"login": "other"})]
        with patch.object(stats, "_json", side_effect=[page1, page2]) as request:
            result = stats._public_repositories("octocat", "secret-token")
        self.assertEqual(len(result), 101)
        self.assertIn("page=2", request.call_args_list[1].args[0])
        self.assertNotIn("secret", {row["name"] for row in result})

    def test_star_totals_are_received_stars_and_counts_use_paginated_results(self):
        profile = {"login": "octocat", "followers": 10, "following": 4, "public_repos": 999,
                   "name": "Mona", "bio": "", "avatar_url": "https://example.invalid/avatar"}
        repos = [{"name": "a", "stars": 5, "fork": False, "archived": False},
                 {"name": "b", "stars": 7, "fork": True, "archived": False}]
        with patch.object(stats, "_json", return_value=profile), \
             patch.object(stats, "_public_repositories", return_value=repos), \
             patch.object(stats, "_languages", return_value=([], {"complete": True})), \
             patch.object(stats, "_public_contributions", side_effect=stats.StatsError("offline")):
            result = stats.fetch_stats("octocat", now=NOW)
        self.assertEqual(result["totals"]["public_repos"], 2)
        self.assertEqual(result["totals"]["stars_received"], 12)
        self.assertIsNone(result["contributions"]["total"])
        self.assertFalse(result["contributions"]["available"])

    def test_languages_exclude_forks_and_archives_and_measure_bytes(self):
        repos = [{"name": "a", "fork": False, "archived": False},
                 {"name": "b", "fork": False, "archived": False},
                 {"name": "fork", "fork": True, "archived": False},
                 {"name": "archive", "fork": False, "archived": True}]
        with patch.object(stats, "_json", side_effect=[{"Python": 30, "Go": 10}, {"Python": 10}]) as request:
            languages, coverage = stats._languages("octocat", repos, None)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(languages[0], {"name": "Python", "bytes": 40, "percent": 80.0})
        self.assertTrue(coverage["complete"])

    def test_partial_language_fetch_does_not_claim_a_complete_distribution(self):
        repos = [{"name": "a", "fork": False, "archived": False},
                 {"name": "b", "fork": False, "archived": False}]
        with patch.object(stats, "_json", side_effect=[{"Python": 30}, stats.StatsError("rate limit")]):
            languages, coverage = stats._languages("octocat", repos, None)
        self.assertEqual(languages, [])
        self.assertEqual(coverage, {"eligible_repositories": 2, "measured_repositories": 1, "complete": False})


class CalendarTests(unittest.TestCase):
    def calendar(self, counts, start=date(2026, 12, 24)):
        return [{"date": (start + timedelta(days=i)).isoformat(), "count": count,
                 "level": 1 if count else 0} for i, count in enumerate(counts)]

    def test_current_streak_allows_today_to_be_unfinished(self):
        result = stats.summarise_contributions(self.calendar([1, 0, 2, 3, 0]), NOW.date(), "test")
        self.assertEqual(result["current_streak"], 2)
        self.assertEqual(result["longest_streak"], 2)
        self.assertEqual(result["active_days"], 3)
        self.assertEqual(result["total"], 6)

    def test_yesterday_zero_breaks_streak_and_historical_data_is_not_current(self):
        self.assertEqual(stats.summarise_contributions(self.calendar([2, 2, 0, 0, 0]), NOW.date(), "test")["current_streak"], 0)
        self.assertEqual(stats.summarise_contributions(self.calendar([2, 2]), NOW.date(), "test")["current_streak"], 0)

    def test_missing_dates_are_not_invented_as_zero(self):
        days = self.calendar([2, 0, 2])
        del days[1]
        with self.assertRaisesRegex(stats.StatsError, "incomplete"):
            stats.summarise_contributions(days, NOW.date(), "test")

    def test_modern_calendar_reads_tooltip_counts_not_colour_levels(self):
        html = '''<td id="d1" data-date="2026-12-27" data-level="4"></td>
        <td id="d2" data-date="2026-12-28" data-level="0"></td>
        <tool-tip for="d1">1,234 contributions on December 27th.</tool-tip>
        <tool-tip for="d2">No contributions on December 28th.</tool-tip>'''
        days = stats.parse_public_calendar(html, date(2026, 12, 27), NOW.date())
        self.assertEqual([day["count"] for day in days], [1234, 0])
        self.assertEqual(days[0]["level"], 4)

    def test_legacy_calendar_and_unknown_format(self):
        html = '<rect data-date="2026-12-28" data-level="2" data-count="12"/>'
        self.assertEqual(stats.parse_public_calendar(html, NOW.date(), NOW.date())[0]["count"], 12)
        with self.assertRaisesRegex(stats.StatsError, "count format changed"):
            stats.parse_public_calendar(html.replace(' data-count="12"', ""), NOW.date(), NOW.date())

    def test_public_calendar_never_receives_token(self):
        with patch.object(stats, "_request", return_value=(b"<html></html>", {})) as request:
            with self.assertRaises(stats.StatsError):
                stats._public_contributions("octocat", NOW)
        self.assertNotIn("token", request.call_args.kwargs)

    def test_public_calendar_preserves_githubs_rolling_window_without_query_parameters(self):
        start = NOW.date() - timedelta(days=365)
        html = "".join(f'<td data-date="{start + timedelta(days=i)}" data-count="1" data-level="1"></td>' for i in range(366))
        with patch.object(stats, "_request", return_value=(html.encode(), {})) as request:
            calendar = stats._public_contributions("octocat", NOW)
        self.assertEqual(request.call_args.args[0], "https://github.com/users/octocat/contributions")
        self.assertEqual(calendar["total"], 366)
        self.assertEqual(calendar["from"], start.isoformat())


class SnapshotTests(unittest.TestCase):
    def test_round_trip_cache_keeps_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            original = minimal_snapshot()
            stats.save_snapshot(path, original)
            loaded = stats.load_snapshot(path, "Octocat")
            self.assertEqual(loaded["source"], "cache")
            self.assertEqual(loaded["fetched_at"], original["fetched_at"])

    def test_cache_rejects_another_username_and_secret_fields(self):
        data = minimal_snapshot()
        with self.assertRaisesRegex(stats.StatsError, "different GitHub user"):
            stats._validate_snapshot(data, "other")
        data["token"] = "must-not-be-saved"
        with self.assertRaisesRegex(stats.StatsError, "Credentials"):
            stats._validate_snapshot(data, "octocat")

    def test_unavailable_is_not_a_zero_calendar(self):
        data = minimal_snapshot()
        data["contributions"]["total"] = 0
        with self.assertRaisesRegex(stats.StatsError, "null counts"):
            stats._validate_snapshot(data, "octocat")

    def test_atomic_replace_failure_preserves_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            path.write_text("last-good", encoding="utf-8")
            with patch.object(stats.os, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(stats.StatsError):
                    stats.save_snapshot(path, minimal_snapshot())
            self.assertEqual(path.read_text(), "last-good")
            self.assertEqual(list(Path(directory).iterdir()), [path])


class SafetyTests(unittest.TestCase):
    def test_api_errors_never_expose_bodies_or_credentials(self):
        token = "super-secret-do-not-log"
        error = HTTPError("https://api.github.com/test?token=" + token, 403,
                          token, {}, io.BytesIO(token.encode()))
        with patch.object(stats, "build_opener") as opener:
            opener.return_value.open.side_effect = error
            with self.assertRaises(stats.StatsError) as caught:
                stats._request("https://api.github.com/users/octocat", token)
        self.assertNotIn(token, str(caught.exception))
        self.assertIn("403", str(caught.exception))

    def test_username_cannot_change_request_path(self):
        for username in ["../secret", "x?token=y", "", "-bad", "trailing-", "a" * 40]:
            with self.subTest(username=username), self.assertRaises(stats.StatsError):
                stats.validate_username(username)


if __name__ == "__main__":
    unittest.main()

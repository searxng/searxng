# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,disable=missing-class-docstring

import datetime as dt
from unittest.mock import Mock

from parameterized import parameterized

from searx.engines import parallelapi
from searx.exceptions import SearxEngineAPIException
from searx.result_types import MainResult
from searx.search.processors.abstract import TimeRangeType
from searx.search.processors.online import OnlineParams, default_request_params
from tests import SearxTestCase


def _test_params(time_range: TimeRangeType | None = None, searxng_locale: str = "all") -> OnlineParams:
    return {
        **default_request_params(),
        "query": "query",
        "category": "general",
        "pageno": 1,
        "safesearch": 0,
        "time_range": time_range,
        "engine_data": {},
        "searxng_locale": searxng_locale,
    }


class ParallelApiSetupTests(SearxTestCase):

    def setUp(self):
        super().setUp()
        self.setattr4test(parallelapi, "api_key", "test-key")

    def test_valid_settings(self):
        self.assertTrue(parallelapi.setup({}))

    def test_missing_api_key(self):
        self.setattr4test(parallelapi, "api_key", "")
        self.assertRaises(SearxEngineAPIException, parallelapi.setup, {})

    @parameterized.expand([(0,), (parallelapi.MAX_RESULTS_PER_PAGE + 1,)])
    def test_results_per_page_invalid(self, results_per_page: int):
        self.setattr4test(parallelapi, "results_per_page", results_per_page)
        self.assertRaises(ValueError, parallelapi.setup, {})

    def test_unsupported_mode(self):
        self.setattr4test(parallelapi, "mode", "one-shot")
        self.assertRaises(ValueError, parallelapi.setup, {})

    def test_excerpt_chars_invalid(self):
        self.setattr4test(parallelapi, "excerpt_chars_per_result", 0)
        self.assertRaises(ValueError, parallelapi.setup, {})


class ParallelApiRequestTests(SearxTestCase):

    def setUp(self):
        super().setUp()
        self.setattr4test(parallelapi, "api_key", "test-key")

    def test_request(self):
        params = _test_params()
        parallelapi.request("searxng metasearch", params)

        self.assertEqual(params["url"], parallelapi.base_url)
        self.assertEqual(params["method"], "POST")
        self.assertEqual(params["headers"]["x-api-key"], "test-key")
        self.assertEqual(
            params["json"],
            {
                "search_queries": ["searxng metasearch"],
                "mode": "fast",
                "max_chars_total": 5000,
                "advanced_settings": {"max_results": 10},
            },
        )

    def test_max_chars_total(self):
        self.setattr4test(parallelapi, "results_per_page", 4)
        self.setattr4test(parallelapi, "excerpt_chars_per_result", 300)
        params = _test_params()
        parallelapi.request("query", params)

        self.assertEqual(params["json"]["max_chars_total"], 1200)
        self.assertEqual(params["json"]["advanced_settings"]["max_results"], 4)

    def test_time_range(self):
        params = _test_params(time_range="week")
        parallelapi.request("query", params)

        # Note: Uses the real clock, so this can flake if it runs right over midnight UTC
        expected = dt.datetime.now(dt.UTC).date() - dt.timedelta(weeks=1)
        self.assertEqual(
            params["json"]["advanced_settings"]["source_policy"],
            {"after_date": expected.isoformat()},
        )

    @parameterized.expand(
        [
            ("all", None),
            ("en", None),
            ("en-AU", "au"),
            ("zh-Hans-CN", "cn"),
        ]
    )
    def test_location(self, searxng_locale: str, expected: str | None):
        params = _test_params(searxng_locale=searxng_locale)
        parallelapi.request("query", params)

        self.assertEqual(params["json"]["advanced_settings"].get("location"), expected)


class ParallelApiResponseTests(SearxTestCase):

    def test_response(self):
        resp = Mock()
        resp.json.return_value = {
            "search_id": "search_123",
            "results": [
                {
                    "url": "https://example.com/a",
                    "title": "Example <b>A</b>",
                    "publish_date": "2024-01-15",
                    "excerpts": ["## First excerpt", "See [the **docs**](https://example.com/docs)."],
                },
                {"url": "https://example.com/b", "title": None, "publish_date": None, "excerpts": None},
                {"url": "", "title": "No URL", "excerpts": ["Skipped"]},
                {"url": "https://example.com/c", "title": "Bad date", "publish_date": "not a date"},
            ],
        }

        results = parallelapi.response(resp)
        main_results = [r for r in results if isinstance(r, MainResult)]

        self.assertEqual(len(main_results), len(results))
        self.assertEqual(
            [r.url for r in main_results],
            ["https://example.com/a", "https://example.com/b", "https://example.com/c"],
        )
        first, second, third = main_results
        self.assertEqual(first.title, "Example A")
        self.assertEqual(first.content, "First excerpt See the docs.")
        self.assertEqual(first.publishedDate, dt.datetime(2024, 1, 15))
        self.assertEqual(second.title, "https://example.com/b")
        self.assertEqual(second.content, "")
        self.assertIsNone(third.publishedDate)

    def test_empty_response(self):
        resp = Mock()
        resp.json.return_value = {"search_id": "search_123", "results": []}

        self.assertEqual(len(parallelapi.response(resp)), 0)

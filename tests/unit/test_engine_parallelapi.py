# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,disable=missing-class-docstring

import datetime as dt
from unittest.mock import Mock, patch

from searx.engines import parallelapi
from searx.exceptions import SearxEngineAPIException
from tests import SearxTestCase


class ParallelApiSetupTests(SearxTestCase):
    def test_no_api_key_raises(self):
        invalid_api_key = ""

        with patch.multiple(parallelapi, api_key=invalid_api_key), self.assertRaises(SearxEngineAPIException):
            parallelapi.setup({})

    def test_zero_results_per_page_raises(self):
        invalid_results_per_page = 0

        with (
            patch.multiple(parallelapi, api_key="irrelevant-valid-key", results_per_page=invalid_results_per_page),
            self.assertRaises(ValueError),
        ):
            parallelapi.setup({})

    def test_exceed_max_results_raises(self):
        one_too_many_results = parallelapi.MAX_RESULTS_PER_PAGE + 1

        with (
            patch.multiple(parallelapi, api_key="irrelevant-valid-key", results_per_page=one_too_many_results),
            self.assertRaises(ValueError),
        ):
            parallelapi.setup({})

    def test_invalid_mode_raises_exception(self):
        invalid_mode = "an-invalid-mode"

        with (
            patch.multiple(parallelapi, api_key="irrelevant-valid-key", mode=invalid_mode),
            self.assertRaises(ValueError),
        ):
            parallelapi.setup({})

    def test_no_chars_per_result_raises_exception(self):
        invalid_excerpt_chars_per_result = 0

        with (
            patch.multiple(
                parallelapi, api_key="irrelevant-valid-key", excerpt_chars_per_result=invalid_excerpt_chars_per_result
            ),
            self.assertRaises(ValueError),
        ):
            parallelapi.setup({})

    def test_valid_setup_returns_true(self):
        valid_excerpt_chars_per_result = 2
        valid_mode = "advanced"

        with patch.multiple(
            parallelapi,
            api_key="key-is-not-validated-so-should-pass",
            excerpt_chars_per_result=valid_excerpt_chars_per_result,
            mode=valid_mode,
        ):
            self.assertTrue(parallelapi.setup({}))


class SearxngTimeRangeFormatsToParallelAfterDateTests(SearxTestCase):
    def test_searxng_time_range_formats_to_parallel_after_date_rfc_3339_formatting(self):
        # See "after_date" in https://docs.parallel.ai/resources/source-policy#configuration

        self.assertRegex(parallelapi._searxng_time_range_to_parallel_after_date("day"), r"^\d{4}-\d{2}-\d{2}$")


# Real response taken from {"search_queries": ["example.com"], "mode": "fast"}
# Took one result only
REAL_PARALLEL_RESPONSE = {
    "search_id": "search_b94c78afbbeec598fcd9ece5ca3cf76b",
    "results": [
        {
            "url": "https://www.iana.org/domains/example",
            "title": "Example Domains",
            "publish_date": "2026-09-27",
            "excerpts": [
                "# Example Domains\n\nA number of domains such as `example.com` and `example.org` are maintained for documentation purposes. These domains may be used as illustrative examples in documents without prior coordination with us. They are not available for registration or transfer."
            ],
        }
    ],
    "session_id": "session_b94c78afbbeec598fcd9ece5ca3cf76b",
}


class ParallelResponseTests(SearxTestCase):
    def test_real_api_response_is_transformed_correctly(self):
        results = parallelapi.response(Mock(json=Mock(return_value=REAL_PARALLEL_RESPONSE)))

        self.assertEqual(len(results), 1)

        result = results[0]

        self.assertIsInstance(result.url, str)
        self.assertIsInstance(result.title, str)

        # Shouldn't be any markdown. So no ` or # in from our real example
        self.assertNotIn("#", result.content)
        self.assertNotIn("`", result.content)

        self.assertEqual(result.publishedDate, dt.datetime(2026, 9, 27))

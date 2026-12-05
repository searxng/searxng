# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,missing-class-docstring

import typing as t
import warnings

from parameterized import parameterized

from searx.engines import exaapi
from tests import SearxTestCase


class ExaApiEngineTests(SearxTestCase):

    def setUp(self):
        self.setattr4test(exaapi, "api_key", "test-api-key")

    @parameterized.expand(["auto", "lite", "deep-lite", "deep"])
    def test_setup_active_search_types(self, search_type):
        self.setattr4test(exaapi, "search_type", search_type)
        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always", DeprecationWarning)
            exaapi.setup({})
        self.assertEqual([w for w in recorded if issubclass(w.category, DeprecationWarning)], [])

    @parameterized.expand(["fast", "instant", "deep-reasoning"])
    def test_setup_legacy_search_types(self, search_type):
        self.setattr4test(exaapi, "search_type", search_type)
        with self.assertWarns(DeprecationWarning):
            exaapi.setup({})

    @parameterized.expand(["invalid", ""])
    def test_setup_invalid_search_type(self, search_type):
        self.setattr4test(exaapi, "search_type", search_type)
        with self.assertRaises(ValueError):
            exaapi.setup({})

    def test_request_lite_payload(self):
        self.setattr4test(exaapi, "search_type", "lite")
        params: t.Any = {
            "time_range": "",
            "safesearch": 0,
            "searxng_locale": "en-US",
            "headers": {},
        }
        exaapi.request("searxng", params)
        self.assertEqual(params["url"], exaapi.base_url)
        self.assertEqual(params["method"], "POST")
        self.assertEqual(params["headers"]["x-api-key"], "test-api-key")
        self.assertEqual(
            params["json"],
            {
                "query": "searxng",
                "type": "lite",
                "numResults": exaapi.results_per_page,
                "contents": {"highlights": {"maxCharacters": exaapi.content_max_characters}},
                "userLocation": "US",
            },
        )

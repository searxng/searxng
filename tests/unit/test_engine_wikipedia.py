# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,disable=missing-class-docstring

from unittest.mock import patch

from searx.engines import wikipedia
from tests import SearxTestCase


class WikipediaRequestTests(SearxTestCase):

    def test_slash_query_encoded(self):
        # A slash in the query must not split the REST path into two segments:
        # /page/summary/AC/DC is answered with HTTP 400, /page/summary/AC%2FDC
        # is a regular lookup (HTTP 404 when the page does not exist).
        params = {'searxng_locale': 'en', 'headers': {}}
        # ``traits`` is injected when the engine is loaded; it is not read here.
        with (
            patch.object(wikipedia, 'traits', None, create=True),
            patch.object(wikipedia, '_contact', return_value='contact@example.com'),
            patch.object(wikipedia, 'get_wiki_params', return_value=('en', 'en.wikipedia.org')),
        ):
            params = wikipedia.request('AC/DC', params)
        self.assertEqual('https://en.wikipedia.org/api/rest_v1/page/summary/AC%2FDC', params['url'])
        self.assertFalse(params['raise_for_httperror'])

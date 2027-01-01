# SPDX-License-Identifier: AGPL-3.0-or-later
"""Engine to search using the official `Context.dev Search API`_.

Context.dev is a web search and scraping API built for AI agents.  Basic web
search works without an API key (rate limited, never billed); an API key
raises the limits and unlocks the monthly free credits.

.. _Context.dev Search API: https://docs.context.dev/search/overview

Configuration
=============

The engine has the following optional settings:

- :py:obj:`api_key`
- :py:obj:`results_per_page`

You can obtain a free API key from the `Context.dev dashboard
<https://www.context.dev/signup>`_.  Without a key, requests use the keyless
allowance.

.. code:: yaml

  - name: contextdevapi
    engine: contextdevapi
    shortcut: ctx
    api_key: ""
    results_per_page: 10
    inactive: false
"""

import typing as t

from searx.result_types import EngineResults
from searx.utils import html_to_text

if t.TYPE_CHECKING:
    from searx.extended_types import SXNG_Response
    from searx.search.processors import OnlineParams


about = {
    "website": "https://www.context.dev",
    "wikidata_id": None,
    "official_api_documentation": "https://docs.context.dev/search/overview",
    "use_official_api": True,
    "require_api_key": False,
    "results": "JSON",
}

api_key: str = ""
"""API key for the Context.dev Search API (optional, keyless without it)."""

categories = ["general", "web"]

base_url = "https://api.context.dev/v1/web/search"
results_per_page: int = 10
"""Maximum number of results per request. Value must be between 1 and 100, default is 10."""


def setup(_: dict[str, t.Any]) -> bool | None:
    if not 1 <= results_per_page <= 100:
        raise ValueError("results_per_page must be between 1 and 100")


def request(query: str, params: "OnlineParams") -> None:
    """Create the API request."""
    params["url"] = base_url
    params["method"] = "POST"
    if api_key:
        params["headers"]["Authorization"] = f"Bearer {api_key}"
    params["json"] = {"query": query, "numResults": results_per_page}


def response(resp: "SXNG_Response") -> EngineResults:
    """Process the API response and return results."""
    res = EngineResults()

    for result in resp.json().get("results", []):
        url = result.get("url")
        if not url:
            continue

        res.add(
            res.types.MainResult(
                url=url,
                title=html_to_text(result.get("title") or url),
                content=html_to_text(result.get("description") or ""),
            )
        )

    return res

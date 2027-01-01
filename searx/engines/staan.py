# SPDX-License-Identifier: AGPL-3.0-or-later
"""Engine to search using the Staan Web Search API.

Configuration
=============

The engine has the following mandatory setting:

- :py:obj:`api_key`

.. code:: yaml

  - name: staan
    engine: staan
    api_key: 'YOUR-API-KEY'  # required

The API supports paging.

.. _Staan Web Search API: https://docs.staan.ai/docs/web-search
.. _search/web GET: https://docs.staan.ai/api/search#search
.. _search/web responses: https://docs.staan.ai/api/search#search/responses
"""

import typing as t

from datetime import datetime
from urllib.parse import urlencode

from searx.utils import markdown_to_text
from searx.exceptions import SearxEngineAPIException
from searx.locales import get_engine_locale
from searx.result_types import EngineResults, MainResult

if t.TYPE_CHECKING:
    from searx.extended_types import SXNG_Response
    from searx.search.processors import OnlineParams

about = {
    "website": "https://staan.ai",
    "wikidata_id": "Q135670412",
    "official_api_documentation": "https://docs.staan.ai/docs/web-search",
    "use_official_api": True,
    "require_api_key": True,
    "results": "JSON",
}

api_key: str = ""
"""API key for Staan Web Search API (required)."""

categories = ["general", "web"]
paging = True
safesearch = True
safesearch_map = {2: "strict", 1: "strict", 0: "off"}
language_support = True
time_range_support = False

results_per_page: int = 10
"""Maximum number of results per page."""

base_url = "https://api.staan.ai/v2/search/web"

max_page = 4

staan_markets: dict[str, str] = {
    "fr-FR": "fr-fr",
    "de-DE": "de-de",
    "en-US": "en-us",
    "en-GB": "en-gb",
    "en-FR": "en-fr",
    "en-CA": "en-ca",
    "en-AU": "en-au",
    "en-IN": "en-in",
    "en-IE": "en-ie",
    "en-NZ": "en-nz",
    "en-ZA": "en-za",
    "en-SG": "en-SG",
}
"""Staan's market codes, defined in `search/web GET`_."""


class SearchWebResult(t.TypedDict):
    """API JSON structure SearchWebResult_

    .. _SearchWebResult: https://docs.staan.ai/api/~schemas#searchwebresult
    """

    title: str
    url: str
    snippet: str
    display_url: str
    hostname: str

    favicon_url: t.NotRequired[str]
    thumbnail: t.NotRequired[str]
    extra_snippets: t.NotRequired[list[t.Any]]
    full_content: t.NotRequired[t.Any]
    published_date: t.NotRequired[str]


def parse_search_result(result: dict[str, t.Any]) -> MainResult:
    return MainResult(
        title=result.get("title") or "",
        content=result.get("snippet") or "",
        url=result.get("url") or "",
    )


def setup(_: dict[str, t.Any]) -> bool | None:
    """Initialize the engine."""
    if not api_key:
        raise SearxEngineAPIException("No API key provided")


def request(query: str, params: "OnlineParams") -> None:
    """Create the API request."""
    search_args: dict[str, str | int | None] = {
        "q": query,
        "count": results_per_page,
        "offset": (params["pageno"] - 1) * results_per_page,
        "text_decorations": False,
        "market": get_engine_locale(params["searxng_locale"], staan_markets, default="en-us"),
    }

    # Apply SafeSearch
    search_args["safesearch"] = safesearch_map.get(params["safesearch"], "off")

    params["url"] = f"{base_url}?{urlencode(search_args)}"
    params["headers"]["Authorization"] = f"Bearer {api_key}"
    params["headers"]["Accept"] = "application/json"
    params["headers"]["Cache-Control"] = "no-cache"


def response(resp: "SXNG_Response") -> EngineResults:
    """Process the API `search/web responses`_ and return results."""
    res = EngineResults()

    web_results = t.cast(
        list[SearchWebResult],
        resp.json().get("web", {}).get("results", []),  # pyright: ignore[reportAny]
    )
    published_date = None
    for item in web_results:
        if _date := item.get("published_date"):
            published_date = datetime.fromisoformat(_date.replace("Z", "+00:00"))

        res.add(
            MainResult(
                title=item.get("title"),
                content=markdown_to_text(item.get("snippet")),
                url=item.get("url", ""),
                thumbnail=item.get("thumbnail", ""),
                publishedDate=published_date,
            )
        )

    return res

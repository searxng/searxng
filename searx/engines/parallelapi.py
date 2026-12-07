# SPDX-License-Identifier: AGPL-3.0-or-later
"""Engine to search using the official `Parallel Search API`_.

Parallel is a web search API built for AI agents.

.. _Parallel Search API: https://docs.parallel.ai/api-reference/search/web
.. _Parallel Platform: https://platform.parallel.ai


Configuration
=============

The engine has the following mandatory setting:

- :py:obj:`api_key`

You can create an API key in the `Parallel Platform`_.

Optional settings are:

- :py:obj:`mode`
- :py:obj:`results_per_page`
- :py:obj:`excerpt_chars_per_result`

.. code:: yaml

  - name: parallelapi
    engine: parallelapi
    shortcut: par
    api_key: "..."
    mode: fast
    results_per_page: 10
    excerpt_chars_per_result: 500
    inactive: false

The API supports time ranges and region-aware results.  It has no SafeSearch
option.
"""

import datetime as dt
import typing as t

from dateutil import parser

from searx.exceptions import SearxEngineAPIException
from searx.locales import get_locale
from searx.result_types import EngineResults
from searx.search.processors.abstract import TimeRangeType
from searx.utils import markdown_to_text

if t.TYPE_CHECKING:
    from searx.extended_types import SXNG_Response
    from searx.search.processors import OnlineParams

# Copied from: https://docs.parallel.ai/api-reference/search/web#body-mode-one-of-0
Mode = t.Literal["turbo", "fast", "basic", "advanced"]

about = {
    "website": "https://parallel.ai",
    "wikidata_id": None,
    "official_api_documentation": "https://docs.parallel.ai/api-reference/search/web",
    "use_official_api": True,
    "require_api_key": True,
    "results": "JSON",
}

api_key: str = ""
"""API key for the Parallel Search API (required)."""

categories = ["general", "web"]
time_range_support = True

time_delta_dict = {
    "day": dt.timedelta(days=1),
    "week": dt.timedelta(weeks=1),
    "month": dt.timedelta(days=30),
    "year": dt.timedelta(days=365),
}

base_url = "https://api.parallel.ai/v1/search"

MAX_RESULTS_PER_PAGE = 20
"""Max value for ``max_results``. See https://docs.parallel.ai/search/advanced-search-settings#fields"""

mode: Mode = "fast"
"""Search mode, see the `modes documentation <https://docs.parallel.ai/search/modes#available-modes>`_.

Note: ``advanced`` is the API default but it's slow (~3 seconds) and costs more
per request. ``fast`` takes ~700ms and is cheaper. This is why we make it the default.
"""

results_per_page: int = 10
"""See https://docs.parallel.ai/search/advanced-search-settings#fields"""

excerpt_chars_per_result: int = 500
"""Rough number of excerpt characters to request per result, default is 500.

Note: Parallel only takes ``max_chars_total`` in the `request body
<https://docs.parallel.ai/api-reference/search/web>`_. It gets shared across
all results so this is more of a 'target' value rather than the actual # of characters you'll get."""


def setup(_: dict[str, t.Any]) -> bool | None:
    if not api_key:
        raise SearxEngineAPIException("No API key provided")
    if not 1 <= results_per_page <= MAX_RESULTS_PER_PAGE:
        raise ValueError(f"results_per_page must be between 1 and {MAX_RESULTS_PER_PAGE}")
    if mode not in t.get_args(Mode):
        raise ValueError(f"Unsupported mode: {mode}")
    if excerpt_chars_per_result < 1:
        raise ValueError("excerpt_chars_per_result must be at least 1")
    return True


def _searxng_time_range_to_parallel_after_date(time_range: TimeRangeType) -> str:
    after_date = dt.datetime.now(dt.UTC).date() - time_delta_dict[time_range]

    parallel_after_date = after_date.isoformat()

    return parallel_after_date


def _advanced_settings(params: "OnlineParams") -> dict[str, t.Any]:
    settings: dict[str, t.Any] = {"max_results": results_per_page}

    if time_range := params["time_range"]:
        # See https://docs.parallel.ai/resources/source-policy#configuration
        settings["source_policy"] = {"after_date": _searxng_time_range_to_parallel_after_date(time_range)}

    # See https://docs.parallel.ai/search/advanced-search-settings#supported-locations
    locale = get_locale(params["searxng_locale"])
    if locale and locale.territory:
        # Note: Parallel only supports a subset of countries.
        # Unrecognized values just get ignored. just pass them through
        settings["location"] = locale.territory.lower()

    return settings


def request(query: str, params: "OnlineParams") -> None:
    """Create the API request."""
    # Note: The API also takes an `objective` that we don't use. Parallel's docs
    # say NOT to make it the same as the query (which is all we have), but it
    # could be worth exploring if it's possible to use it to improve results in the future.
    # See https://docs.parallel.ai/search/evaluating-search#common-pitfalls
    params["url"] = base_url
    params["method"] = "POST"
    params["headers"]["x-api-key"] = api_key

    # If you want to change these settings, see: https://docs.parallel.ai/api-reference/search/web
    params["json"] = {
        "search_queries": [query],
        "mode": mode,
        "max_chars_total": results_per_page * excerpt_chars_per_result,
        "include_image_url": True,
        "advanced_settings": _advanced_settings(params),
    }


def _extract_published_date(value: str | None) -> dt.datetime | None:
    # Nullable, see https://docs.parallel.ai/api-reference/search/web#response-results-items-publish-date-one-of-0
    if value is None:
        return None
    try:
        return parser.parse(value)
    except (parser.ParserError, OverflowError):
        return None


def response(resp: "SXNG_Response") -> EngineResults:
    """Process the API response and return results."""
    res = EngineResults()

    # For easy reference, in case we later get unhandled HTTP errors, they're mentioned at:
    # https://docs.parallel.ai/resources/warnings-and-errors#error-reference
    result: dict[str, str]
    for result in resp.json().get("results", []):  # pyright: ignore[reportAny]
        url = result.get("url")
        if not url:
            logger.debug("missing field 'url' in result: %s", result)
            continue

        res.add(
            res.types.MainResult(
                url=url,
                # Titles are nullable.
                # See https://docs.parallel.ai/api-reference/search/web#response-results-items-title-one-of-0
                title=result.get("title") or url,
                # Markdown as per https://docs.parallel.ai/api-reference/search/web#response-results-items-excerpts
                content=markdown_to_text("\n\n".join(result.get("excerpts") or "")),
                publishedDate=_extract_published_date(result.get("publish_date")),
                thumbnail=result.get("image_url") or "",
            )
        )

    return res

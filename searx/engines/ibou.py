# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ibou is a French search engine with its own index."""

from datetime import datetime, timedelta
import typing as t
from urllib.parse import urlencode

from searx.exceptions import SearxEngineResponseException
from searx.network import get
from searx.result_types import EngineResults

if t.TYPE_CHECKING:
    from searx.search.processors import OnlineParams
    from searx.search.processors.abstract import TimeRangeType
    from searx.extended_types import SXNG_Response

about = {
    "website": "https://www.ibou.com",
    "official_api_documentation": None,
    "use_official_api": False,
    "require_api_key": False,
    "results": "JSON",
}
language = "fr"
categories: list[str] = ["general"]

paging = True
time_range_support = True

base_url = "https://www.ibou.com"


def _get_token(query: str) -> str:
    args = {"q": query, "x-sveltekit-invalidated": "01"}
    resp = get(f"{base_url}/recherche/__data.json?{urlencode(args)}")
    for node in resp.json()["nodes"]:
        if node["type"] != "data":
            continue

        return node["data"][-1]

    raise SearxEngineResponseException("missing token in response")


def _time_range(time_range: "TimeRangeType") -> str:
    time_range_map = {"year": 365, "month": 30, "week": 7, "day": 1}
    end = datetime.now()
    start = end - timedelta(days=time_range_map[time_range])
    return f"{start.date()}..{end.date()}"


def request(query: str, params: "OnlineParams"):
    params["url"] = f"{base_url}/recherche/sources"
    params["method"] = "POST"

    if time_range := params["time_range"]:
        query = f"{query} date:{_time_range(time_range)}"

    args = {"q": query, "token": _get_token(query), "page": params["pageno"], "synthesis": False}
    params["json"] = args


def response(resp: "SXNG_Response") -> EngineResults:
    res = EngineResults()

    results: list[dict[str, str]] = resp.json()["results"]  # type: ignore[reportAny]

    for result in results:
        publishedDate = None
        if published := result.get("published"):
            publishedDate = datetime.fromisoformat(published)
        res.add(
            res.types.MainResult(
                url=result["url"], title=result["title"], content=result["snippet"], publishedDate=publishedDate
            )
        )

    return res

# SPDX-License-Identifier: AGPL-3.0-or-later
"""ecosyste.ms (packages)"""

import typing as t

from urllib.parse import urlencode

from searx.result_types import EngineResults
from searx.utils import humanize_number, searxng_useragent

if t.TYPE_CHECKING:
    from searx.extended_types import SXNG_Response
    from searx.search.processors import OnlineParams

about = {
    "website": "https://ecosyste.ms/",
    "use_official_api": True,
    "official_api_documentation": "https://docs.ecosyste.ms",
    "require_api_key": False,
    "results": "JSON",
}

categories = ["packages", "it"]

base_url = "https://packages.ecosyste.ms"

contact_email: str = ""
"""Contact email to send to ecosyste.ms during all API requests (mandatory). See their
`documentation on rate-limiting <https://docs.ecosyste.ms/docs/usage/authentication/>`_."""


def setup(_: dict[str, str]):
    if not contact_email:
        raise ValueError("contact_email must be set")


def request(query: str, params: "OnlineParams"):
    args = {
        "name": query,
    }
    params["url"] = f"{base_url}/api/v1/packages/lookup?{urlencode(args)}"
    params["headers"].update({"User-Agent": searxng_useragent(), "From": contact_email})


def response(resp: "SXNG_Response"):
    res = EngineResults()

    for result in resp.json():
        url = result.get("homepage") or result.get("repository_url")
        if not url:
            continue

        res.add(
            res.types.LegacyResult(
                template="packages.html",
                url=url,
                title=f"{result['name']} ({result['ecosystem']})",
                content=result["description"],
                package_name=result["name"],
                license_name=result.get("licenses"),
                homepage=result.get("homepage"),
                source_code_url=result.get("repository_url"),
                version=result.get("latest_release_number"),
                popularity=f"{humanize_number(result['downloads'])} downloads" if result.get("downloads") else None,
            )
        )

    return res

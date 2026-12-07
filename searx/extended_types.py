# SPDX-License-Identifier: AGPL-3.0-or-later
"""This module implements the type extensions applied by SearXNG.

- :py:obj:`flask.request` is replaced by :py:obj:`sxng_request`
- :py:obj:`flask.Request` is replaced by :py:obj:`SXNG_Request`
- :py:obj:`curl_cffi.requests.Response` is replaced by :py:obj:`SXNG_Response`

----

.. py:attribute:: sxng_request
   :type: SXNG_Request

   A replacement for :py:obj:`flask.request` with type cast :py:obj:`SXNG_Request`.

.. autoclass:: SXNG_Request
   :members:

.. autoclass:: SXNG_Response
   :members:

"""

# pylint: disable=invalid-name

__all__ = ["SXNG_Request", "sxng_request", "SXNG_Response"]

import typing
from urllib.parse import urlsplit

import flask
import werkzeug.datastructures
import curl_cffi

from lxml import html

if typing.TYPE_CHECKING:
    import searx.preferences
    import searx.results
    from searx.search.processors import OnlineParamTypes, OnlineDictParams, OnlineCurrenciesParams


class SXNG_Request(flask.Request):
    """SearXNG extends the class :py:obj:`flask.Request` with properties from
    *this* class definition, see type cast :py:obj:`sxng_request`.
    """

    user_plugins: list[str]
    """list of searx.plugins.Plugin.id (the id of the plugins)"""

    preferences: "searx.preferences.Preferences"
    """The preferences of the request."""

    errors: list[str]
    """A list of errors (translated text) added by :py:obj:`searx.webapp` in
    case of errors."""
    # request.form is of type werkzeug.datastructures.ImmutableMultiDict
    # form: dict[str, str]

    start_time: float
    """Start time of the request, :py:obj:`timeit.default_timer` added by
    :py:obj:`searx.webapp` to calculate the total time of the request."""

    render_time: float
    """Duration of the rendering, calculated and added by
    :py:obj:`searx.webapp`."""

    timings: list["searx.results.Timing"]
    """A list of :py:obj:`searx.results.Timing` of the engines, calculatid in
    and hold by :py:obj:`searx.results.ResultContainer.timings`."""

    remote_addr: str

    def filter_hop_by_hop(self) -> list[tuple[str, str]]:
        return filter_hop_by_hop(self.headers)


#: A replacement for :py:obj:`flask.request` with type cast :py:`SXNG_Request`.
sxng_request = typing.cast(SXNG_Request, flask.request)


class SXNG_URL(str):
    """String URL"""

    @property
    def base_url(self) -> str | None:
        parts = urlsplit(self)
        return f"{parts.scheme}://{parts.netloc}"

    @property
    def host(self) -> str | None:
        return urlsplit(self).hostname

    @property
    def path(self) -> str:
        return urlsplit(self).path


HOP_BY_HOP_HEADERS: set[str] = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
"""Static list of hop-by-hop headers that should always be deleted."""


def filter_hop_by_hop(headers: curl_cffi.Headers | werkzeug.datastructures.Headers) -> list[tuple[str, str]]:
    """Returns the HTTP headers that do not belong to the
    :py:obj:`HOP_BY_HOP_HEADERS`.
    """
    con: list[str] = headers.get("Connection", "").split(",")
    excl: set[str] = HOP_BY_HOP_HEADERS | {n.strip().lower() for n in con}
    return [(name, val) for name, val in headers.items() if name.lower() not in excl and val]


class SXNG_Response(curl_cffi.Response):
    """SearXNG extends :py:obj:`curl_cffi.requests.Response` with properties from
    *this* class (type cast of the curl_cffi response).

    .. code:: python

       response = typing.cast(SXNG_Response, response)
       if response.ok:
          ...
       query_was = search_params["query"]
    """

    search_params: "OnlineParamTypes | OnlineDictParams | OnlineCurrenciesParams"
    _url: str = ""

    @property
    def url(self) -> SXNG_URL:
        return SXNG_URL(self._url)

    @url.setter
    def url(self, value: str) -> None:  # pyright: ignore[reportPropertyTypeMismatch]
        self._url = str(value or "")

    def html(self) -> html.HtmlElement:
        """Parses the result into a HTML document via :py:obj:`lxml.html`."""

        return html.fromstring(self.text)

    def filter_hop_by_hop(self) -> list[tuple[str, str]]:
        return filter_hop_by_hop(self.headers)

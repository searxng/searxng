# SPDX-License-Identifier: AGPL-3.0-or-later
"""Redirect proxy for GOTO url

Related:

- https://brave.com/blog/google-goto-anti-scraping/

"""

import typing as t
import urllib.parse

import msgspec
import flask
from curl_cffi.requests.exceptions import RequestException

from searx import logger
from searx.urltype import URLType
from searx import get_setting
from searx.extended_types import sxng_request
from searx.network import get, stream  # see https://github.com/searxng/searxng/issues/762

GOTO_PROXY_LIFETIME = 3600
"""Lifetime of a proxy URL in seconds."""
SECRET: bytes = get_setting("server.secret_key").encode("utf-8")  # pyright: ignore[reportAny]

log = logger.getChild("goto")
token_encoder = msgspec.json.Encoder(order="sorted")

proxy = flask.Blueprint("goto", __name__)
"""Blueprint for the /goto endpoint."""

MethodT = t.Literal["forward_redirect", "proxy_get"]
"""Method that determines how the GOTO URL is to be handled.

forward_redirect:
  Forwards the HTTP redirect unchanged to the client.  The HTTP redirect of the
  cloaked URL is fetched from upstream and the HTTP status und "Location" are
  passed downstream to the client.

proxy_get:
  Forwards an HTTP GET request 1:1 through the proxy.  The HTTP body from the
  upstream is streamed to the client, only the *hop by hop* headers are removed
  from the response.
"""

Methods: tuple[str] = t.get_args(MethodT)
"""List of GOTO method names."""

MAX_STREAM_LENGTH: int = 5 * 1024 * 1024  # 5MB


class GotoURL(URLType):
    """URL that must be handled by a redirect proxy (EP: ``/goto``)

    ``GotoURL.url``:
      GOTO url (cloaking scheme
    """

    method: MethodT = "forward_redirect"
    """Method that determines how the GOTO URL is to be handled."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if _ := self.parse_url().scheme not in ("http", "https"):
            raise ValueError(f"can't proxy url of scheme {_} ({self.url[:50]})")
        if self.method not in Methods:
            raise ValueError(f"GotoURL.method named {self.method} is unknown")

    def __str__(self) -> str:
        return self.proxy_url() or self.url

    def proxy_url(self, enpoint: str = "") -> str | None:  # pylint: disable=unused-argument
        """Renew :py:obj:`GotoURL.proxy_expire`, encode self object and return
        the generated URL for the GOTO proxy endpoint.
        """
        if self.parse_url().scheme not in ("http", "https"):
            return None
        data = self.encode(lifetime=GOTO_PROXY_LIFETIME).decode("utf-8")
        return flask.url_for("goto.goto", data=data, _external=True)

    def set_url(self, url: str):
        if url.startswith('//'):
            url = "https:" + url
        super().set_url(url=url)


@proxy.route("/goto", methods=["GET"])
def goto() -> flask.Response | tuple[flask.Response, int]:

    url = GotoURL.from_request(sxng_request)
    if isinstance(url, tuple):
        return url
    if not isinstance(url, GotoURL):
        return flask.jsonify(error=f"proxy GotoURL - payload: type mismatch {type(url)}"), 400
    match url.method:
        case "forward_redirect":
            proxy_resp = forward_redirect(url=url)
        case "proxy_get":
            proxy_resp = proxy_get(url=url)
        case _:  # pyright: ignore[reportUnnecessaryComparison]
            proxy_resp = (
                # pyright: ignore[reportUnreachable]
                flask.jsonify(error=f"can't handle goto method {url.method}"),
                400,
            )

    return proxy_resp


def forward_redirect(url: GotoURL) -> flask.Response | tuple[flask.Response, int]:
    """Forwards the HTTP redirect unchanged to the client.

    The HTTP redirect of the cloaked URL is fetched from upstream and the HTTP
    status und "Location" are passed downstream to the client.
    """

    p_url = url.parse_url()
    if p_url.scheme not in ("http", "https"):
        return flask.jsonify(f"GotoURL forward_redirect - url scheme: can't handle {p_url.scheme}")

    try:
        resp = get(
            url.url,
            # pass redirects downstream to client, don't follow
            allow_redirects=False,
            timeout=get_setting("outgoing.request_timeout", 3),
        )
        location: str = resp.headers.get("Location") or ""
        status = resp.status_code
        # don't load the response body, close!
        resp.close()
    except RequestException as exc:
        return flask.jsonify(error=f"GotoURL forward_redirect - {exc}"), 400

    if not (status in (301, 302, 303, 307, 308) and location):
        return flask.jsonify(error=f"HTTP status {status} from {p_url.hostname}"), 502

    proxy_resp = flask.Response(status=resp.status_code)
    proxy_resp.headers["Location"] = urllib.parse.urljoin(url.url, location)
    log.debug("proxy_redirect %s", proxy_resp.headers["Location"])
    return proxy_resp


def proxy_get(url: GotoURL) -> flask.Response | tuple[flask.Response, int]:
    """Forwards an HTTP GET request 1:1 through the proxy.

    The HTTP body from the upstream is streamed to the client, only the *hop by
    hop* headers are removed from the response.
    """

    p_url = url.parse_url()
    if p_url.scheme not in ("http", "https"):
        return flask.jsonify(f"GotoURL proxy_get - url scheme: can't handle {p_url.scheme}")

    resp = None
    iter_body = None
    try:
        resp, iter_body = stream(
            method=sxng_request.method,
            url=url.url,
            allow_redirects=True,
            timeout=get_setting("outgoing.request_timeout", 3),
        )
    except RequestException as exc:
        return flask.jsonify(f"proxy - {url.url}: {exc}"), 400

    # WARNING: HTTP headers can be missed or faked and we do not count streamed
    # bytes!!!
    c_len: str = resp.headers.get("content-length") or ""
    if c_len and c_len.isdigit() and int(c_len) > MAX_STREAM_LENGTH:
        return flask.jsonify(f"content-length ({c_len}) exceeds maximum value"), 400
    if resp.status_code not in (200, 206, 203):
        return flask.jsonify(f"HTTP status {resp.status_code} from {url.parse_url().hostname}"), 502

    def _close():
        nonlocal resp, iter_body
        try:
            if resp:
                resp.close()
                del resp
        except RequestException as exc:
            log.error("Exception while closing response: %s", exc)
            del iter_body

    proxy_resp = flask.Response(
        iter_body,
        status=resp.status_code,
        headers=resp.filter_hop_by_hop(),
    )
    proxy_resp.call_on_close(_close)
    return proxy_resp

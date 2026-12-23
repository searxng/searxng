# SPDX-License-Identifier: AGPL-3.0-or-later
"""Redirect proxy for GOTO url

Related:

- https://brave.com/blog/google-goto-anti-scraping/

"""

import typing as t
import re
import urllib.parse

import msgspec
import flask
from curl_cffi.requests.exceptions import RequestException

from searx import logger
from searx.urltype import URLType
from searx import get_setting
from searx.extended_types import sxng_request, SXNG_Response
from searx.network import get  # see https://github.com/searxng/searxng/issues/762

GOTO_PROXY_LIFETIME = 3600
"""Lifetime of a proxy URL in seconds."""
SECRET: bytes = get_setting("server.secret_key").encode("utf-8")  # pyright: ignore[reportAny]

log = logger.getChild("goto")
token_encoder = msgspec.json.Encoder(order="sorted")

proxy = flask.Blueprint("goto", __name__)
"""Blueprint for the /goto endpoint."""

MethodT = t.Literal["forward_redirect", "parse_redirect"]
"""Method that determines how the GOTO URL is to be handled.

- :obj:`forward_redirect`
- :obj:`parse_redirect`

.. hint::

   For the method `parse_redirect`, the class inheriting from :obj:`GotoURL`
   must override the method :obj:`GotoURL.parse_redirect`.

"""

Methods: tuple[str] = t.get_args(MethodT)
"""List of GOTO method names."""

MAX_STREAM_LENGTH: int = 5 * 1024 * 1024  # 5MB

RE_WHITESPACES = re.compile(r"\s+")
RE_NON_URL_CHARS = re.compile(r"[^A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]")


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

    def favicon_authority(self) -> str:
        """Returns a favicon ``authority`` argument (aka netloc / :rfc:`3986`),
        usually a (sub-) domain name.

        For the GoTo URLs, the final URL is still unknown, which is why an
        attempt is made to determine a suitable ``authority`` from the string in
        ``self.link``.
        """
        url = self.link.replace(" ", "")

        if url:
            url = RE_WHITESPACES.sub("/", url)
            url = RE_NON_URL_CHARS.sub("/", url)
            if not url.startswith("http"):
                url = f"https://{url}"
            url = urllib.parse.urlparse(url)
            if url.netloc:
                return url.netloc

        return super().favicon_authority()

    def set_url(self, url: str):
        if url.startswith('//'):
            url = "https:" + url
        super().set_url(url=url)

    def parse_redirect(  # pylint: disable=unused-argument
        self,
        resp: SXNG_Response,  # pyright: ignore[reportUnusedParameter]
    ) -> str | None:
        """Determines the redirect URL (aka HTTP 301 location) from the response
        of the goto (cloaked) URL.
        """
        log.error("missing an implementation for parse_redirect.")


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
        case "parse_redirect":
            proxy_resp = parse_redirect(url=url)
        case _:  # pyright: ignore[reportUnnecessaryComparison]
            proxy_resp = (
                # pyright: ignore[reportUnreachable]
                flask.jsonify(error=f"can't handle goto method {url.method}"),
                400,
            )

    return proxy_resp


def _goto_resp(url: GotoURL) -> SXNG_Response | tuple[flask.Response, int]:

    if url.parse_url().scheme not in ("http", "https"):
        return flask.jsonify(f"_goto_resp - url scheme: can't handle {url.parse_url().scheme}"), 400

    try:
        resp = get(
            url.url,
            # pass redirects downstream to client, don't follow
            allow_redirects=False,
            timeout=get_setting("outgoing.request_timeout", 3),
        )
    except RequestException as exc:
        return flask.jsonify(error=f"_goto_resp - {exc}"), 400

    return resp


def forward_redirect(url: GotoURL) -> flask.Response | tuple[flask.Response, int]:
    """Forwards the HTTP redirect unchanged to the client.

    The HTTP redirect of the cloaked URL is fetched from upstream and the HTTP
    status und "Location" are passed downstream to the client.
    """

    resp = _goto_resp(url)
    if isinstance(resp, tuple):
        return resp

    location: str = resp.headers.get("Location") or ""
    status = resp.status_code
    # don't load the response body, close!
    resp.close()
    if not (status in (301, 302, 303, 307, 308) and location):
        return flask.jsonify(error=f"HTTP status {status} from {url.parse_url().hostname}"), 502

    proxy_resp = flask.Response(status=resp.status_code)
    proxy_resp.headers["Location"] = urllib.parse.urljoin(url.url, location)
    log.debug("proxy_redirect %s", proxy_resp.headers["Location"])
    return proxy_resp


def parse_redirect(url: GotoURL) -> flask.Response | tuple[flask.Response, int]:
    """An HTTP 301 response with the 'location' is built from response of the
    goto URL.  The response from :obj:`GotoURL.url` is passed to
    :obj:`GotoURL.parse_redirect`, which in turn determines a string with the
    URL for the redirect (location).
    """

    resp = _goto_resp(url)
    if isinstance(resp, tuple):
        return resp
    location = url.parse_redirect(resp)
    try:
        if resp:
            resp.close()
            del resp
    except RequestException as exc:
        log.error("Exception while closing response from %s: %s", url.url, exc)

    if not location:
        return flask.jsonify(error=f"parse_redirect: can't find redirect URL in the response from {url}"), 502
    proxy_resp = flask.Response(status=301)
    proxy_resp.headers["Location"] = urllib.parse.urljoin(url.url, location)
    log.debug("parse_response: %s", proxy_resp.headers["Location"])
    return proxy_resp

# SPDX-License-Identifier: AGPL-3.0-or-later
"""SearXNG's image proxy"""

import typing as t
from collections import abc as c_abc

import flask
from curl_cffi.requests.exceptions import RequestException

from searx import logger
from searx.urltype import URLType
from searx import get_setting
from searx.extended_types import sxng_request, SXNG_Request, SXNG_Response
from searx.network import stream  # see https://github.com/searxng/searxng/issues/762

IMAGE_PROXY_LIFETIME = 3600
"""Lifetime of a proxy URL in seconds."""
SECRET: bytes = get_setting("server.secret_key").encode("utf-8")  # pyright: ignore[reportAny]

log = logger.getChild("image_proxy")

proxy = flask.Blueprint("image", __name__)
"""Blueprint for the /image endpoint."""

ImageSubtype = t.Literal["gif", "png", "jpeg", "pjpeg", "webp", "tiff", "bmp", "svg+xml", "x-icon"]
IMAGE_SUBTYPES: tuple[ImageSubtype, ...] = t.get_args(ImageSubtype)

MAX_STREAM_LENGTH: int = 5 * 1024 * 1024  # 5MB
IMAGE_PASS_HEADERS: set[str] = {"content-type", "content-encoding", "content-length"}


@t.final
class ImageURL(URLType):
    """URL type suited for images (proxy endpoint is ``/image``)"""

    def __post_init__(self) -> None:
        super().__post_init__()
        if _ := self.parse_url().scheme not in ("http", "https", "data"):
            log.warning("can't proxy url of scheme %s (%s)", _, self.url[:50])

    def __str__(self) -> str:
        data_mtype = self.data_url_mimetype()
        if data_mtype:
            # don't proxify data:[<media-type>][;base64],<data>
            # https://developer.mozilla.org/en-US/docs/Web/URI/Reference/Schemes/data
            if data_mtype[1] in IMAGE_SUBTYPES:
                return self.url
            return "???"

        return self.proxy_url() or self.url

    def proxy_url(self, enpoint: str = "") -> str | None:  # pylint: disable=unused-argument
        """Renew :py:obj:`ImageURL.expire`, encode self object and return
        the generated URL for the image proxy endpoint (or ``None``).
        """
        if not get_setting("server.image_proxy"):
            # image-proxy endpoint (API) is not active
            return None
        if self.url.startswith("data:image/") or self.parse_url().scheme not in ("http", "https"):
            # can't be handled by the image-proxy endpoint
            return None
        if flask.has_request_context():
            if not sxng_request.preferences.get_value("image_proxy"):
                # user disabled the image-proxy
                return None
        data = self.encode(lifetime=IMAGE_PROXY_LIFETIME).decode("utf-8")
        return flask.url_for("image.image", data=data, _external=True)

    def set_url(self, url: str):
        if url.startswith('//'):
            url = "https:" + url
        super().set_url(url=url)


@proxy.route("/image", methods=["GET"])
def image() -> flask.Response | tuple[flask.Response, int]:

    url = ImageURL.from_request(sxng_request)
    if isinstance(url, tuple):
        return url
    if not isinstance(url, ImageURL):
        return flask.jsonify(error=f"proxy ImageURL - payload: type mismatch {type(url)}"), 400

    try:
        resp, iter_body = get_http_proxy(sxng_request, url)
    except ProxyError as exc:
        return flask.jsonify(error=exc.msg), exc.status_code

    c_type: str = resp.headers.get("content-type") or ""

    if not c_type.startswith("image/") and not c_type.startswith("binary/octet-stream"):
        return flask.jsonify(error=f"image-proxy: wrong content-type: {c_type}"), 400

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
        headers=[(name, val) for name, val in resp.headers.items() if val and name.lower() in IMAGE_PASS_HEADERS],
    )
    proxy_resp.call_on_close(_close)
    return proxy_resp


@t.final
class ProxyError(Exception):
    """Exception for issues with the outgoing proxy request."""

    def __init__(self, status_code: int, msg: str):
        super().__init__()
        self.status_code = status_code
        self.msg = msg


def get_http_proxy(
    req: SXNG_Request,
    url: URLType,
    max_length: int = MAX_STREAM_LENGTH,
) -> tuple[SXNG_Response, c_abc.Iterable[bytes]]:

    if url.parse_url().scheme not in ("http", "https"):
        raise ProxyError(400, f"proxy ImageURL - url scheme: can't handle {url.parse_url().scheme}")

    resp = None
    iter_body = None
    try:
        resp, iter_body = stream(
            method=req.method,
            url=url.url,
            allow_redirects=True,
            timeout=get_setting("outgoing.request_timeout", 3),
        )
    except RequestException as exc:
        raise ProxyError(400, f"proxy - {url.url}: {exc}") from exc

    # WARNING: HTTP headers can be missed or faked and we do not count streamed
    # bytes!!!
    c_len: str = resp.headers.get("content-length") or ""
    if c_len and c_len.isdigit() and int(c_len) > max_length:
        resp.close()
        raise ProxyError(400, f"content-length ({c_len}) exceeds maximum value")
    if resp.status_code not in (200, 206, 203):
        resp.close()
        raise ProxyError(502, f"HTTP status {resp.status_code} from {url.parse_url().hostname}")

    return resp, iter_body

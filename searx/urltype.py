# SPDX-License-Identifier: AGPL-3.0-or-later
"""Serializable URL"""

__all__ = ["URLType"]

import types
import typing as t
import urllib.parse
import time
import hashlib
import hmac
import msgspec
import flask

from searx import get_setting

_SECRET: bytes = get_setting("server.secret_key").encode("utf-8")  # pyright: ignore[reportAny]
token_encoder = msgspec.json.Encoder(order="sorted")

TOKEN_LIFETIME = 3600
"""Lifetime of :py:obj:`URLType.token` in seconds."""

MAX_PAYLOAD_SIZE = 8192  # 8kiB
"""Max payload size of an HTTP response (:py:obj:`URLType.from_request`)."""

# URL types
# =========

URLTypeT = type["URLType"]
URL_TYPES: list[URLTypeT] = []


class URLMetaCls(msgspec.StructMeta):
    """Meta class for :py:obj::`URLType`."""

    # pylint: disable=too-few-public-methods, bad-classmethod-argument
    def __new__(
        mcs,
        name: str,
        bases: tuple[type, ...],
        namespace: dict[str, t.Any],
        /,
        **kwargs: t.Any,  # pyright: ignore[reportAny]
    ) -> type:

        mod_name: str = namespace["__module__"]  # pyright: ignore[reportAny]
        if not mod_name.startswith("searx."):
            # The engine modules are loaded (imported) multiple times, but a
            # URLType class definition in an engine module may only be defined
            # once.
            for cls in URL_TYPES:
                if cls.__module__ == f"searx.engines.{mod_name}":
                    return cls

        kwargs.setdefault("tag", f'{namespace["__module__"]}.{namespace["__qualname__"]}')
        kwargs.setdefault("tag_field", "type")
        kwargs.setdefault("kw_only", True)
        kwargs.setdefault("forbid_unknown_fields", True)

        # pylint: disable=too-many-function-args
        cls = super().__new__(
            mcs,
            name,
            bases,
            namespace,
            **kwargs,  # pyright: ignore[reportAny]
        )
        URL_TYPES.append(t.cast(URLTypeT, cls))
        return cls


class URLType(msgspec.Struct, metaclass=URLMetaCls):
    """Serializable URL, makes it possible to implement I/O protocols and
    different views of a URL."""

    url: str
    """String representation of the main URL.

    It is checked whether the string is a valid URL and can be split into the
    five (optional) components :py:obj:`urllib.parse.urlsplit`::

        <scheme>://<netloc>/<path>?<query>#<fragment>

    To change the URL afterwards, the :py:obj:`URLType.set_url` method must be
    used."""

    nav_title: str = ""
    """Alternative **title** of the main URL that should be displayed to the user.

    A breadcrumb-like notation of the URL; it only needs to be set if the
    :py:obj:`URLType.url` has no significance, which is usually the case, for
    example, with *cloaked URLs*::

        https://www.example.org › news
        https://www.example.org › sports
    """

    token: str = ""
    """The token is built at the time of serialization (``self.encode()``) and
    is valid from then on for 60 minutes (``token_expire``)."""

    expire: int = 0
    """Time from which token becomes invalid (:py:obj:`TOKEN_LIFETIME`)."""

    def __post_init__(self) -> None:
        self.set_url(self.url)

    def __str__(self) -> str:
        """The string representation of the URL should be used as ``<a href=``.

        Here in the base class, the ``self.url`` is returned.  In the inheriting
        classes, the string representation can be adjusted so that, for example,
        a proxy URL is used as ``href``.
        """
        return self.url

    @property
    def expired(self) -> bool:
        """Is ``True`` when TOKEN_LIFETIME has been reached."""
        return time.time() >= self.expire

    def validate_fields(self) -> dict[str, t.Any]:
        """Validate the fields of this url instance."""
        data: dict[str, t.Any] = msgspec.to_builtins(self)  # pyright: ignore[reportAny]
        msgspec.convert(data, type=type(self))
        return data

    def validate_token(self) -> bool:
        """Returns ``True`` if token is valid."""
        return hmac.compare_digest(
            self.token.encode("utf-8"),
            self._new_token().encode("ascii"),
        )

    def encode(self, lifetime: int = TOKEN_LIFETIME) -> bytes:
        """Encode url instance to JSON, includes type validation."""
        self.expire = int(time.time()) + lifetime
        self.token = self._new_token()
        self.validate_fields()
        return msgspec.json.encode(self)

    @classmethod
    def decode(cls, payload: bytes) -> t.Self:
        """Decode url instance from JSON, includes type validation."""
        _union: URLTypeT | types.UnionType = cls
        for _type in URL_TYPES:
            if issubclass(_type, cls):
                _union |= _type
        return msgspec.json.decode(payload, type=_union)  # pyright: ignore[reportAny]

    def set_url(self, url: str):
        """Modify the URL string ``self..url``."""
        self.url = self._clean_url(url)

    @property
    def is_onion(self) -> bool:
        """Is ``True when the Top-Level-Domain of the URL is ``.onion``."""
        hostname = self.parse_url().hostname
        return hostname is not None and hostname.lower().endswith(".onion")

    def parse_url(self, url: str | t.Self = "") -> urllib.parse.ParseResult:
        """Returns the parsed URL"""
        url = url or self.url
        if isinstance(url, URLType):
            url = url.url
        return urllib.parse.urlparse(url)

    @classmethod
    def from_request(cls, req: flask.Request) -> t.Self | tuple[flask.Response, int]:
        """Factory method to build a ``URLType`` instance from a HTTP request."""
        # pylint: disable=too-many-return-statements
        if req.method == "GET":
            values = req.args.getlist("data")
            if len(values) != 1:
                return flask.jsonify(error="invalid data URL"), 400
            payload = values[0].encode("utf-8")
        else:
            payload = req.get_data()

        if len(payload) > MAX_PAYLOAD_SIZE:
            return flask.jsonify(error=f"{cls.__name__}: payload - exceeds maximum size ({len(payload)})"), 403
        # factory build incl. data type validation
        try:
            url_obj = cls.decode(payload)
        except msgspec.DecodeError as exc:
            # DecodeError is the base class of ValidationError
            return flask.jsonify(error=f"{cls.__name__}: payload - data ValidationError {exc}"), 400
        if not url_obj.validate_token():
            return flask.jsonify(error=f"{cls.__name__}: token - is invalid"), 403

        if url_obj.expired:
            return flask.jsonify(error=f"{cls.__name__}: url - has been expired"), 403

        return url_obj

    def pretty_url(self, url: str | urllib.parse.ParseResult | t.Self = "") -> list[str]:
        """Return a list of strings to (pretty) visualize the URL

        Depending on the ``ui.url_formatting`` preference, a list of strings is
        returned with which the URL can be displayed in an easily readable way
        for the user.
        """
        if not url:
            if self.nav_title:
                return [self.nav_title]
            url = self.url

        if isinstance(url, URLType):
            url = url.parse_url()
        elif not isinstance(url, urllib.parse.ParseResult):
            url = self.parse_url(url)

        # url_format: t.Literal["pretty", "full", "host"]
        url_format: str = get_setting("ui.url_formatting")  # pyright: ignore[reportAny]
        if flask.has_request_context():

            # pylint: disable=import-outside-toplevel
            from searx.extended_types import sxng_request

            url_format = sxng_request.preferences.get_value("url_formatting") or url_format

        if url_format == "full":
            return [url.geturl()]
        if url_format == "host":
            return [url.netloc]

        # pretty ..
        p = url.path
        p = p[:-1] if len(p) > 0 and p[-1] == "/" else p
        p = urllib.parse.unquote(p.replace("/", " › "))

        # Keep the query argument for URLs like:
        # - 'http://example.org?/foo/bar' --> url.query is 'foo/bar'
        query_args: list[tuple[str, str]] = list(urllib.parse.parse_qsl(url.query))
        if not query_args and url.query:
            p += (" › .." if len(url.query) > 24 else " › ") + url.query[-24:]
        return [url.scheme + "://" + url.netloc, p]

    def archive_url(self, url: str | None = None) -> str | None:
        """Generate a Web-Archive (Wayback) URL based on :py:obj:`URLType.archive_url`."""
        base_url: str
        if base_url := get_setting("ui.archive_url"):  # pyright: ignore[reportAny]
            return base_url.format(url=url or self.url)
        return None

    def proxy_url(self) -> str | None:
        """If a URL exists for a proxy, otherwise ``None``.

        Here in the base class, the ``None`` is returned.  In the inheriting
        classes, the method can be overwritten to return the URL of the proxy.
        """
        return None

    def authority(self) -> str:
        """Returns a (favicon) ``authority`` argument (aka netloc / :rfc:`3986`),
        usually a (sub-) domain name."""
        return self.parse_url().netloc

    def data_url_mimetype(self) -> tuple[str, str] | None:
        """In case of base64 `data: URL`_ a tuple of mime-, sub-type is returned.

        ``None`` is returned if ``self.url`` isn't a `data: URL`_.

        .. _`data: URL`:
           https://developer.mozilla.org/de/docs/Web/URI/Reference/Schemes/data
        """
        url_schema = self.url.partition(",")[0]
        if not (url_schema.startswith("data:") and url_schema.endswith(";base64")):
            return None

        _type = url_schema[len("data:") : -len(";base64")]
        mtype, subtype = (_type.split("/", 1) + [""])[:2]
        return mtype, subtype

    @classmethod
    def _clean_url(cls, url: str) -> str:
        # urlsplit will raise a ValueError if url is invalid
        _url = urllib.parse.urlsplit(url)

        if _url.netloc.startswith("xn--"):
            # properly format special characters (e.g. "ä", "ö") in IDN domains
            # e.g. "xn--strung-xxa.de" becomes "störung.de"
            netloc = _url.netloc.encode().decode("idna")
            _url = _url._replace(netloc=netloc)

        _url = _url._replace(
            # if the result has no scheme, use http as default
            scheme=_url.scheme or "http",
            path=_url.path,
        )
        return _url.geturl()

    def _new_token(self) -> str:
        fields = self.validate_fields()
        del fields["token"]
        return hmac.new(
            _SECRET,
            token_encoder.encode(fields),
            hashlib.sha256,
        ).hexdigest()

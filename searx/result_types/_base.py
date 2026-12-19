# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=too-few-public-methods, missing-module-docstring
"""Basic types for the typification of results.

- :py:obj:`Result` base class
- :py:obj:`LegacyResult` for internal use only

----

.. autoclass:: Result
   :members:

.. _LegacyResult:

.. autoclass:: LegacyResult
   :members:
"""

# pyright: reportAny=false

__all__ = ["Result"]

import typing as t
import types

import re
import warnings
import datetime

from collections.abc import Callable

import msgspec

from searx import logger
from searx.urltype import URLType
from searx.image import ImageURL

log = logger.getChild("result_types")

WHITESPACE_REGEX = re.compile('( |\t|\n)+', re.M | re.U)
MAXIMUM_TITLE_LEN = 200
MAXIMUM_CONTENT_LEN = 1200
UNSET = object()


class InfoBoxURLsItem(t.TypedDict):
    # pylint: disable=missing-class-docstring
    url: str | URLType
    title: str


InfoBoxURLs = list[InfoBoxURLsItem]


class InfoBoxAttributesImage(t.TypedDict):
    # pylint: disable=missing-class-docstring
    src: str | ImageURL
    alt: str


class InfoBoxAttributesItem(t.TypedDict):
    # pylint: disable=missing-class-docstring
    label: str
    value: str
    image: t.NotRequired[InfoBoxAttributesImage]


InfoBoxAttributes = list[InfoBoxAttributesItem]

URL_FIELDS: dict[str, type[URLType]] = {
    "url": URLType,  # MainResult.url, Image.formats[ImageRef].url
    "iframe_src": URLType,  # MainResult.iframe_src
    "audio_src": URLType,  # MainResult.audio_src
    "img_src": ImageURL,  # MainResult.img_src
    "thumbnail": ImageURL,  # MainResult.thumbnail
    "thumbnail_src": ImageURL,  # Image.thumbnail_src
}


def _normalize_url_fields(result: "Result | LegacyResult"):

    # As soon we need LegacyResult not any longer, we can move this function to
    # method Result.normalize_result_fields

    for field_name, cls in URL_FIELDS.items():
        url_src: str | URLType = getattr(result, field_name, "")
        if url_src and not isinstance(url_src, cls):
            url_src = cls(url=str(url_src))
            setattr(result, field_name, url_src)

    if isinstance(result, LegacyResult) and result.infobox:
        # As soon we have InfoboxResult, we can move this function to method
        # InfoboxResult.normalize_result_fields

        infobox_urls: InfoBoxURLs = getattr(result, "urls", [])
        infobox_attributes: InfoBoxAttributes = getattr(result, "attributes", [])

        for info_url_item in infobox_urls:
            url_src = info_url_item.get("url")
            if not isinstance(url_src, URLType):
                info_url_item["url"] = URLType(url=str(url_src))

        for info_attr_item in infobox_attributes:
            image: InfoBoxAttributesImage | None = info_attr_item.get("image")
            if image:
                url_src = image.get("src")
                if url_src and not isinstance(url_src, ImageURL):
                    image["src"] = ImageURL(url=str(url_src))


def _normalize_text_field(text: t.Any, field_name: str, max_length: int) -> str:
    if text is None:
        return ""

    if not isinstance(text, str):
        text = str(text)
        log.debug("result: invalid type of field '%s': %s", field_name, text)

    text = WHITESPACE_REGEX.sub(" ", text).strip()

    # truncate too long result titles and contents
    if text and len(text) > max_length:
        # don't split at characters, but at full words instead
        # e.g. _truncate_text("hello world", 9) yields "hello" instead of "hello wor"
        text = text[:max_length].rsplit(" ", 1)[0] + " …"
    return text


def _normalize_text_fields(result: "MainResult | LegacyResult"):

    # As soon we need LegacyResult not any longer, we can move this function to
    # method MainResult.normalize_result_fields

    # Actually, a type check should not be necessary if the engine is
    # implemented correctly. Historically, however, we have always had a type
    # check here.

    result.title = _normalize_text_field(result.title, "title", MAXIMUM_TITLE_LEN)
    result.content = _normalize_text_field(result.content, "content", MAXIMUM_CONTENT_LEN)

    if result.content == result.title:
        # avoid duplicate content between the content and title fields
        result.content = ""


def _log_filter_urls_exception(msg: str, exc: Exception):
    tb: types.TracebackType = exc.__traceback__.tb_next.tb_next  # type: ignore
    log.error(
        "filter_urls - %s - ignore %s from callback: %s:%s)",
        msg,
        repr(exc),
        tb.tb_frame.f_code.co_filename,
        tb.tb_lineno,
    )


def _filter_urls(
    result: "Result | LegacyResult", filter_func: "Callable[[Result | LegacyResult, str, str], str | bool]"
):
    """Filter URL fields of a search result item, BTW normalize URLs to
    :py:obj:`searx.urltype.URLType.`"""

    # pylint: disable=too-many-branches, too-many-statements

    # As soon we need LegacyResult not any longer, we can move this function to
    # method Result.

    url_src: str | URLType
    new_url: bool | str

    for field_name, cls in URL_FIELDS.items():
        url_src = getattr(result, field_name, "")
        if not url_src:
            continue

        if not isinstance(url_src, cls):
            url_src = cls(url=str(url_src))
            setattr(result, field_name, url_src)

        try:
            new_url = filter_func(result, field_name, url_src.url)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            # pylint: disable=no-member
            _log_filter_urls_exception(f"field: {field_name}", exc)
            continue

        if not new_url:
            log.debug("filter_urls: drop field %s URL %s", field_name, url_src)
            setattr(result, field_name, "")
        elif isinstance(new_url, str):
            log.debug("filter_urls: modify field %s URL %s -> %s", field_name, url_src, new_url)
            url_src.set_url(new_url)

    # URLs in the info-box: https://docs.searxng.org/dev/result_types/infobox.html
    #
    # As soon we have InfoboxResult, we can move this function to method
    # InfoboxResult.normalize_result_fields

    old_infobox_urls: InfoBoxURLs = getattr(result, "urls", [])
    new_infobox_urls: InfoBoxURLs = []
    old_infobox_attributes: InfoBoxAttributes = getattr(result, "attributes", [])
    new_infobox_attributes: InfoBoxAttributes = []

    # InfoBoxURLs: result.urls[<list>]

    for info_url_item in old_infobox_urls:
        url_src = info_url_item.get("url")
        if not url_src:
            new_infobox_urls.append(info_url_item)
            continue
        url_src = URLType(url=str(url_src)) if not isinstance(url_src, URLType) else url_src
        info_url_item["url"] = url_src

        try:
            new_url = filter_func(result, "infobox_urls", url_src.url)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            # pylint: disable=no-member
            _log_filter_urls_exception(f"infobox_urls item: {info_url_item}", exc)
            new_url = True

        if not new_url:
            log.debug("filter_urls: drop infobox.urls[<list>] URL %s", url_src)
            continue

        if isinstance(new_url, str):
            log.debug("filter_urls: modify infobox.urls[<list>] URL %s -> %s", url_src, new_url)
            url_src.set_url(new_url)
        new_infobox_urls.append(info_url_item)

    if old_infobox_urls:
        # Infobox: replace field "urls" with the new url list
        setattr(result, "urls", new_infobox_urls)

    # InfoBoxAttributes.image: result.attributes[<list>].image[<list>].src
    image: InfoBoxAttributesImage

    for info_attr_item in old_infobox_attributes:
        image = info_attr_item.get("image", {})  # pyright: ignore[reportAssignmentType]
        if not image or not image.get("src"):
            new_infobox_attributes.append(info_attr_item)
            continue
        url_src = image["src"]
        url_src = ImageURL(url=str(url_src)) if not isinstance(url_src, ImageURL) else url_src

        try:
            new_url = filter_func(result, "infobox_attributes", url_src.url)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            _log_filter_urls_exception(f"infobox_attributes item: {info_attr_item}", exc)
            new_url = True

        if not new_url:
            log.debug("filter_urls: drop infobox.attributes[<list>].image[<list>].src URL %s", url_src)
            continue

        if isinstance(new_url, str):
            log.debug("filter_urls: modify infobox.attributes[<list>].image[<list>].src URL %s -> %s", url_src, new_url)
            url_src.set_url(new_url)

        new_infobox_attributes.append(info_attr_item)

    if old_infobox_attributes:
        # Infobox: replace field "attributes" with the new info-attribut list
        setattr(result, "attributes", new_infobox_attributes)


def _normalize_date_fields(result: "MainResult | LegacyResult"):

    if result.publishedDate:  # do not try to get a date from an empty string or a None type
        try:  # test if publishedDate >= 1900 (datetime module bug)
            _ = result.publishedDate.strftime('%Y-%m-%d %H:%M:%S%z')
        except ValueError:
            result.publishedDate = None


class Result(msgspec.Struct, kw_only=True):
    """Base class of all result types :ref:`result types`."""

    url: URLType | str | None = None
    """A link related to this *result*"""

    engine: str | None = ""
    """Name of the engine *this* result comes from.  In case of *plugins* a
    prefix ``plugin:`` is set, in case of *answerer* prefix ``answerer:`` is
    set.

    The field is optional and is initialized from the context if necessary.
    """

    def normalize_result_fields(self):
        """Normalize fields"""
        _normalize_url_fields(self)

    def __post_init__(self):
        if self.url and not isinstance(self.url, URLType):
            self.url = URLType(url=self.url)

    @property
    def urltype(self) -> URLType | None:
        """Returns :py:obj:`URLType` of the ``url`` property, if unset ``None``."""
        if not self.url:
            return None
        if not isinstance(self.url, URLType):
            # even though this condition will never be true
            self.url = URLType(url=self.url)
        return self.url

    def filter_urls(self, filter_func: "Callable[[Result | LegacyResult, str, str], str | bool]"):
        """A filter function is passed in the ``filter_func`` argument to
        filter and/or modify the URLs.

        The filter function receives the :py:obj:`result object <Result>` as
        the first argument and the field name (``str``) in the second argument.
        In the third argument the URL string value is passed to the filter function.

        The filter function is applied to all fields that contain a URL,
        in addition to the familiar ``url`` field, these include fields such as::

             ["url", "iframe_src", "audio_src", "img_src", "thumbnail_src", "thumbnail"]

        and the ``urls`` list of items of the infobox.

        For each field, the filter function is called and returns a bool or a
        string value:

        - ``True``: leave URL in field unchanged
        - ``False``: remove URL field from result (or remove entire result)
        - ``str``: modified URL to be used instead

        See :ref:`filter urls example`.

        """
        _filter_urls(self, filter_func=filter_func)

    def __hash__(self) -> int:
        """Generates a hash value that uniquely identifies the content of *this*
        result.  The method can be adapted in the inheritance to compare results
        from different sources.

        If two result objects are not identical but have the same content, their
        hash values should also be identical.

        The hash value is used in contexts, e.g. when checking for equality to
        identify identical results from different sources (engines).
        """
        return id(self)

    def __eq__(self, other: object):
        """py:obj:`Result` objects are equal if the hash values of the two
        objects are equal.  If needed, its recommended to overwrite
        "py:obj:`Result.__hash__`."""

        return hash(self) == hash(other)

    # for legacy code where a result is treated as a Python dict

    def __setitem__(self, field_name: str, value: t.Any):

        return setattr(self, field_name, value)

    def __getitem__(self, field_name: str) -> t.Any:

        if field_name not in self.__struct_fields__:
            raise KeyError(f"{field_name}")
        return getattr(self, field_name)

    def __iter__(self):

        return iter(self.__struct_fields__)

    def as_dict(self):
        return {f: getattr(self, f) for f in self.__struct_fields__}

    def defaults_from(self, other: "Result"):
        """Fields not set in *self* will be updated from the field values of the
        *other*.  If a field is set (exists) but contains an empty string
        or the value ``None``, it is also considered *not set*.
        """
        for field_name in self.__struct_fields__:
            self_val = getattr(self, field_name, UNSET)
            other_val = getattr(other, field_name, UNSET)
            if self_val is UNSET and other_val not in (UNSET, "", None):
                setattr(self, field_name, other_val)


class MainResult(Result):  # pylint: disable=missing-class-docstring
    """Base class of all result types displayed in :ref:`area main results`."""

    template: str = "default.html"
    """Name of the template used to render the result.

    By default :origin:`result_templates/default.html
    <searx/templates/simple/result_templates/default.html>` is used.
    """

    title: str = ""
    """Link title of the result item."""

    content: str = ""
    """Extract or description of the result item"""

    iframe_src: str | URLType = ""
    """URL of an embedded ``<iframe>`` / the frame is collapsible.

    To convert a standard video URL from a widely know video services into its
    embed format, have a look at :obj:`get_embedded_stream_url
    <searx.result_types.video>`.
    """

    audio_src: str | URLType = ""
    """URL of an embedded ``<audio controls>``."""

    thumbnail: str | ImageURL = ""
    """URL of a thumbnail that is displayed in the result item."""

    img_src: str | ImageURL = ""
    """URL of a image that is displayed in the result item."""

    publishedDate: datetime.datetime | None = None
    """The date on which the object was published."""

    pubdate: str = ""
    """[deprecated] String representation of :py:obj:`MainResult.publishedDate`

    Deprecated: it is still partially used in the templates, but will one day be
    completely eliminated.
    """

    length: datetime.timedelta | None = None
    """Playing duration in seconds."""

    views: str = ""
    """View count in humanized number format."""

    author: str = ""
    """Author of the title."""

    metadata: str = ""
    """Miscellaneous metadata."""

    PriorityType = t.Literal["", "high", "low"]  # pyright: ignore[reportUnannotatedClassAttribute]
    priority: "MainResult.PriorityType" = ""
    """The priority can be set via :ref:`hostnames plugin`, for example."""

    engines: set[str] = set()
    """In a merged results list, the names of the engines that found this result
    are listed in this field."""

    positions: list[int] = []
    score: float = 0
    category: str = ""
    # open_group and close_group should not manged in the Result
    # class (we should drop it from here!)
    open_group: bool = False
    close_group: bool = False

    def __post_init__(self):
        super().__post_init__()

        for field_name in ["img_src", "iframe_src", "audio_src", "thumbnail"]:
            url = getattr(self, field_name, "")
            if url and not isinstance(url, URLType):
                setattr(self, field_name, URLType(url=url))
        if self.pubdate:
            warnings.warn("ignore deprecated `pubdate`", DeprecationWarning)
            self.pubdate = ""
        self.normalize_result_fields()

    def __hash__(self) -> int:
        """Ordinary url-results are equal if their values for
        :py:obj:`Result.template`, :py:obj:`Result.url` (without scheme) and
        :py:obj:`MainResult.img_src` are equal.

        """
        if not self.urltype:
            raise ValueError(f"missing a value in field 'url': {self}")
        url = self.urltype.parse_url()
        return hash(
            f"{self.template}"
            + f"|{url.netloc}|{url.path}|{url.params}|{url.query}|{url.fragment}"
            + f"|{str(self.img_src)}"
        )

    def normalize_result_fields(self):
        super().normalize_result_fields()
        _normalize_date_fields(self)
        _normalize_text_fields(self)
        if self.engine:
            self.engines.add(self.engine)


class LegacyResult(dict[str, t.Any]):
    """A wrapper around a legacy result item.  The SearXNG core uses this class
    for untyped dictionaries / to be downward compatible.

    This class is needed until we have implemented an :py:obj:`Result` class for
    each result type and the old usages in the codebase have been fully
    migrated.

    There is only one place where this class is used, in the
    :py:obj:`searx.results.ResultContainer`.

    .. attention::

       Do not use this class in your own implementations!
    """

    # emulate field types from type class Result

    url: URLType | str | None
    engine: str

    # emulate field types from type class MainResult

    template: str
    title: str
    content: str
    img_src: str | ImageURL
    iframe_src: str | URLType
    audio_src: str | URLType
    thumbnail: str | ImageURL
    publishedDate: datetime.datetime | None
    pubdate: str  # [deprecated]
    length: datetime.timedelta | None
    views: str
    author: str
    metadata: str
    priority: "MainResult.PriorityType"
    engines: set[str]
    positions: list[int]
    score: float
    category: str
    # open_group and close_group should not manged in the Result
    # class (we should drop it from here!)
    open_group: bool
    close_group: bool

    # emulate (some) field types from infobox

    infobox: str
    urls: InfoBoxURLs | None
    attributes: InfoBoxAttributes | None

    correction: str | None
    suggestion: str | None
    engine_data: str | None

    def as_dict(self):
        return self

    def __init__(self, *args: t.Any, **kwargs: t.Any):
        super().__init__(*args, **kwargs)

        # emulate field types from type class Result
        self["url"] = self.get("url")
        self["engine"] = self.get("engine", "")

        # emulate field types from type class MainResult
        self["template"] = self.get("template", "default.html")
        self["title"] = self.get("title", "")
        self["content"] = self.get("content", "")
        self["img_src"] = self.get("img_src", "")
        self["iframe_src"] = self.get("iframe_src", "")
        self["audio_src"] = self.get("audio_src", "")
        self["thumbnail"] = self.get("thumbnail", "")
        self["publishedDate"] = self.get("publishedDate")
        if self.get("pubdate"):
            warnings.warn(f"engine {self.engine} deprecated field `pubdate`", DeprecationWarning)
        self["length"] = self.get("length")
        self["views"] = self.get("views", "")
        self["author"] = self.get("author", "")
        self["metadata"] = self.get("metadata", "")
        self["priority"] = self.get("priority", "")
        self["engines"] = self.get("engines", set())
        self["positions"] = self.get("positions", [])
        self["score"] = self.get("score", 0)
        self["category"] = self.get("category", "")

        self["open_group"] = self.get("open_group", False)
        self["close_group"] = self.get("close_group", False)

        # emulate (some) field types from infobox
        self["infobox"] = self.get("infobox", "")
        self["urls"] = self.get("urls", [])
        self["attributes"] = self.get("attributes", [])

        self["correction"] = self.get("correction", "")
        self["suggestion"] = self.get("suggestion", "")

        # emulate field "engine_data" ??
        self["engine_data"] = self.get("engine_data", {})

        # Legacy types that have already been ported to a result-type ..

        if self.get("answer"):
            warnings.warn(
                f"engine {self.engine} is using deprecated `dict` for answers"
                f" / use a class from searx.result_types.answer",
                DeprecationWarning,
            )
            self.template = "answer/legacy.html"

        self.normalize_result_fields()

    def __getattr__(self, name: str, default: t.Any = UNSET) -> t.Any:
        if default == UNSET and name not in self:
            raise AttributeError(f"LegacyResult object has no field named: {name}")
        return self[name]

    def __setattr__(self, name: str, val: t.Any):
        self[name] = val

    def __hash__(self) -> int:  # pyright: ignore[reportIncompatibleVariableOverride]

        if self.get("answer"):
            # deprecated ..
            return hash(self["answer"])

        if self.template == "images.html":
            # image results are equal if their values for template, the url and
            # the img_src are equal.
            if not self.urltype:
                raise ValueError(f"missing a value in field 'url': {self}")
            url = self.urltype.parse_url()
            return hash(
                f"{self.template}"
                + f"|{url.netloc}|{url.path}|{url.params}|{url.query}|{url.fragment}"
                + f"|{str(self.img_src)}"
            )

        if not any([self.suggestion, self.correction, self.infobox, self.engine_data]):
            # Ordinary url-results are equal if their values for template,
            # parsed_url (without schema) and img_src` are equal.

            if not self.urltype:
                raise ValueError(f"missing a value in field 'url': {self}")

            url = self.urltype.parse_url()
            return hash(
                f"{self.template}"
                + f"|{url.netloc}|{url.path}|{url.params}|{url.query}|{url.fragment}"
                + f"|{str(self.img_src)}"
            )

        return id(self)

    def __eq__(self, other: object):

        return hash(self) == hash(other)

    def __repr__(self) -> str:

        return f"LegacyResult: {super().__repr__()}"

    def normalize_result_fields(self):
        _normalize_url_fields(self)
        _normalize_date_fields(self)
        _normalize_text_fields(self)
        if self.engine:
            self.engines.add(self.engine)

    @property
    def urltype(self) -> URLType | None:
        """Returns :py:obj:`URLType` of the ``url`` property, if unset ``None``."""
        if not self.url:
            return None
        if not isinstance(self.url, URLType):
            # even though this condition will never be true
            self.url = URLType(url=self.url)
        return self.url

    def defaults_from(self, other: "LegacyResult"):
        # If a field is set (exists) but contains an empty string or the value
        # ``None``, it is also considered *not set*.
        for field_name, other_val in other.items():
            self_val = self.get(field_name, UNSET)
            if self_val is UNSET and other_val not in ("", UNSET):
                self[field_name] = other_val

    def filter_urls(self, filter_func: "Callable[[Result | LegacyResult, str, str], str | bool]"):
        """See :py:obj:`Result.filter_urls`"""
        _filter_urls(self, filter_func=filter_func)

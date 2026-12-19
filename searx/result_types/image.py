# SPDX-License-Identifier: AGPL-3.0-or-later
"""Typification of the *image* results.  Results of this type are rendered in
the :origin:`images.html <searx/templates/simple/result_templates/images.html>`
template.

.. autoclass:: Image
   :members:
   :show-inheritance:

.. autoclass:: ImageRef
   :members:

"""

# pylint: disable=too-few-public-methods
__all__ = ["Image", "ImageRef"]

import mimetypes
import types
import typing as t
from collections.abc import Callable

import msgspec

from searx.urltype import URLType
from searx.image import ImageURL
from ._base import MainResult, Result, log, LegacyResult

MimeSubType = t.Literal["png", "svg+xml", "jpeg", "bmp", "x-icon", "tiff"]

MIMESUB: dict[MimeSubType, str] = {
    "png": "PNG",
    "svg+xml": "SVG",
    "jpeg": "JPG",
    "bmp": "BMP",
    "x-icon": "ICO",
    "tiff": "TIF",
}


class ImageRef(msgspec.Struct, kw_only=True):
    """Reference to an (alternative) image format"""

    url: str | ImageURL
    """URL of the image reference."""

    subtype: MimeSubType
    """Subtype (mimetype) of the image format."""

    label: str = ""
    """Label of the reference, default is build from the uppercase of
    :py:obj:`Image.ImageRef.subtype`."""

    mtype: t.Literal["image"] = "image"

    def __post_init__(self):
        if not self.label:
            self.label = MIMESUB.get(self.subtype, self.subtype.upper())
        if self.url and isinstance(self.url, str):
            self.url = ImageURL(url=self.url)

    @property
    def urltype(self) -> URLType | None:
        """Returns :py:obj:`ImageURL` of the ``url`` property, if unset ``None``."""
        if not self.url:
            return None
        if not isinstance(self.url, URLType):
            # even though this condition will never be true
            self.url = ImageURL(url=self.url)
        return self.url


@t.final
class Image(MainResult, kw_only=True):
    """Result type suitable for displaying images.

    The images are displayed as small thumbnails in the main results list.
    Clicking on the preview opens a gallery view in which all further metadata
    for the image is displayed."""

    template: str = "images.html"

    thumbnail_src: str | ImageURL = ""
    """URL of a preview of the image."""

    resolution: str = ""
    """The resolution of the image (e.g. ``1920 x 1080`` pixel)"""

    img_format: str = ""
    """The format of the image :py:obj:`.MainResult.img_src` (e.g. ``png``)."""

    source: str = ""
    """Source of the image."""

    filesize: str = ""
    """Size of bytes in :py:obj:`human readable <searx.humanize_bytes>` notation
    (e.g. ``1MB`` for ``1024*1024`` Bytes filesize)."""

    formats: list[ImageRef] = []
    """List of links to alternative image formats."""

    def __post_init__(self):
        super().__post_init__()  # will normalize URL_FIELDS incl. self.img_src

        if not self.img_format and self.img_src:
            # automatically guess the image format based on the path of the image
            if isinstance(self.img_src, str):
                # even though this condition will never be true
                mimetype = mimetypes.guess_type(self.img_src)[0]
            else:
                mimetype = mimetypes.guess_type(self.img_src.url)[0]
            if mimetype:
                subtype = mimetype.split("/")[-1]
                if subtype in MIMESUB:
                    self.img_format = MIMESUB[subtype]
                else:
                    self.img_format = subtype.upper()

    def normalize_result_fields(self):
        super().normalize_result_fields()
        if self.thumbnail_src and not isinstance(self.thumbnail_src, URLType):
            self.thumbnail_src = ImageURL(url=self.thumbnail_src)

    def filter_urls(self, filter_func: "Callable[[Result | LegacyResult, str, str], str | bool ]"):

        for image_ref in self.formats[:]:
            if not image_ref.urltype:
                continue
            name = f"Image.formats:{image_ref.label}"
            try:
                new_url = filter_func(self, name, image_ref.urltype.url)
            except Exception as exc:  # pylint: disable=broad-exception-caught
                tb: types.TracebackType = exc.__traceback__.tb_next.tb_next  # type: ignore
                log.error(
                    "filter_urls - %s - ignore %s from callback: %s:%s)",
                    name,
                    repr(exc),
                    tb.tb_frame.f_code.co_filename,
                    tb.tb_lineno,
                )
                continue

            if not new_url:
                log.debug("filter_urls: drop field %s URL %s", name, image_ref.urltype)
                self.formats.remove(image_ref)

            elif isinstance(new_url, str):
                log.debug("filter_urls: modify field %s URL %s -> %s", name, image_ref.urltype, new_url)
                image_ref.urltype.set_url(new_url)

        return super().filter_urls(filter_func)

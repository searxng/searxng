# SPDX-License-Identifier: AGPL-3.0-or-later
"""Typification of the *video* results.  Results of this type are rendered in
the :origin:`videos.html <searx/templates/simple/result_templates/videos.html>`
template.

.. autoclass:: Video
   :members:
   :show-inheritance:
"""

# pylint: disable=too-few-public-methods
__all__ = ["Video"]

import typing as t
import urllib.parse

from searx.urltype import URLType
from ._base import MainResult


@t.final
class Video(MainResult, kw_only=True):
    """Result type suitable for displaying videos."""

    template: str = "videos.html"

    def __post_init__(self):
        super().__post_init__()

        if self.url and not self.iframe_src:
            iframe_src: str = get_embedded_stream_url(str(self.url)) or str(self.url)
            self.iframe_src = URLType(url=iframe_src)


def get_embedded_stream_url(url: str) -> str:
    """Converts a standard video URL into its embed format.

    Supported services include:

    - Youtube
    - Facebook
    - Instagram
    - TikTok
    - Dailymotion
    - Bilibili

    The function is suitable for the field :obj:`MainResult.iframe_src
    <searx.result_types.MainResult.iframe_src>`.  If ``url`` is not from one of
    the supported services, an empty string is returned.
    """
    parsed_url = urllib.parse.urlparse(url)
    iframe_src = ""

    # YouTube
    if parsed_url.netloc in ["www.youtube.com", "youtube.com"] and parsed_url.path == "/watch" and parsed_url.query:
        video_id = urllib.parse.parse_qs(parsed_url.query).get("v", [])
        if video_id:
            iframe_src = "https://www.youtube-nocookie.com/embed/" + video_id[0]

    # Facebook
    elif parsed_url.netloc in ["www.facebook.com", "facebook.com"]:
        encoded_href = urllib.parse.urlencode({"href": url})
        iframe_src = "https://www.facebook.com/plugins/video.php?allowfullscreen=true&" + encoded_href

    # Instagram
    elif parsed_url.netloc in ["www.instagram.com", "instagram.com"] and parsed_url.path.startswith("/p/"):
        if parsed_url.path.endswith("/"):
            iframe_src = url + "embed"
        else:
            iframe_src = url + "/embed"

    # TikTok
    elif (
        parsed_url.netloc in ["www.tiktok.com", "tiktok.com"]
        and parsed_url.path.startswith("/@")
        and "/video/" in parsed_url.path
    ):
        path_parts = parsed_url.path.split("/video/")
        video_id = path_parts[1]
        iframe_src = "https://www.tiktok.com/embed/" + video_id

    # Dailymotion
    elif parsed_url.netloc in ["www.dailymotion.com", "dailymotion.com"] and parsed_url.path.startswith("/video/"):
        path_parts = parsed_url.path.split("/")
        if len(path_parts) == 3:
            video_id = path_parts[2]
            iframe_src = "https://www.dailymotion.com/embed/video/" + video_id

    # Bilibili
    elif parsed_url.netloc in ["www.bilibili.com", "bilibili.com"] and parsed_url.path.startswith("/video/"):
        path_parts = parsed_url.path.split("/")

        video_id = path_parts[2]
        param_key = None
        if video_id.startswith("av"):
            video_id = video_id[2:]
            param_key = "aid"
        elif video_id.startswith("BV"):
            param_key = "bvid"

        iframe_src = (
            f"https://player.bilibili.com/player.html?{param_key}={video_id}&high_quality=1&autoplay=false&danmaku=0"
        )

    return iframe_src

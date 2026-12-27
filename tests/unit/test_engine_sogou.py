# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,disable=missing-class-docstring

from curl_cffi.requests import Headers

from searx.engines import sogou
from searx.exceptions import SearxEngineCaptchaException
from searx.extended_types import SXNG_Response
from tests import SearxTestCase


class SogouTests(SearxTestCase):

    def test_robot_check(self):
        resp = SXNG_Response()
        resp.status_code = 302
        resp.headers = Headers({"Location": "http://www.sogou.com/antispider/?m=1"})
        resp.content = b"<html><body></body></html>"

        with self.assertRaises(SearxEngineCaptchaException):
            sogou.response(resp)

    def test_other_redirect(self):
        resp = SXNG_Response()
        resp.status_code = 302
        resp.headers = Headers({"Location": "https://www.sogou.com/web?query=%2Fantispider"})
        resp.content = b"<html><body></body></html>"

        self.assertEqual(sogou.response(resp), [])

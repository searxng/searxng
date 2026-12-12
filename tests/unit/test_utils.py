# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,disable=missing-class-docstring,invalid-name

import random
import string
import lxml.etree
from lxml import html
from parameterized.parameterized import parameterized

from searx.exceptions import SearxXPathSyntaxException, SearxEngineXPathException
from searx import utils
from tests import SearxTestCase


def random_string(length, choices=string.ascii_letters):
    return ''.join(random.choices(choices, k=length))


class TestUtils(SearxTestCase):
    def test_gen_useragent(self):
        self.assertIsInstance(utils.gen_useragent(), str)
        self.assertIsNotNone(utils.gen_useragent())
        self.assertTrue(utils.gen_useragent().startswith('Mozilla'))

    def test_searxng_useragent(self):
        self.assertIsInstance(utils.searxng_useragent(), str)
        self.assertIsNotNone(utils.searxng_useragent())
        self.assertTrue(utils.searxng_useragent().startswith('SearXNG'))

    def test_extract_text(self):
        html_str = """
        <a href="/testlink" class="link_access_account">
            <span class="toto">
                <span>
                    <img src="test.jpg" />
                </span>
            </span>
            <span class="titi">
                            Test text
            </span>
        </a>
        """
        dom = html.fromstring(html_str)
        self.assertEqual(utils.extract_text(dom), 'Test text')
        self.assertEqual(utils.extract_text(dom.xpath('//span')), 'Test text')
        self.assertEqual(utils.extract_text(dom.xpath('//span/text()')), 'Test text')
        self.assertEqual(utils.extract_text(dom.xpath('count(//span)')), '3.0')
        self.assertEqual(utils.extract_text(dom.xpath('boolean(//span)')), 'True')
        self.assertEqual(utils.extract_text(dom.xpath('//img/@src')), 'test.jpg')
        self.assertEqual(utils.extract_text(dom.xpath('//unexistingtag')), '')

    def test_extract_text_allow_none(self):
        self.assertEqual(utils.extract_text(None, allow_none=True), None)

    def test_extract_text_error_none(self):
        with self.assertRaises(ValueError):
            utils.extract_text(None)

    def test_extract_text_error_empty(self):
        with self.assertRaises(ValueError):
            utils.extract_text({})  # pyright: ignore[reportArgumentType]

    def test_extract_url(self):
        def f(html_str, search_url):
            return utils.extract_url(html.fromstring(html_str), search_url)

        self.assertEqual(f('<span id="42">https://example.com</span>', 'http://example.com/'), 'https://example.com/')
        self.assertEqual(f('https://example.com', 'http://example.com/'), 'https://example.com/')
        self.assertEqual(f('//example.com', 'http://example.com/'), 'http://example.com/')
        self.assertEqual(f('//example.com', 'https://example.com/'), 'https://example.com/')
        self.assertEqual(f('/path?a=1', 'https://example.com'), 'https://example.com/path?a=1')
        with self.assertRaises(lxml.etree.ParserError):
            f('', 'https://example.com')
        with self.assertRaises(Exception):
            utils.extract_url([], 'https://example.com')

    def test_ecma_unscape(self):
        self.assertEqual(utils.ecma_unescape('text%20with%20space'), 'text with space')
        self.assertEqual(utils.ecma_unescape('text using %xx: %F3'), 'text using %xx: ó')
        self.assertEqual(utils.ecma_unescape('text using %u: %u5409, %u4E16%u754c'), 'text using %u: 吉, 世界')

    @parameterized.expand(
        [
            ('Example <span id="42">#2</span>', 'Example #2'),
            ('<style>.span { color: red; }</style><span>Example</span>', 'Example'),
            (r'regexp: (?&lt;![a-zA-Z]', r'regexp: (?<![a-zA-Z]'),
            (r'<p><b>Lorem ipsum </i>dolor sit amet</p>', 'Lorem ipsum </i>dolor sit amet</p>'),
            (r'&#x3e &#x3c &#97', '> < a'),
        ]
    )
    def test_html_to_text(self, html_str: str, text_str: str):
        self.assertEqual(utils.html_to_text(html_str), text_str)

    def test_html_to_text_with_a_style_span(self):
        html_str = """
        <a href="/testlink" class="link_access_account">
            <style>
                .toto {
                    color: red;
                }
            </style>
            <span class="toto">
                <span>
                    <img src="test.jpg" />
                </span>
            </span>
            <span class="titi">
                            Test text
            </span>
            <script>value='dummy';</script>
        </a>
        """
        self.assertIsInstance(utils.html_to_text(html_str), str)
        self.assertEqual(utils.html_to_text(html_str), "Test text")

    @parameterized.expand(
        [
            (1536, "1.50 KB"),
            (2 * 1024**5, "2048.00 TB"),
        ]
    )
    def test_humanize_bytes(self, size, expected):
        self.assertEqual(utils.humanize_bytes(size), expected)

    @parameterized.expand(
        [
            (1200, "1K"),
            (2 * 1000**5, "2000T"),
        ]
    )
    def test_humanize_number(self, size, expected):
        self.assertEqual(utils.humanize_number(size), expected)

    def test_convert_str_to_int(self):
        self.assertEqual(utils.convert_str_to_int("42"), 42)
        self.assertEqual(utils.convert_str_to_int("²"), 0)


class TestXPathUtils(SearxTestCase):  # pylint: disable=missing-class-docstring
    TEST_DOC = """<ul>
        <li>Text in <b>bold</b> and <i>italic</i> </li>
        <li>Another <b>text</b> <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAUEBAAAACwAAAAAAQABAAACAkQBADs="></li>
        </ul>"""

    def test_get_xpath_cache(self):
        xp1 = utils.get_xpath('//a')
        xp2 = utils.get_xpath('//div')
        xp3 = utils.get_xpath('//a')

        self.assertEqual(id(xp1), id(xp3))
        self.assertNotEqual(id(xp1), id(xp2))

    def test_get_xpath_type(self):
        utils.get_xpath(lxml.etree.XPath('//a'))

        with self.assertRaises(TypeError):
            utils.get_xpath([])  # pyright: ignore[reportArgumentType]

    def test_get_xpath_invalid(self):
        invalid_xpath = '//a[0].text'
        with self.assertRaises(SearxXPathSyntaxException) as context:
            utils.get_xpath(invalid_xpath)

        self.assertEqual(context.exception.message, 'Invalid expression')
        self.assertEqual(context.exception.xpath_str, invalid_xpath)

    def test_eval_xpath_unregistered_function(self):
        doc = html.fromstring(TestXPathUtils.TEST_DOC)

        invalid_function_xpath = 'int(//a)'
        with self.assertRaises(SearxEngineXPathException) as context:
            utils.eval_xpath(doc, invalid_function_xpath)

        self.assertEqual(context.exception.message, 'Unregistered function')
        self.assertEqual(context.exception.xpath_str, invalid_function_xpath)

    def test_eval_xpath(self):
        doc = html.fromstring(TestXPathUtils.TEST_DOC)

        self.assertEqual(utils.eval_xpath(doc, '//p'), [])
        self.assertEqual(utils.eval_xpath(doc, '//i/text()'), ['italic'])
        self.assertEqual(utils.eval_xpath(doc, 'count(//i)'), 1.0)

    def test_eval_xpath_list(self):
        doc = html.fromstring(TestXPathUtils.TEST_DOC)

        # check a not empty list
        self.assertEqual(utils.eval_xpath_list(doc, '//i/text()'), ['italic'])

        # check min_len parameter
        with self.assertRaises(SearxEngineXPathException) as context:
            utils.eval_xpath_list(doc, '//p', min_len=1)
        self.assertEqual(context.exception.message, 'len(xpath_str) < 1')
        self.assertEqual(context.exception.xpath_str, '//p')

    def test_eval_xpath_getindex(self):
        doc = html.fromstring(TestXPathUtils.TEST_DOC)

        # check index 0
        self.assertEqual(utils.eval_xpath_getindex(doc, '//i/text()', 0), 'italic')

        # default is 'something'
        self.assertEqual(utils.eval_xpath_getindex(doc, '//i/text()', 1, default='something'), 'something')

        # default is None
        self.assertIsNone(utils.eval_xpath_getindex(doc, '//i/text()', 1, default=None))

        # index not found
        with self.assertRaises(SearxEngineXPathException) as context:
            utils.eval_xpath_getindex(doc, '//i/text()', 1)
        self.assertEqual(context.exception.message, 'index 1 not found')

        # not a list
        with self.assertRaises(SearxEngineXPathException) as context:
            utils.eval_xpath_getindex(doc, 'count(//i)', 1)
        self.assertEqual(context.exception.message, 'the result is not a list')

    def test_altcha_solver(self):
        # copied from a real Mojeek challenge
        challenge = {
            "parameters": {
                "algorithm": "PBKDF2/SHA-256",
                "cost": 8000,
                "keyLength": 32,
                "keyPrefix": "71087e0b10d819181fc5463588a230b5",
                "nonce": "1449f02d6089fc29dac33c44aa0630cd",
                "salt": "860b25b9ee8c123e9ad20f24d9752c9e",
                "keySignature": "9945d6f881232806edf82a953e1742843b30cf9fe9d56054e1e17a9f47435aa6",
                "expiresAt": 1789121497,
            },
            "signature": "aecf8725f019643766920b67c7e21bc383d8ff166a8e1137c6b5f4d6d19d00c1",
        }
        solution = utils.solve_altcha(challenge["parameters"])  # pyright: ignore[reportArgumentType]
        self.assertIsNotNone(solution)

        key, counter = solution  # pyright: ignore[reportGeneralTypeIssues]
        self.assertEqual(key, "71087e0b10d819181fc5463588a230b5744e6b9f19b86667c71ff73a9c7567aa")
        self.assertEqual(counter, 260)


class TestJsHelpers(SearxTestCase):
    # js_find_matching_bracket
    @parameterized.expand(
        [
            # simple object
            ('{"a": 1, "b": {"c": 2}}', 0, "{", "}", 22),
            # nested with strings that contain braces
            ('{"a": "hello { world }", "b": 2}', 0, "{", "}", 31),
            # array
            ("[1, 2, [3, 4], 5]", 0, "[", "]", 16),
            # string with escaped quote
            (r'{"a": "he said \"hi\"", "b": 1}', 0, "{", "}", 30),
        ]
    )
    def test_js_find_matching_bracket(self, text, start, open_c, close_c, expected_end):
        end = utils.js_find_matching_bracket(text, start, open_c, close_c)
        self.assertEqual(end, expected_end)

    def test_js_find_matching_bracket_unbalanced(self):
        with self.assertRaises(ValueError):
            utils.js_find_matching_bracket("{a: 1", 0)

    # js_split_args
    @parameterized.expand(
        [
            ('"first", 2, {"third": 3}', ['"first"', "2", '{"third": 3}']),
            ('"a", "b,c", [1,2]', ['"a"', '"b,c"', "[1,2]"]),
            ("$", ["$"]),
            ("", []),
            ('"only"', ['"only"']),
            ('1, "two", true, null', ["1", '"two"', "true", "null"]),
        ]
    )
    def test_js_split_args(self, args_str, expected):
        self.assertEqual(utils.js_split_args(args_str), expected)

    # js_substitute_identifiers
    @parameterized.expand(
        [
            # basic
            ('{"a": a, "b": b}', [("a", 6), ("b", 14)]),
            # $ and multi-char
            ('{"first": $, "second": aa}', [("$", 10), ("aa", 23)]),
            # identifier inside a string must NOT be matched
            ('{"msg": "hello a world", "val": a}', [("a", 32)]),
            # ints, booleans and null are no identifiers
            ('{"msg": null, "val": true, "status": 1}', []),
        ]
    )
    def test_js_find_variables(self, js_obj, expected):
        result = utils.js_find_variable_positions(js_obj)
        self.assertEqual(result, expected)

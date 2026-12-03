# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,missing-class-docstring

import typing as t

from datetime import datetime
from urllib.parse import parse_qs, urlparse

import mock

from searx.engines import pubmed
from searx.result_types import Paper
from tests import SearxTestCase


def _response(articles: str) -> list[Paper]:
    xml = f"<PubmedArticleSet>{articles}</PubmedArticleSet>"
    return t.cast(list[Paper], pubmed.response(mock.Mock(content=xml.encode())))


class PubMedEngineTests(SearxTestCase):
    def test_response_metadata(self):
        results = _response("""
            <PubmedArticle>
              <MedlineCitation>
                <PMID>123</PMID>
                <Article>
                  <Journal>
                    <ISSN>1234-5678</ISSN>
                    <JournalIssue><PubDate><Year>2022</Year><Month>12</Month></PubDate></JournalIssue>
                    <Title>Journal</Title>
                  </Journal>
                  <ArticleTitle>Effect of <i>in vivo</i> H<sub>2</sub>O exposure</ArticleTitle>
                  <Abstract>
                    <AbstractText Label="BACKGROUND">A <b>complete</b> background.</AbstractText>
                    <AbstractText Label="RESULTS">A result with <i>P</i> &lt; 0.05.</AbstractText>
                  </Abstract>
                  <AuthorList>
                    <Author><ForeName>Jane</ForeName><LastName>Doe</LastName></Author>
                  </AuthorList>
                  <PublicationTypeList>
                    <PublicationType>Randomized Controlled Trial</PublicationType>
                    <PublicationType>Journal Article</PublicationType>
                  </PublicationTypeList>
                  <ArticleDate><Year>2023</Year><Month>02</Month><Day>01</Day></ArticleDate>
                </Article>
              </MedlineCitation>
              <PubmedData>
                <ArticleIdList>
                  <ArticleId IdType="doi">10.1000/test</ArticleId>
                  <ArticleId IdType="pmc">PMC1234567</ArticleId>
                </ArticleIdList>
              </PubmedData>
            </PubmedArticle>
            """)

        self.assertEqual(len(results), 1)
        paper = results[0]
        self.assertEqual(paper.title, "Effect of in vivo H2O exposure")
        self.assertEqual(paper.abstract, "BACKGROUND: A complete background. RESULTS: A result with P < 0.05.")
        self.assertEqual(paper.doi, "10.1000/test")
        self.assertEqual(paper.authors, ["Jane Doe"])
        self.assertEqual(paper.issn, ["1234-5678"])
        self.assertEqual(paper.pmid, "123")
        self.assertEqual(paper.pmcid, "PMC1234567")
        self.assertEqual(paper.type, "Randomized Controlled Trial, Journal Article")
        self.assertEqual(paper.publishedDate, datetime(2023, 2, 1))

    def test_complete_abstract(self):
        background = " ".join(f"Sentence {index} provides additional background detail." for index in range(60))
        results = _response(f"""
            <PubmedArticle>
              <MedlineCitation>
                <PMID>123</PMID>
                <Article>
                  <ArticleTitle>Title</ArticleTitle>
                  <Abstract>
                    <AbstractText Label="BACKGROUND">{background}</AbstractText>
                    <AbstractText Label="SUMMARY">The complete abstract ends here.</AbstractText>
                  </Abstract>
                </Article>
              </MedlineCitation>
            </PubmedArticle>
            """)
        paper = results[0]
        expected = f"BACKGROUND: {background} SUMMARY: The complete abstract ends here."
        self.assertGreater(len(expected), 1200)

        paper.normalize_result_fields()

        self.assertEqual(paper.abstract, expected)
        self.assertTrue(paper.content)
        self.assertLess(len(paper.content), len(paper.abstract))

    def test_missing_metadata(self):
        results = _response("""
            <PubmedArticle>
              <MedlineCitation>
                <PMID>123</PMID>
                <Article>
                  <Journal><Title>Journal</Title></Journal>
                  <ArticleTitle>Title</ArticleTitle>
                </Article>
              </MedlineCitation>
            </PubmedArticle>
            """)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "Title")
        self.assertEqual(results[0].issn, [])
        self.assertEqual(results[0].pmcid, "")

    @mock.patch.object(pubmed, "get")
    def test_request_without_pmids(self, get_mock):
        get_mock.return_value = mock.Mock(content=b"<eSearchResult><IdList /></eSearchResult>")
        params: dict[str, t.Any] = {"pageno": 1}

        pubmed.request("no matches", params)  # pyright: ignore[reportArgumentType]

        self.assertIsNone(params["url"])
        get_mock.assert_called_once()
        esearch_query = parse_qs(urlparse(get_mock.call_args.args[0]).query)
        self.assertNotIn("api_key", esearch_query)

    @mock.patch.object(pubmed, "get")
    def test_request_api_key(self, get_mock):
        get_mock.return_value = mock.Mock(content=b"<eSearchResult><IdList><Id>123</Id></IdList></eSearchResult>")
        params: dict[str, t.Any] = {"pageno": 1}

        with mock.patch.object(pubmed, "api_key", "test key"):
            pubmed.request("cancer", params)  # pyright: ignore[reportArgumentType]

        esearch_query = parse_qs(urlparse(get_mock.call_args.args[0]).query)
        efetch_query = parse_qs(urlparse(params["url"]).query)
        self.assertEqual(esearch_query["api_key"], ["test key"])
        self.assertEqual(efetch_query["api_key"], ["test key"])

# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,missing-class-docstring

import typing as t

from datetime import datetime
from urllib.parse import parse_qs, urlparse

import mock

from searx.engines import pubmed_central
from searx.result_types import Paper
from tests import SearxTestCase


class PubMedCentralEngineTests(SearxTestCase):
    def test_complete_abstract(self):
        background = " ".join(f"Sentence {index} provides additional background detail." for index in range(60))
        background += " The complete abstract ends here."
        efetch_xml = f"""
            <pmc-articleset>
              <article article-type="research-article">
                <front>
                  <journal-meta>
                    <journal-title-group><journal-title>Journal</journal-title></journal-title-group>
                    <issn pub-type="epub">1234-5678</issn>
                  </journal-meta>
                  <article-meta>
                    <article-id pub-id-type="pmcid">PMC12503546</article-id>
                    <article-id pub-id-type="pmcid-ver">PMC12503546.2</article-id>
                    <article-id pub-id-type="pmid">123</article-id>
                    <article-id pub-id-type="doi">10.1000/test</article-id>
                    <article-categories><subj-group><subject>Journal Article</subject></subj-group></article-categories>
                    <title-group><article-title>Article title</article-title></title-group>
                    <contrib-group>
                      <contrib contrib-type="author">
                        <name><given-names>Jane</given-names><surname>Doe</surname></name>
                      </contrib>
                    </contrib-group>
                    <pub-date pub-type="ppub"><day>02</day><month>02</month><year>2024</year></pub-date>
                    <pub-date pub-type="epub"><day>01</day><month>02</month><year>2023</year></pub-date>
                    <abstract>
                      <sec><title>BACKGROUND</title><p>{background}</p></sec>
                      <sec><title>SUMMARY</title><p>A labelled summary.</p></sec>
                    </abstract>
                    <custom-meta-group>
                      <custom-meta>
                        <meta-name>pmc-license-ref</meta-name><meta-value>CC BY</meta-value>
                      </custom-meta>
                    </custom-meta-group>
                  </article-meta>
                </front>
              </article>
            </pmc-articleset>
            """
        search_resp = mock.Mock()
        search_resp.json.return_value = {"esearchresult": {"idlist": ["12503546"]}}

        with (
            mock.patch.object(
                pubmed_central,
                "_get_s3_metadata",
                return_value={
                    "12503546": {
                        "txt_url": f"{pubmed_central.s3_url}/PMC12503546.2/PMC12503546.2.txt",
                        "xml_url": f"{pubmed_central.s3_url}/PMC12503546.2/PMC12503546.2.xml",
                        "pdf_url": f"{pubmed_central.s3_url}/PMC12503546.2/PMC12503546.2.pdf",
                        "media_urls": [
                            f"{pubmed_central.s3_url}/PMC12503546.2/figure.jpg",
                            f"{pubmed_central.s3_url}/PMC12503546.2/supplement.pdf",
                        ],
                    }
                },
            ),
            mock.patch.object(pubmed_central, "get", return_value=mock.Mock(content=efetch_xml.encode())),
        ):
            results = t.cast(list[Paper], pubmed_central.response(search_resp))

        self.assertEqual(len(results), 1)
        paper = results[0]
        expected = f"BACKGROUND: {background} SUMMARY: A labelled summary."
        self.assertGreater(len(expected), 500)
        self.assertEqual(paper.abstract, expected)
        self.assertTrue(paper.abstract.endswith("SUMMARY: A labelled summary."))

        paper.normalize_result_fields()

        self.assertTrue(paper.content)
        self.assertLess(len(paper.content), len(paper.abstract))
        self.assertEqual(paper.title, "Article title")
        self.assertEqual(paper.authors, ["Jane Doe"])
        self.assertEqual(paper.doi, "10.1000/test")
        self.assertEqual(paper.pmid, "123")
        self.assertEqual(paper.issn, ["1234-5678"])
        self.assertEqual(paper.journal, "Journal")
        self.assertEqual(paper.license, "CC BY")
        self.assertEqual(paper.type, "Journal Article")
        self.assertEqual(paper.publishedDate, datetime(2023, 2, 1))
        file_prefix = f"{pubmed_central.s3_url}/PMC12503546.2/PMC12503546.2"
        self.assertEqual(paper.txt_url, f"{file_prefix}.txt")
        self.assertEqual(paper.xml_url, f"{file_prefix}.xml")
        self.assertEqual(paper.pdf_url, f"{file_prefix}.pdf")
        self.assertEqual(
            paper.media_urls,
            [
                f"{pubmed_central.s3_url}/PMC12503546.2/figure.jpg",
                f"{pubmed_central.s3_url}/PMC12503546.2/supplement.pdf",
            ],
        )

    def test_result_without_s3(self):
        search_resp = mock.Mock()
        search_resp.json.return_value = {"esearchresult": {"idlist": ["123"]}}
        metadata = {"123": {"title": "Article without S3 artifacts", "abstract": "Abstract from PMC."}}

        with (
            mock.patch.object(pubmed_central, "_get_s3_metadata", return_value={}),
            mock.patch.object(pubmed_central, "_get_eutils_metadata", return_value=metadata),
        ):
            results = t.cast(list[Paper], pubmed_central.response(search_resp))

        self.assertEqual(len(results), 1)
        paper = results[0]
        self.assertEqual(paper.title, "Article without S3 artifacts")
        self.assertEqual(paper.abstract, "Abstract from PMC.")
        self.assertEqual(paper.url, "https://pmc.ncbi.nlm.nih.gov/articles/PMC123/")
        self.assertEqual((paper.txt_url, paper.xml_url, paper.pdf_url), ("", "", ""))

    @mock.patch.object(pubmed_central, "multi_requests")
    def test_s3_artifact_discovery(self, multi_requests_mock):
        response = mock.Mock(ok=True)
        response.content = b"""
            <ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
              <Contents><Key>PMC123.10/PMC123.10.txt</Key></Contents>
              <Contents><Key>PMC123.2/PMC123.2.xml</Key></Contents>
              <Contents><Key>PMC123.2/PMC123.2.json</Key></Contents>
              <Contents><Key>PMC123.2/PMC123.2.txt</Key></Contents>
              <Contents><Key>PMC123.2/figure.pdf</Key></Contents>
              <Contents><Key>PMC123.2/supplement one.xlsx</Key></Contents>
              <Contents><Key>PMC123.1/PMC123.1.pdf</Key></Contents>
            </ListBucketResult>
            """
        multi_requests_mock.return_value = [response]

        artifacts = pubmed_central._get_s3_metadata(["123"])  # pylint: disable=protected-access

        self.assertEqual(
            artifacts,
            {
                "123": {
                    "txt_url": f"{pubmed_central.s3_url}/PMC123.2/PMC123.2.txt",
                    "xml_url": f"{pubmed_central.s3_url}/PMC123.2/PMC123.2.xml",
                    "media_urls": [
                        f"{pubmed_central.s3_url}/PMC123.2/figure.pdf",
                        f"{pubmed_central.s3_url}/PMC123.2/supplement%20one.xlsx",
                    ],
                }
            },
        )

    @mock.patch.object(pubmed_central, "get")
    def test_eutils_api_key(self, get_mock):
        get_mock.return_value = mock.Mock(content=b"<pmc-articleset />")
        params: dict[str, t.Any] = {"pageno": 1}

        with mock.patch.object(pubmed_central, "api_key", "test key"):
            pubmed_central.request("cancer", params)  # pyright: ignore[reportArgumentType]
            pubmed_central._get_eutils_metadata(["123"])  # pylint: disable=protected-access

        esearch_query = parse_qs(urlparse(params["url"]).query)
        efetch_query = parse_qs(urlparse(get_mock.call_args.args[0]).query)
        self.assertEqual(esearch_query["api_key"], ["test key"])
        self.assertEqual(efetch_query["db"], ["pmc"])
        self.assertEqual(efetch_query["id"], ["123"])
        self.assertEqual(efetch_query["api_key"], ["test key"])

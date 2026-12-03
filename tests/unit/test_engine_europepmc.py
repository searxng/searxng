# SPDX-License-Identifier: AGPL-3.0-or-later
# pylint: disable=missing-module-docstring,missing-class-docstring

import typing as t

from datetime import datetime

import mock

from searx.engines import europepmc
from searx.result_types import Paper
from tests import SearxTestCase


class EuropePMCEngineTests(SearxTestCase):
    def test_pmid(self):
        response = mock.Mock()
        response.json.return_value = {
            "resultList": {
                "result": [
                    {"source": "MED", "id": "17299597", "pmid": "17299597", "title": "Native PMID"},
                    {"source": "PPR", "id": "PPR12345", "title": "Preprint"},
                ]
            }
        }

        results = t.cast(list[Paper], europepmc.response(response))

        self.assertEqual([paper.pmid for paper in results], ["17299597", ""])

    def test_response_metadata(self):
        response = mock.Mock()
        response.json.return_value = {
            "resultList": {
                "result": [
                    {
                        "source": "MED",
                        "id": "123",
                        "pmid": "123",
                        "pmcid": "PMC1234567",
                        "title": "Effect of in vivo H2O exposure",
                        "abstractText": "A complete background.",
                        "authorString": "Doe J, Smith A.",
                        "doi": "10.1000/test",
                        "license": "cc by",
                        "journalInfo": {"journal": {"title": "Journal of Testing", "issn": "1234-5678"}},
                        "firstPublicationDate": "2023-02-01",
                        "pubTypeList": {"pubType": ["Randomized Controlled Trial", "Journal Article"]},
                        "fullTextUrlList": {
                            "fullTextUrl": [
                                {
                                    "documentStyle": "pdf",
                                    "availabilityCode": "S",
                                    "url": "https://example.org/subscription.pdf",
                                },
                                {
                                    "documentStyle": "html",
                                    "availabilityCode": "OA",
                                    "url": "https://example.org/article",
                                },
                                {
                                    "documentStyle": "pdf",
                                    "availabilityCode": "OA",
                                    "url": "https://example.org/open-access.pdf",
                                },
                            ]
                        },
                    }
                ]
            }
        }

        results = t.cast(list[Paper], europepmc.response(response))

        self.assertEqual(len(results), 1)
        paper = results[0]
        self.assertEqual(paper.url, "https://europepmc.org/article/MED/123")
        self.assertEqual(paper.title, "Effect of in vivo H2O exposure")
        self.assertEqual(paper.abstract, "A complete background.")
        self.assertEqual(paper.journal, "Journal of Testing")
        self.assertEqual(paper.issn, ["1234-5678"])
        self.assertEqual(paper.authors, ["Doe J", "Smith A"])
        self.assertEqual(paper.doi, "10.1000/test")
        self.assertEqual(paper.license, "CC BY")
        self.assertEqual(paper.pmid, "123")
        self.assertEqual(paper.pmcid, "PMC1234567")
        self.assertEqual(paper.type, "Randomized Controlled Trial, Journal Article")
        self.assertEqual(paper.publishedDate, datetime(2023, 2, 1))
        self.assertEqual(paper.pdf_url, "https://example.org/open-access.pdf")

    def test_missing_metadata(self):
        response = mock.Mock()
        response.json.return_value = {"resultList": {"result": [{"source": "MED", "id": "123", "title": "Title"}]}}

        results = t.cast(list[Paper], europepmc.response(response))

        self.assertEqual(len(results), 1)
        paper = results[0]
        self.assertEqual(paper.title, "Title")
        self.assertEqual(paper.issn, [])
        self.assertEqual(paper.authors, [])
        self.assertEqual(paper.pmcid, "")
        self.assertEqual(paper.type, "")
        self.assertIsNone(paper.publishedDate)
        self.assertEqual(paper.pdf_url, "")

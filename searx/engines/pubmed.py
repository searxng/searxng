# SPDX-License-Identifier: AGPL-3.0-or-later
"""PubMed_ is primarily a citation and abstract database for biomedical and life
sciences literature. Its article pages may link to full text available from
PubMed Central or the publisher's website.

.. _PubMed: https://pubmed.ncbi.nlm.nih.gov/

Configuration
=============

.. code:: yaml

   - name: pubmed
     engine: pubmed
     shortcut: pub
     api_key: ""  # optional NCBI API key

Implementations
===============

"""

import typing as t

from datetime import datetime
from urllib.parse import urlencode

from lxml import etree

from searx.result_types import EngineResults
from searx.network import get
from searx.utils import (
    eval_xpath_getindex,
    eval_xpath_list,
    extract_text,
    ElementType,
)

if t.TYPE_CHECKING:
    from searx.extended_types import SXNG_Response
    from searx.search.processors import OnlineParams


about = {
    "website": "https://www.ncbi.nlm.nih.gov/pubmed/",
    "wikidata_id": "Q1540899",
    "official_api_documentation": {
        "url": "https://www.ncbi.nlm.nih.gov/home/develop/api/",
        "comment": "More info on api: https://www.ncbi.nlm.nih.gov/books/NBK25501/",
    },
    "use_official_api": True,
    "require_api_key": False,
    "results": "XML",
}

categories = ["science", "scientific publications"]

eutils_api = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

paging = True
page_size = 50
pubmed_url = "https://www.ncbi.nlm.nih.gov/pubmed/"
api_key: str = ""
"""Optional NCBI API key used for E-utilities requests."""


def request(query: str, params: "OnlineParams") -> None:

    args = {
        "db": "pubmed",
        "term": query,
        "retstart": (params["pageno"] - 1) * page_size,
        "retmax": page_size,
        "sort": "relevance",
    }
    if api_key:
        args["api_key"] = api_key
    esearch_url = f"{eutils_api}/esearch.fcgi?{urlencode(args)}"
    esearch_resp: "SXNG_Response" = get(esearch_url, timeout=3)
    pmids_results = etree.XML(esearch_resp.content)
    pmids: list[str] = [i.text for i in pmids_results.xpath("//eSearchResult/IdList/Id")]
    if not pmids:
        params["url"] = None
        return

    args = {
        "db": "pubmed",
        "retmode": "xml",
        "id": ",".join(pmids),
    }
    if api_key:
        args["api_key"] = api_key
    efetch_url = f"{eutils_api}/efetch.fcgi?{urlencode(args)}"
    params["url"] = efetch_url


def response(resp: "SXNG_Response") -> EngineResults:
    efetch_xml = etree.XML(resp.content)
    res = EngineResults()

    for pubmed_article in eval_xpath_list(efetch_xml, "//PubmedArticle"):

        medline_citation: ElementType = eval_xpath_getindex(pubmed_article, "./MedlineCitation", 0)
        pubmed_data: ElementType | None = eval_xpath_getindex(pubmed_article, "./PubmedData", 0, default=None)

        pmid: str = eval_xpath_getindex(medline_citation, ".//PMID", 0).text
        issn = _get_field_txt(medline_citation, "./Article/Journal/ISSN/text()")
        doi = _get_field_txt(medline_citation, ".//ELocationID[@EIdType='doi']/text()")
        pmcid = ""
        if pubmed_data is not None:
            doi = doi or _get_field_txt(pubmed_data, "./ArticleIdList/ArticleId[@IdType='doi']/text()")
            pmcid = _get_field_txt(pubmed_data, "./ArticleIdList/ArticleId[@IdType='pmc']/text()")

        res.add(
            res.types.Paper(
                url=f"https://www.ncbi.nlm.nih.gov/pubmed/{pmid}",
                title=_get_field_txt(medline_citation, ".//Article/ArticleTitle"),
                abstract=_get_abstract_text(medline_citation, "./Article/Abstract/AbstractText"),
                journal=_get_field_txt(medline_citation, "./Article/Journal/Title/text()"),
                issn=[issn] if issn else [],
                authors=_get_authors(medline_citation),
                doi=doi,
                pmid=pmid,
                pmcid=pmcid,
                type=", ".join(
                    extract_text(element) or ""
                    for element in eval_xpath_list(medline_citation, "./Article/PublicationTypeList/PublicationType")
                ),
                publishedDate=_get_publication_date(medline_citation),
            )
        )
    return res


def _get_field_txt(xml: ElementType, xpath_str: str) -> str:
    """Get the text of the first element matching the xpath, or an empty string if not found."""
    elem = eval_xpath_getindex(xml, xpath_str, 0, default="")
    return extract_text(elem, allow_none=True) or ""


def _get_abstract_text(xml: ElementType, xpath_str: str) -> str:
    """Get the text of the abstract, including section labels if present."""
    sections: list[str] = []
    for abstract_element in eval_xpath_list(xml, xpath_str):
        section = extract_text(abstract_element) or ""
        if not section:
            continue
        label = abstract_element.get("Label")
        sections.append(f"{label}: {section}" if label else section)
    return " ".join(sections)


def _get_authors(citation: ElementType) -> list[str]:
    """Extract the list of authors from the citation."""
    authors: list[str] = []
    for author in eval_xpath_list(citation, "./Article/AuthorList/Author"):
        name = " ".join(part for part in (author.findtext("ForeName"), author.findtext("LastName")) if part)
        if name:
            authors.append(name)
    return authors


def _get_publication_date(citation: ElementType) -> datetime | None:
    """Extract the publication date from the citation and convert it to a datetime object."""
    article_date = eval_xpath_getindex(citation, "./Article/ArticleDate", 0, default=None)
    if article_date is None:
        return None

    try:
        return datetime(
            year=int(article_date.findtext("Year", "")),
            month=int(article_date.findtext("Month", "")),
            day=int(article_date.findtext("Day", "")),
        )
    except ValueError:
        return None

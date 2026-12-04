# SPDX-License-Identifier: AGPL-3.0-or-later
"""`PubMed Central`_ (PMC) is a free full-text archive of biomedical and life
sciences literature.  Results include full text and supplementary files/figures
from the Open Access subset on `AWS S3`_.  Metadata is retrieved with NCBI
`E-utilities`_; an optional `API key`_ raises the request rate limit.

.. _PubMed Central: https://pmc.ncbi.nlm.nih.gov/
.. _AWS S3: https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/
.. _E-utilities: https://www.ncbi.nlm.nih.gov/books/NBK25501/
.. _API key: https://support.nlm.nih.gov/kbArticle/?pn=KA-05317

Configuration
=============

.. code:: yaml

   - name: pubmed central
     engine: pubmed_central
     shortcut: pmc
     api_key: ""  # optional NCBI API key

Implementations
===============
"""

import typing as t
from datetime import datetime
from urllib.parse import quote, urlencode

from lxml import etree

from searx.network import Request, get, multi_requests
from searx.result_types import EngineResults
from searx.utils import ElementType, extract_text

if t.TYPE_CHECKING:
    from searx.extended_types import SXNG_Response
    from searx.search.processors import OnlineParams


about = {
    "website": "https://pmc.ncbi.nlm.nih.gov/",
    "wikidata_id": "Q229883",
    "official_api_documentation": "https://www.ncbi.nlm.nih.gov/books/NBK25501/",
    "use_official_api": True,
    "require_api_key": False,
    "results": "JSON",
}

categories = ["science", "scientific publications"]
paging = True
page_size = 50
api_key: str = ""
"""Optional NCBI API key used for E-utilities requests."""

eutils_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
s3_url = "https://pmc-oa-opendata.s3.amazonaws.com"


def request(query: str, params: "OnlineParams") -> None:
    args = {
        "db": "pmc",
        "term": query,
        "retmode": "json",
        "retstart": (params["pageno"] - 1) * page_size,
        "retmax": page_size,
        "sort": "relevance",
    }
    if api_key:
        args["api_key"] = api_key
    params["url"] = f"{eutils_url}/esearch.fcgi?{urlencode(args)}"


def response(resp: "SXNG_Response") -> EngineResults:
    res = EngineResults()
    pmcids = resp.json().get("esearchresult", {}).get("idlist", [])
    if not pmcids:
        return res

    s3_items = _get_s3_items(pmcids)
    eutils_items = _get_eutils_items(pmcids)

    for pmcid in pmcids:
        eutils_item = eutils_items.get(pmcid)
        if not eutils_item:
            continue

        s3_item = s3_items.get(pmcid, {})
        res.add(
            res.types.Paper(
                url=f"https://pmc.ncbi.nlm.nih.gov/articles/PMC{pmcid}/",
                title=eutils_item.get("title", ""),
                content=eutils_item.get("abstract", ""),
                journal=eutils_item.get("journal", ""),
                issn=eutils_item.get("issn", []),
                authors=eutils_item.get("authors", []),
                doi=eutils_item.get("doi", ""),
                type=eutils_item.get("type", ""),
                publishedDate=eutils_item.get("publishedDate"),
                supplements_figures_url=s3_item.get("supplements_figures_url", []),
                txt_url=s3_item.get("txt_url", ""),
                xml_url=s3_item.get("xml_url", ""),
                pdf_url=s3_item.get("pdf_url", ""),
            )
        )

    return res


def _get_s3_items(pmcids: list[str]) -> dict[str, dict[str, t.Any]]:
    """List full-text and supplementary file/figure URLs, keyed by PMC ID."""
    urls = {pmcid: f"{s3_url}/?{urlencode({'list-type': '2', 'prefix': f'PMC{pmcid}.'})}" for pmcid in pmcids}
    responses = multi_requests([Request.get(url) for url in urls.values()])
    s3_items: dict[str, dict[str, t.Any]] = {}

    for pmcid, s3_response in zip(urls, responses):
        if isinstance(s3_response, Exception) or not s3_response.ok:
            continue
        if s3_item := _parse_s3_item(s3_response.content):
            s3_items[pmcid] = s3_item

    return s3_items


def _parse_s3_item(content: bytes) -> dict[str, t.Any]:
    """Return artifacts from the lowest-numbered version containing plain text."""
    keys = etree.XML(content).xpath("//*[local-name()='Contents']/*[local-name()='Key']/text()")
    versions: dict[str, dict[str, t.Any]] = {}

    for key in keys:
        version, separator, filename = key.partition("/")
        if not separator or not version.rsplit(".", 1)[-1].isdigit():
            continue

        s3_item = versions.setdefault(version, {})
        url = f"{s3_url}/{quote(key, safe='/')}"
        extension = filename.rsplit(".", 1)[-1]
        if extension in {"txt", "xml", "pdf"} and filename == f"{version}.{extension}":
            s3_item[f"{extension}_url"] = url
        elif filename != f"{version}.json":
            s3_item.setdefault("supplements_figures_url", []).append(url)

    for version in sorted(versions, key=lambda value: int(value.rsplit(".", 1)[1])):
        if "txt_url" in versions[version]:
            return versions[version]
    return {}


def _get_eutils_items(pmcids: list[str]) -> dict[str, dict[str, t.Any]]:
    """Get PMC publication metadata, keyed by PMC ID."""
    args = {"db": "pmc", "id": ",".join(pmcids), "retmode": "xml"}
    if api_key:
        args["api_key"] = api_key
    efetch_resp = get(f"{eutils_url}/efetch.fcgi?{urlencode(args)}")
    eutils_metadata: dict[str, dict[str, t.Any]] = {}

    for article_xml in etree.XML(efetch_resp.content).xpath("/pmc-articleset/article"):
        article_meta = article_xml.find("./front/article-meta")
        if article_meta is None:
            continue
        full_pmcid = article_meta.findtext("./article-id[@pub-id-type='pmcid']")
        if not full_pmcid:
            continue
        pmcid = full_pmcid.removeprefix("PMC")

        eutils_metadata[pmcid] = {
            "title": extract_text(article_meta.find("./title-group/article-title"), allow_none=True) or "",
            "abstract": _get_abstract(article_meta),
            "journal": extract_text(
                article_xml.find("./front/journal-meta/journal-title-group/journal-title"), allow_none=True
            )
            or "",
            "issn": article_xml.xpath("./front/journal-meta/issn/text()"),
            "authors": _get_authors(article_meta),
            "doi": article_meta.findtext("./article-id[@pub-id-type='doi']") or "",
            "type": article_meta.findtext("./article-categories/subj-group/subject")
            or article_xml.get("article-type", ""),
            "publishedDate": _get_publication_date(article_meta),
        }

    return eutils_metadata


def _get_abstract(article_meta: ElementType) -> str:
    """Extract the abstract text from the article metadata, including section titles if present."""
    parts: list[str] = []
    for element in article_meta.xpath("./abstract/p | ./abstract/sec"):
        is_section = element.tag == "sec"
        label = (extract_text(element.find("title"), allow_none=True) or "") if is_section else ""
        paragraphs = element.xpath(".//p") if is_section else [element]
        text = " ".join(filter(None, (extract_text(p, allow_none=True) for p in paragraphs)))
        if text:
            parts.append(f"{label}: {text}" if label else text)
    return " ".join(parts)


def _get_publication_date(article_meta: ElementType) -> datetime | None:
    """Extract the publication date from the article metadata."""
    date_xml = article_meta.find("./pub-date[@pub-type='epub']")
    if date_xml is None:
        return None
    try:
        return datetime(
            int(date_xml.findtext("year", "")),
            int(date_xml.findtext("month", "1")),
            int(date_xml.findtext("day", "1")),
        )
    except ValueError:
        return None


def _get_authors(article_meta: ElementType) -> list[str]:
    """Extract the list of authors from the article metadata."""
    authors: list[str] = []
    for name in article_meta.xpath("./contrib-group/contrib[@contrib-type='author']/name"):
        if author := " ".join(part for part in (name.findtext("given-names"), name.findtext("surname")) if part):
            authors.append(author)
    return authors

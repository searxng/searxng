# SPDX-License-Identifier: AGPL-3.0-or-later
"""`PubMed Central`_ (PMC) is a free full-text archive of biomedical and life
sciences literature.  Article metadata is provided, with links to parsed full
text, PDF, XML, supplements and images when available.

.. _PubMed Central: https://pmc.ncbi.nlm.nih.gov/

Configuration
=============

.. code:: yaml

   - name: pubmed central
     engine: pubmed_central
     shortcut: pmc
     timeout: 10.0
     api_key: ""  # optional NCBI API key

Implementations
===============
"""

import typing as t

from collections.abc import Iterable
from datetime import datetime
from urllib.parse import quote, urlencode

from lxml import etree

from searx.extended_types import SXNG_Response
from searx.network import Request, get, multi_requests
from searx.result_types import EngineResults
from searx.utils import ElementType, extract_text

if t.TYPE_CHECKING:
    from searx.search.processors import OnlineParams


about = {
    "website": "https://pmc.ncbi.nlm.nih.gov/",
    "wikidata_id": "Q229883",
    "official_api_documentation": {
        "url": "https://www.ncbi.nlm.nih.gov/books/NBK25501/",
        "comment": "Article files: https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/",
    },
    "use_official_api": True,
    "require_api_key": False,
    "results": "JSON",
}

categories = ["science", "scientific publications"]
paging = True
page_size = 50
api_key: str = ""
"""Optional NCBI API key used for E-utilities requests."""

eutils_api = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
s3_url = "https://pmc-oa-opendata.s3.amazonaws.com"


def request(query: str, params: "OnlineParams") -> None:
    term = query
    args = {
        "db": "pmc",
        "term": term,
        "retmode": "json",
        "retstart": (params["pageno"] - 1) * page_size,
        "retmax": page_size,
        "sort": "relevance",
    }
    if api_key:
        args["api_key"] = api_key
    params["url"] = f"{eutils_api}/esearch.fcgi?{urlencode(args)}"


def response(resp: SXNG_Response) -> EngineResults:
    res = EngineResults()
    search_result = resp.json().get("esearchresult", {})

    pmcids = search_result.get("idlist", [])
    if not pmcids:
        return res

    s3_metadata = _get_s3_metadata(pmcids)
    eutils_metadata = _get_eutils_metadata(pmcids)

    for pmcid in pmcids:
        eutils_item = eutils_metadata.get(pmcid)
        if not eutils_item:
            continue

        s3_item = s3_metadata.get(pmcid, {})
        res.add(
            res.types.Paper(
                url=f"https://pmc.ncbi.nlm.nih.gov/articles/PMC{pmcid}/",
                title=eutils_item.get("title", ""),
                abstract=eutils_item.get("abstract", ""),
                journal=eutils_item.get("journal", ""),
                issn=eutils_item.get("issn", []),
                authors=eutils_item.get("authors", []),
                doi=eutils_item.get("doi", ""),
                license=eutils_item.get("license", ""),
                pmid=eutils_item.get("pmid", ""),
                pmcid=f"PMC{pmcid}",
                type=eutils_item.get("type", ""),
                publishedDate=eutils_item.get("publishedDate", ""),
                media_urls=s3_item.get("media_urls", []),
                txt_url=s3_item.get("txt_url", ""),
                xml_url=s3_item.get("xml_url", ""),
                pdf_url=s3_item.get("pdf_url", ""),
            )
        )

    return res


def _get_s3_metadata(pmcids: list[str]) -> dict[str, dict[str, t.Any]]:
    """List full-text and media urls, keyed by PMC ID."""
    urls = {pmcid: f"{s3_url}/?{urlencode({'list-type': '2', 'prefix': f'PMC{pmcid}.'})}" for pmcid in pmcids}
    responses = multi_requests([Request.get(url) for url in urls.values()])
    items: dict[str, dict[str, t.Any]] = {}

    for pmcid, s3_response in zip(urls, responses, strict=True):
        if isinstance(s3_response, Exception) or not s3_response.ok:
            continue
        root = etree.XML(s3_response.content)
        keys = root.xpath("//*[local-name()='Contents']/*[local-name()='Key']/text()")
        versions: dict[str, dict[str, t.Any]] = {}

        for key in keys:
            version, separator, filename = key.partition("/")
            if not separator or not version.startswith(f"PMC{pmcid}."):
                continue
            if not version.rsplit(".", 1)[-1].isdigit():
                continue

            item = versions.setdefault(version, {})
            url = f"{s3_url}/{quote(key, safe='/')}"
            extension = filename.rsplit(".", 1)[-1]
            if extension in {"txt", "xml", "pdf"} and filename == f"{version}.{extension}":
                item[f"{extension}_url"] = url
            elif filename != f"{version}.json":
                item.setdefault("media_urls", []).append(url)

        for version in sorted(versions, key=lambda value: int(value.rsplit(".", 1)[1])):
            if "txt_url" in versions[version]:
                items[pmcid] = versions[version]
                break

    return items


def _get_eutils_metadata(pmcids: Iterable[str]) -> dict[str, dict[str, t.Any]]:
    """Get PMC publication metadata, keyed by PMC ID."""
    args = {"db": "pmc", "id": ",".join(pmcids), "retmode": "xml"}
    if api_key:
        args["api_key"] = api_key
    efetch_resp = get(f"{eutils_api}/efetch.fcgi?{urlencode(args)}")
    eutils_metadata: dict[str, dict[str, t.Any]] = {}

    for article_xml in etree.XML(efetch_resp.content).xpath("/pmc-articleset/article"):
        article_meta = article_xml.find("./front/article-meta")
        if article_meta is None:
            continue
        full_pmcid = article_meta.findtext("./article-id[@pub-id-type='pmcid']") or ""
        if not full_pmcid:
            continue
        pmcid = full_pmcid.removeprefix("PMC")

        license_code = next(
            iter(article_meta.xpath("./custom-meta-group/custom-meta[meta-name='pmc-license-ref']/meta-value/text()")),
            "",
        )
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
            "pmid": article_meta.findtext("./article-id[@pub-id-type='pmid']") or "",
            "license": license_code,
            "type": article_meta.findtext("./article-categories/subj-group/subject")
            or article_xml.get("article-type", ""),
            "publishedDate": _get_publication_date(article_meta),
        }

    return eutils_metadata


def _get_abstract(article_meta: ElementType) -> str:
    """Extract the abstract text from the article metadata, including section titles if present."""
    parts: list[str] = []
    for abstract in article_meta.findall("abstract"):
        for element in abstract.xpath("./p | ./sec"):
            label = ""
            paragraphs = [element]
            if element.tag == "sec":
                label = extract_text(element.find("title"), allow_none=True) or ""
                paragraphs = element.xpath(".//p")
            text = " ".join(filter(None, (extract_text(p, allow_none=True) for p in paragraphs)))
            if text:
                parts.append(f"{label}: {text}" if label else text)
    return " ".join(parts)


def _get_publication_date(article_meta: ElementType) -> datetime | None:
    """Extract the publication date from the article metadata."""
    date_xml = article_meta.find("./pub-date[@pub-type='epub']")
    if date_xml is not None:
        try:
            return datetime(
                int(date_xml.findtext("year", "")),
                int(date_xml.findtext("month", "1")),
                int(date_xml.findtext("day", "1")),
            )
        except ValueError:
            return None
    return None


def _get_authors(article_meta: ElementType) -> list[str]:
    """Extract the list of authors from the article metadata."""
    authors: list[str] = []
    for name in article_meta.xpath("./contrib-group/contrib[@contrib-type='author']/name"):
        author = " ".join(part for part in (name.findtext("given-names"), name.findtext("surname")) if part)
        if author:
            authors.append(author)
    return authors

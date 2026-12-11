"""onlinejobs.ph URLs and page parsers.

Pure functions from HTML to typed data, with no database or network, so the
Scrape Run and standalone scripts (e.g. a live structure check) can share them.
"""

import re
from datetime import UTC, date, datetime
from enum import StrEnum
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup, Tag
from markdownify import markdownify
from pydantic import BaseModel

SITE = "https://www.onlinejobs.ph"
RESULTS_PER_PAGE = 30

_ID_PATTERN = re.compile(r"-(\d+)$")
_NOT_GIVEN = {"", "n/a", "negotiable"}


class JobField(StrEnum):
    """The h3 heading of a raw field on a job page, as `raw_job_fields` keys it."""

    TYPE_OF_WORK = "TYPE OF WORK"
    WAGE = "WAGE / SALARY"
    HOURS_PER_WEEK = "HOURS PER WEEK"
    DATE_UPDATED = "DATE UPDATED"


class SearchResult(BaseModel):
    """One Search Result on a search page."""

    onlinejobs_id: int
    url: str
    title: str
    posted_at: datetime | None


class JobPage(BaseModel):
    """What a job page holds: its job section as Markdown plus the site's raw fields."""

    description_markdown: str
    type_of_work: str | None
    wage_text: str | None
    hours_per_week_text: str | None
    updated_at: date | None


class ParseError(ValueError):
    """The page does not have the structure the parser expects."""


def search_page_url(keyword: str, offset: int = 0) -> str:
    """The search page URL for a keyword; offset steps by `RESULTS_PER_PAGE`."""
    query = f"jobkeyword={quote_plus(keyword)}"
    if offset == 0:
        return f"{SITE}/jobseekers/jobsearch?{query}"
    return f"{SITE}/jobseekers/jobsearch/{offset}?{query}"


def parse_search_page(html: str) -> list[SearchResult]:
    """The Search Results on a search page; empty when the pages have run out.

    Raises ParseError if the page has no results block at all.
    """
    soup = BeautifulSoup(html, "html.parser")
    results_block = soup.select_one("div.results")
    if results_block is None:
        raise ParseError("search page has no div.results")
    return [_parse_search_result(box) for box in results_block.select("div.jobpost-cat-box")]


def _parse_search_result(box: Tag) -> SearchResult:
    link = box.find_parent("a")
    href = link.get("href") if link is not None else None
    if not isinstance(href, str):
        raise ParseError("search result has no link")
    url = urljoin(SITE, href)
    match = _ID_PATTERN.search(href.split("?")[0].rstrip("/"))
    if match is None:
        raise ParseError(f"no onlinejobs ID in {href!r}")
    heading = box.select_one("h4")
    if heading is None:
        raise ParseError(f"search result {href!r} has no title")
    for badge in heading.select("span.badge"):
        badge.decompose()
    posted = box.select_one("p[data-temp-2]")
    posted_utc = posted.get("data-temp-2") if posted is not None else None
    return SearchResult(
        onlinejobs_id=int(match.group(1)),
        url=url,
        title=heading.get_text(" ", strip=True),
        posted_at=_parse_utc(posted_utc) if isinstance(posted_utc, str) else None,
    )


def _parse_utc(text: str) -> datetime | None:
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def parse_job_page(html: str) -> JobPage:
    """The job section as Markdown plus the raw site fields. Missing or "N/A" fields are None.

    Raises ParseError if the page has no job section.
    """
    soup = BeautifulSoup(html, "html.parser")
    description = soup.select_one("#job-description")
    if description is None:
        raise ParseError("job page has no #job-description")
    fields = {
        heading: text for heading, text in _raw_fields(soup).items() if not is_not_given(text)
    }
    updated = fields.get(JobField.DATE_UPDATED)
    return JobPage(
        description_markdown=_to_markdown(description),
        type_of_work=fields.get(JobField.TYPE_OF_WORK),
        wage_text=fields.get(JobField.WAGE),
        hours_per_week_text=fields.get(JobField.HOURS_PER_WEEK),
        updated_at=_parse_site_date(updated) if updated is not None else None,
    )


def raw_job_fields(html: str) -> dict[str, str]:
    """A job page's raw field text keyed by its upper-cased h3 heading (see `JobField`)."""
    return _raw_fields(BeautifulSoup(html, "html.parser"))


def is_not_given(text: str) -> bool:
    """True for the raw field text the site shows instead of a value ("N/A", "Negotiable")."""
    return text.lower() in _NOT_GIVEN


def _raw_fields(soup: BeautifulSoup) -> dict[str, str]:
    fields: dict[str, str] = {}
    for heading in soup.select("div.job-post h3"):
        value = heading.find_next_sibling("p")
        if value is not None:
            fields[heading.get_text(" ", strip=True).upper()] = value.get_text(" ", strip=True)
    return fields


def _parse_site_date(text: str) -> date | None:
    try:
        return datetime.strptime(text, "%b %d, %Y").date()
    except ValueError:
        return None


def _to_markdown(element: Tag) -> str:
    """Markdown with plain line breaks (hard-break markers dropped) and at most one blank line."""
    markdown: str = markdownify(element.decode_contents(), heading_style="ATX", bullets="-")
    lines = [line.rstrip(" \\") for line in markdown.strip().splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

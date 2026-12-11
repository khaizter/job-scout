"""onlinejobs.ph URLs and page parsers.

Pure functions from HTML to typed data, with no database or network, so the
Scrape Run and standalone scripts (e.g. a live structure check) can share them.
"""

import re
from datetime import UTC, date, datetime
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup, Tag
from markdownify import markdownify
from pydantic import BaseModel

SITE = "https://www.onlinejobs.ph"
RESULTS_PER_PAGE = 30

_ID_PATTERN = re.compile(r"-(\d+)$")
_NO_VALUE = {"", "n/a", "negotiable"}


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
    return [_parse_card(card) for card in results_block.select("div.jobpost-cat-box")]


def _parse_card(card: Tag) -> SearchResult:
    link = card.find_parent("a")
    href = link.get("href") if link is not None else None
    if not isinstance(href, str):
        raise ParseError("search result has no link")
    url = urljoin(SITE, href)
    match = _ID_PATTERN.search(href.split("?")[0].rstrip("/"))
    if match is None:
        raise ParseError(f"no onlinejobs ID in {href!r}")
    heading = card.select_one("h4")
    if heading is None:
        raise ParseError(f"search result {href!r} has no title")
    for badge in heading.select("span.badge"):
        badge.decompose()
    posted = card.select_one("p[data-temp-2]")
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
    fields = _labeled_fields(soup)
    updated = fields.get("DATE UPDATED")
    return JobPage(
        description_markdown=_to_markdown(description),
        type_of_work=fields.get("TYPE OF WORK"),
        wage_text=fields.get("WAGE / SALARY"),
        hours_per_week_text=fields.get("HOURS PER WEEK"),
        updated_at=_parse_site_date(updated) if updated is not None else None,
    )


def _labeled_fields(soup: BeautifulSoup) -> dict[str, str]:
    """Field values keyed by their h3 label, skipping empty, "N/A" and "Negotiable"."""
    fields: dict[str, str] = {}
    for label in soup.select("div.job-post h3"):
        value = label.find_next_sibling("p")
        if value is None:
            continue
        text = value.get_text(" ", strip=True)
        if text.lower() not in _NO_VALUE:
            fields[label.get_text(" ", strip=True).upper()] = text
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

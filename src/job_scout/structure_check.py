"""Live structure check: does onlinejobs.ph still look the way the parsers expect?

Fetches one search page and the job page of its first Search Result (at most two
requests), runs the parsers and reports, field by field, whether each was found.
Saves nothing.
"""

from dataclasses import dataclass
from typing import Literal

from job_scout.fetcher import Blocked, FetchFailed, Page, PageFetcher
from job_scout.onlinejobs import (
    JobField,
    ParseError,
    is_not_given,
    parse_job_page,
    parse_search_page,
    raw_job_fields,
    search_page_url,
)

type PageKind = Literal["search", "job"]


@dataclass(frozen=True)
class FieldCheck:
    """Whether one expected field was found on one page; `detail` is its value or the problem."""

    page: PageKind
    field: str
    found: bool
    detail: str = ""


@dataclass(frozen=True)
class StructureReport:
    checks: list[FieldCheck]

    @property
    def ok(self) -> bool:
        return all(check.found for check in self.checks)

    def lines(self) -> list[str]:
        """One line per check, e.g. "job     wage            FOUND    $5 per hour"."""
        return [
            f"{c.page:<7} {c.field:<15} {'FOUND' if c.found else 'MISSING':<8} {c.detail}".rstrip()
            for c in self.checks
        ]


def check_live_structure(fetcher: PageFetcher, keyword: str = "developer") -> StructureReport:
    """Fetch a search page and its first job page, and check every expected field on each."""
    search = fetcher.fetch(search_page_url(keyword))
    if not isinstance(search, Page):
        return StructureReport([_page_failed("search", search)])
    try:
        results = parse_search_page(search.html)
    except ParseError as error:
        return StructureReport([FieldCheck("search", "results block", False, str(error))])
    if not results:
        return StructureReport([FieldCheck("search", "search result", False, "no Search Results")])
    first = results[0]
    checks = [
        FieldCheck("search", "search result", True, f"{len(results)} Search Results"),
        FieldCheck("search", "onlinejobs ID", True, str(first.onlinejobs_id)),
        FieldCheck("search", "title", bool(first.title), first.title),
        FieldCheck("search", "posted at", first.posted_at is not None, str(first.posted_at)),
    ]

    page = fetcher.fetch(first.url)
    if not isinstance(page, Page):
        return StructureReport([*checks, _page_failed("job", page)])
    try:
        job_page = parse_job_page(page.html)
    except ParseError as error:
        return StructureReport([*checks, FieldCheck("job", "job section", False, str(error))])
    raw = raw_job_fields(page.html)
    return StructureReport(
        [
            *checks,
            FieldCheck(
                "job",
                "job section",
                bool(job_page.description_markdown),
                f"{len(job_page.description_markdown)} chars of Markdown",
            ),
            _job_field("type of work", JobField.TYPE_OF_WORK, job_page.type_of_work, raw),
            _job_field("wage", JobField.WAGE, job_page.wage_text, raw),
            _job_field(
                "hours per week", JobField.HOURS_PER_WEEK, job_page.hours_per_week_text, raw
            ),
            _job_field("date updated", JobField.DATE_UPDATED, job_page.updated_at, raw),
        ]
    )


def _page_failed(page: PageKind, result: Blocked | FetchFailed) -> FieldCheck:
    return FieldCheck(page, "page", False, f"{type(result).__name__}: {result.reason}")


def _job_field(name: str, field: JobField, value: object, raw: dict[str, str]) -> FieldCheck:
    """Found if parsed; a field the site shows as "N/A" (or similar) also counts as found."""
    if value is not None:
        return FieldCheck("job", name, True, str(value))
    text = raw.get(field)
    if text is None:
        return FieldCheck("job", name, False, f"no {field.value!r} field")
    if is_not_given(text):
        return FieldCheck("job", name, True, f"shown as not given ({text!r})")
    return FieldCheck("job", name, False, f"could not parse {text!r}")

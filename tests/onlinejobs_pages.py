# ruff: noqa: E501 - synthetic HTML mirrors the real pages line for line
"""Synthetic onlinejobs.ph pages for tests.

Same tags and class names as the real pages (observed 2026-12-11), made-up text.
Real scraped pages are never committed (ADR 0002).
"""

from dataclasses import dataclass, field

SITE = "https://www.onlinejobs.ph"


@dataclass(frozen=True)
class FakeResult:
    """One Search Result on a synthetic search page."""

    onlinejobs_id: int
    title: str
    posted_manila: str = "2026-01-02 09:15:00"
    posted_utc: str = "2026-01-02 01:15:00"
    with_logo: bool = False

    @property
    def path(self) -> str:
        slug = self.title.lower().replace(" ", "-")
        return f"/jobseekers/job/{slug}-{self.onlinejobs_id}"

    @property
    def url(self) -> str:
        return SITE + self.path


def search_page(results: list[FakeResult], total: int | None = None) -> str:
    """A search page holding the given Search Results (none means pages ran out)."""
    total = len(results) if total is None else total
    search_results = "\n".join(_search_result(result) for result in results)
    return f"""<!DOCTYPE html>
<html><head><title>Jobs - OnlineJobs.ph</title></head><body>
<div class="col-md-9">
  <div class="results pt-0 pb-0 pl-0 pr-0 pr-md-3 pt-md-4">
    <div class="row"><div class="col-8"><p class="fs-12">
      Displaying {len(results)} out of {total}                  jobs                </p></div></div>
{search_results}
  </div>
  <div class="oj-pagination text-center pl-0 pt-2"><nav aria-label="Page navigation">
    <ul class="pagination"><li class="page-item active page-link"><a>1</a></li></ul>
  </nav></div>
</div>
<script>(function(){{var s='/cdn-cgi/challenge-platform/scripts/jsd/main.js?ray=x';}})();</script>
</body></html>
"""


def _search_result(result: FakeResult) -> str:
    badge = '<span class="badge full-time mt-md-0">Full Time</span>'
    body = f"""<dl class="row fs-14 d-flex justify-content-between">
        <dt class="col">
            <h4 class="fs-16 fw-700">{result.title}            {badge}            </h4>
        </dt>
        </dl>
        <p class="fs-13 mb-0" data-temp="{result.posted_manila}" data-temp-2="{result.posted_utc}">
        <em>Posted on {result.posted_manila}</em>
</p>
        <dl class="row fs-14 no-gutters align-items-top mt-2 mb-2 mt-sm-0 mb-sm-0">
        <dt class="col-auto text-center"><i class="icon icon-round-dollar fs-22 mr-2"></i></dt>
        <dd class="col">$800 USD per month</dd>
        </dl>
        <div class="desc fs-14 d-none d-sm-block">
        A short made-up teaser&#8230; <a href="{result.path}" target="_blank">See More</a>
        </div>
        <div class="job-tag"><a href='/jobseekers/search/c/x' class='badge'>Backend</a></div>"""
    if result.with_logo:
        body = f"""<div class="d-flex align-items-start">
            <div class="d-block mr-3">
                <img src="https://media.example/logo.png" class="jobpost-cat-box-logo" alt="Acme" />
            </div>
            <div class="flex-1">
                {body}
            </div>
        </div>"""
    return f"""<!-- Start -->
<a href="{result.path}" style="text-decoration: none;color:inherit;">
    <div style="position: relative;" class="jobpost-cat-box latest-job-post card-hover-default">
        {body}
    </div>
</a>
<!-- End -->"""


@dataclass(frozen=True)
class FakeJob:
    """A synthetic job page. A field set to None leaves its whole column out."""

    onlinejobs_id: int
    title: str
    type_of_work: str | None = "Full Time"
    wage: str | None = "$800 USD per month"
    hours_per_week: str | None = "40"
    date_updated: str | None = "Jan 02, 2026"
    description_html: str = "We build made-up widgets. <br />\n<br />\nApply now."
    extra_fields: dict[str, str] = field(default_factory=dict[str, str])


def job_page(job: FakeJob) -> str:
    """A job page with the given fields and job section."""
    fields = {
        "TYPE OF WORK": job.type_of_work,
        "WAGE / SALARY": job.wage,
        "HOURS PER WEEK": job.hours_per_week,
        "DATE UPDATED": job.date_updated,
        **job.extra_fields,
    }
    columns = "\n".join(
        _field_column(label, value) for label, value in fields.items() if value is not None
    )
    return f"""<!DOCTYPE html>
<html><head><title>{job.title} {job.onlinejobs_id} - OnlineJobs.ph</title></head><body>
<section class="bg-primary section-perks pt-4 position-relative"><div class="container"><div class="row">
<div class="col-12 text-center position-relative">
  <h1 class="fs-24 fw-600 text-white text-center mb-40 job__title" data-jobid="{job.onlinejobs_id}">{job.title}</h1>
  <p>Please login or register as jobseeker to apply for this job.</p>
</div></div></div></section>
<section class="bg-ltblue pt-4 pt-lg-0"><div class="container lg-container">
  <div class="card job-post shadow mb-4 mb-md-0"><div class="card-body"><div class="row">
{columns}
  </div></div></div>
  <div class="row justify-content-center"><div class="col-12"><div class="card card-jobseeker shadow-sm mb-40">
    <div class="card-header fs-18"><i class="far fa-file-alt"></i> <strong>JOB OVERVIEW</strong></div>
    <div class="card-body">
      <p id="job-description" class="job-description" data-jobid="{job.onlinejobs_id}" >
                    {job.description_html}                </p>
    </div></div></div></div>
  <div class="card card-job-post"><strong>SKILL REQUIREMENT</strong>
    <a class="card-worker-topskill" href="/x">Made-up Skill</a></div>
</div></section>
</body></html>
"""


def _field_column(label: str, value: str) -> str:
    return f"""    <div class="col-lg-3 col-md-6 border-right"><dl class="row no-gutters"><dt class="col-auto"><img src="/images/icon.jpg" alt=""></dt>
      <dd class="col-auto"><h3 class="fs-12 mb-0">{label}</h3>
        <p class="fs-18"> {value} </p></dd></dl></div>"""


def captcha_page() -> str:
    """A Cloudflare challenge page, as Cloudflare documents it (never seen from onlinejobs.ph)."""
    return """<!DOCTYPE html>
<html lang="en-US"><head><title>Just a moment...</title></head><body>
<div class="main-wrapper" role="main"><div class="main-content">
  <h1 class="zone-name-title h1">www.onlinejobs.ph</h1>
  <h2 class="h2">Verify you are human by completing the action below.</h2>
</div></div>
<script>(function(){window._cf_chl_opt={cvId: '3',cZone: 'www.onlinejobs.ph',cType: 'managed'};
var a=document.createElement('script');a.src='/cdn-cgi/challenge-platform/h/g/orchestrate/chl_page/v1?ray=x';}());</script>
</body></html>
"""

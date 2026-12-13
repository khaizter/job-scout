"""Scrape Run: one pass over the search pages for a keyword, and the command line.

Owns the stop rules, `--pages`, the run summary, the dry run and the `job-scout`
command. Uses `scraping` and `storage`, and must hold no SQL, HTTP or HTML of its own.

Nothing in `scraping` or `storage` may import from here.
"""

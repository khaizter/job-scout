"""Scraping: everything about onlinejobs.ph, and no database.

Owns page fetching (politeness, retries, captcha detection), the site's URLs and
parsers, the per-run Scraper (pagination over search pages, skip notes and fetch
counts), and the live structure check.

Must never import from `storage` or `scrape_run`, nor SQLAlchemy: it knows nothing
about what is saved.
"""

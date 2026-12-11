# Scrape onlinejobs.ph logged out, at personal scale, despite Terms §7.4

onlinejobs.ph's Terms of Use §7.4 limit use to personal use "without the use of any automated means" unless permitted; robots.txt allows the search and job pages with a 5-second crawl delay. There is no RSS feed, and email alerts need a login. We accept the risk and scrape anyway, within strict limits: never logged in, once a day, at least 5 seconds between requests, personal use only, nothing republished.

## Considered Options

- Ask OnlineJobs for permission first: not chosen for now.
- Parse the logged-in email alerts: needs an account, and would still require fetching each job page.

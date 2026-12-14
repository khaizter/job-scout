# Job Scout

A personal daily pipeline that finds onlinejobs.ph jobs worth applying to, extracts their details, and explains why each one fits the user's resume.

## Language

**Job Post**:
One job ad on onlinejobs.ph, identified by its onlinejobs ID (the number at the end of its URL).
_Avoid_: Listing, job, posting

**Search Result**:
The short summary of a **Job Post** shown on an onlinejobs.ph search page, linking to the full **Job Post**.
_Avoid_: Card, listing

**Job page**:
The onlinejobs.ph page of one **Job Post**, holding its full details. A **Scrape Run** fetches it after finding the **Job Post**'s **Search Result**.
_Avoid_: Detail page, post page

**Scrape Run**:
One pass over onlinejobs.ph search pages for a single keyword, saving any new **Job Posts** it finds and recording why it stopped.
_Avoid_: Crawl, job, sync

**Dry run**:
A **Scrape Run** tried by hand with `--dry-run --pages N`: it walks the site exactly like a real one but touches no database and makes no backup, writing what it fetched to one JSON file in `dry-runs/` instead. It counts every **Search Result** as unseen.
_Avoid_: Test run, preview

**Label**:
The user's own hand-written answer for one **Job Post**: its extraction fields plus whether they would apply. Written before seeing any model output.
_Avoid_: Ground truth, annotation

**Extraction**:
One model's answer for one **Job Post**: the same fields as a **Label**, produced by a given model and prompt. A **Job Post** has at most one **Label** but can have many **Extractions**.
_Avoid_: Prediction, output

**Tool**:
A named piece of software, programming language, framework or platform that a **Job Post** asks for, such as React, QuickBooks or Canva. Never a soft skill.
_Avoid_: Skill, technology, tag

**Eval Set**:
A fixed, versioned collection of labeled **Job Posts** that model output is scored against.
_Avoid_: Test set, dataset

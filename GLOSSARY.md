# Job Scout

A personal daily pipeline that finds onlinejobs.ph jobs worth applying to, extracts their details, and explains why each one fits the user's resume.

## Language

**Job Post**:
One job ad on onlinejobs.ph, identified by its onlinejobs ID (the number at the end of its URL).
_Avoid_: Listing, job, posting

**Search Result**:
The short summary of a **Job Post** shown on an onlinejobs.ph search page, linking to the full **Job Post**.
_Avoid_: Card, listing

**Label**:
The user's own hand-written answer for one **Job Post**: its extraction fields plus whether they would apply. Written before seeing any model output.
_Avoid_: Ground truth, annotation

**Eval Set**:
A fixed, versioned collection of labeled **Job Posts** that model output is scored against.
_Avoid_: Test set, dataset

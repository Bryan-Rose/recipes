# Tasks

## 1. Prompt

- [x] 1.1 Change the preparation rule in `SYSTEM` (`backend/app/services/imports.py`) to one short main step in the line's own words, with the fuller wording in the note and the spec's examples, "peeled and chopped" among them; verify a pytest that checks the request's system prompt for the rule, and that it fails with the old text
- [x] 1.2 Change the part-of-an-ingredient rule to put the part in the note, keeping "zested" and "juiced" as preparations; verify the same test covers it

## 2. Measure

- [x] 2.1 Run the 20 samples with the final prompt (about $0.60) and compare with today's: new preparation names at most 12, no preparation that says more than its line, and no wording lost; verify by comparing each line's words, all fields together, with the draft from today's prompt and reading every difference by hand, with the numbers and any exception in the PR body

## 3. Checks

- [x] 3.1 Run `make check-full`; verify it passes, and say in the PR body why there is no e2e journey (design decision 4)

## Workflow follow-up

- Archive the change after the PR merges.

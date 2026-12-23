# Tasks

## 1. Prompt

- [ ] 1.1 Change the preparation rule in `SYSTEM` (`backend/app/services/imports.py`) to one short main step in the line's own words, with the fuller wording in the note and the spec's examples, "peeled and chopped" among them; verify a pytest that checks the request's system prompt for the rule, and that it fails with the old text
- [ ] 1.2 Change the part-of-an-ingredient rule to put the part in the note, keeping "zested" and "juiced" as preparations; verify the same test covers it

## 2. Measure

- [ ] 2.1 Run the 20 samples with the final prompt (about $0.60) and compare with today's: new preparation names at most 12, no preparation that adds a word its line doesn't have, and no wording lost from a line's fields taken together; verify the numbers and any exception are in the PR body

## 3. Checks

- [ ] 3.1 Run `make check-full`; verify it passes, and say in the PR body why there is no e2e journey (design decision 4)

## Workflow follow-up

- Archive the change after the PR merges.

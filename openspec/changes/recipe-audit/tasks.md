# Tasks

## 1. Keep the draft

- [x] 1.1 Add the nullable, deferred `draft` column to the import record and the nullable `checked` column to recipes, with a reviewed migration; verify `test_migrations.py` passes, with a test that an import and a recipe from before the upgrade survive it with neither set
- [x] 1.2 Store the draft in `record()` for the site's three imports and the book import; verify with backend tests for each scenario of the `recipe-import` spec, and that `GET /imports/` doesn't load the column

## 2. The comparison

- [x] 2.1 Write the source readers in `services/audit.py`: stored text, a page's schema.org JSON (with sections), a page's visible text, and the reasons a recipe isn't checkable, a page cut at `MAX_TEXT` included; share the ingredient line pattern with `epub.py`; verify with pytest for each source and each reason
- [x] 2.2 Parse a source line's amounts and units: fraction signs, mixed numbers, decimals, number words, ranges, "plus", brackets, "T" and "t"; verify with a table of cases in pytest
- [x] 2.3 Give each source line its role, match ingredient lines and flag amounts, units, missing, extra and unreadable lines; verify with a pytest for each scenario on amounts, units, lines, names, added amounts, ranges and rounding in the `recipe-audit` spec, including "Freshly ground black pepper" dropped as the first, a middle and the last line (each "couldn't check"), cumin dropped after it ("missing"), a line without an amount below a story of full sentences, two ingredient blocks, a title directly above the ingredients (not flagged), "Freshly ground black pepper." with a full stop "3. Serve warm" and "15 minutes before serving, stir the sauce" without one (each a missing step), using text written for the tests rather than taken from a book
- [x] 2.4 Match steps by sentence; verify with a pytest for each step scenario, including the dropped first step, the story, the tip in the notes and the page with comments
- [x] 2.5 Compare the kept draft too and say when each flag arose; verify with pytest (in the draft, later, not known)
- [x] 2.6 Add a test that takes a clean recipe, makes one mistake at a time (amount, unit, a merged standard unit, a merged piece unit, a dropped line with and without an amount, an added line, a dropped first and last sentence, a changed number in a step) and expects a flag each time, plus the first book's two known mistakes; verify it fails when the comparison is switched off, then restore

## 3. The API

- [x] 3.1 Add the mark's content and flags, the fingerprint, `GET /recipes/{id}/audit`, and `PUT` and `DELETE /recipes/{id}/checked`, behind the login; verify with backend tests: marking, taking back, 409 on changed content, on a flag added since by a removed alias (without a kept draft, which would still recognize the line) and on a recipe without flags, and that an edit, a reorder and a unit merge end the mark, as do removing the alias a line was recognized by (again without a kept draft) and deleting the note that explained a rounded amount, while an ingredient merge doesn't
- [x] 3.2 Add `GET /audit/` with its cookbook filter and counts, and return the text read from a web page with `GET /imports/{id}`; verify with backend tests for each flagged list scenario
- [x] 3.3 Time `GET /audit/` with 4,000 synthetic recipes and with one cookbook of 100; verify they are under 30 s and 3 s, with both numbers in the PR body
- [x] 3.4 Run `npm run gen:api` and commit `schema.d.ts`; verify `make check` passes

## 4. The pages

- [x] 4.1 Show the source beside the recipe on the original page, stacked on a narrow screen, with the result, the flags, when each arose and the "Checked" button; verify with Vitest for a flagged, a clean, a photo and a never-saved import, and for a refused mark
- [x] 4.2 Add the "Check recipes" page at `/audit` with the cookbook filter and counts, and its navigation link; verify with Vitest (one cookbook, nothing flagged, a marked recipe leaves the list)
- [x] 4.3 Look at both pages in the browser at desktop and phone width; verify that long source lines wrap and nothing scrolls sideways

## 5. The book import

- [x] 5.1 Check each saved recipe in `scripts/import_book.py` and list the flags in the summary, also when the run stops; verify with pytest for each scenario of the `cookbook-import` spec
- [x] 5.2 Describe the check in `README.md`'s section on importing a cookbook and in `AGENTS.md`'s project state; verify that no text still says to compare a book's recipes only by hand (`grep`)

## 6. End to end

- [x] 6.1 Add an e2e journey: a book recipe with one wrong amount from the mock API shows in the flagged list for its cookbook, its original shows both sides and the flag, and marking it takes it off the list; verify `make e2e` passes
- [x] 6.2 Run `make check-full`; verify it passes

## 7. The trial (about $3, only after the maintainer agrees to the cost)

- [ ] 7.1 Import "Dinner in One" whole and the first five recipes of two books with other layouts into a scratch database; verify the PR body has, per kind of flag, how many were real mistakes and how many false alarms
- [x] 7.2 Compare ten of those recipes with the books themselves by eye, unflagged ones included; verify the PR body says what the check missed and whether any text was lost in the split
- [x] 7.3 Fix the rules that caused most false alarms and check the same recipes again, which is free; verify the tests of group 2 still pass and the PR body has the counts before and after

## Workflow follow-up

- Decide from the trial whether a check by Claude is worth adding, before importing the other books.
- Archive the change once its PR is merged.

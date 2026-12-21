# Tasks

## 1. Baseline (on main, before any code change)

- [x] 1.0 Verify `scratch/` is git-ignored (`git check-ignore scratch/app.db` prints the path) before copying anything into it
- [x] 1.1 Make a working copy of `scratch/app.db` and `scratch/imports/`, upgrade the copy with `alembic upgrade head`, and verify `GET /imports/` against it lists the 21 stored imports
- [x] 1.2 Write the throwaway comparison script in `scratch/` and pick up to 20 samples (about 15 stored originals, about 5 EPUB recipes as text); verify it prints the sample list and an estimated cost without calling Claude
- [x] 1.3 With the maintainer's approval of the estimated cost, run the baseline and verify one draft JSON per sample is written under `scratch/`

## 2. Shared matching rules

- [x] 2.1 Add `frontend/src/test/name-matching.json` with the spec's scenarios and edge cases, and verify it parses
- [x] 2.2 Add `app/services/matching.py` (`name_key`, `match`) with a pytest that runs every case in the shared file; verify the test fails when the accent or hyphen rule is removed, then restore
- [x] 2.3 Extend `singular`/`matchName` in `components/drafts.ts` with the hyphen and accent rules and a Vitest that runs every shared case; verify it fails when a rule is removed, then restore
- [x] 2.4 Verify the picker finds "all-purpose flour" when "all purpose flour" is typed, with a Combobox Vitest

## 3. Prompt and draft

- [x] 3.1 Remove `_lookups`/`_names` and the `db` parameter from the parse functions; rewrite `SYSTEM` (no list rules, no tags; unit rules including "T"/"t", counted-piece rule); verify with a test that stores names in every lookup table and asserts none appears in the request sent to the mocked client
- [x] 3.2 Remove `tags` from `RecipeDraft`; verify the structured-output schema has no `tags` and the existing import tests pass

## 4. Matched import response

- [x] 4.1 Add the response schema with per-line `ingredient_id`/`measurement_id`/`preparation_id` and `author_id`, no `tags`; have the import routes fill them through `match`; verify with backend tests for a matched plural, a hyphen/accent match, a new name, and an author
- [x] 4.2 Run `npm run gen:api` and commit `schema.d.ts`; verify `make check`'s contract step passes

## 5. Review screen

- [x] 5.1 Make `fromImport` apply the server's ids, keep names as pending only where the id is null, and start with no tags; verify with Vitest, including a new name used on two lines created once on save
- [x] 5.2 Update `e2e/mock-anthropic/server.py` to stop returning tags and `e2e/tests/import.spec.ts` to check that an import starts untagged, a tag can be added on the review screen, and a hyphen/accent variant matches the existing row; verify `make e2e` passes
- [x] 5.3 Update `AGENTS.md` (import matching, no tag picking) and `frontend/README.md` if it describes import matching; verify no stale mention of Claude picking tags or reusing listed names remains (`grep`)

## 6. Comparison and wrap-up

- [x] 6.1 With the maintainer's approval, run the same samples on the branch and write the report (names and matches before versus after, against saved recipes where present, count of new preparation names, and any "T"/"t" line checked against the original); verify every sample has both drafts
- [ ] 6.2 Post the report's summary on the PR and, if preparations multiplied, open a follow-up issue for a preparation rule
- [x] 6.3 Run `make check-full` and verify it passes

## Workflow follow-up

- Archive the change after the PR merges.

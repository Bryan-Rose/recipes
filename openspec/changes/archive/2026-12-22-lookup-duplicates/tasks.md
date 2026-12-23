# Tasks

## 1. Schema and settings

- [x] 1.1 Add the `ingredient_not_duplicates`, `measurement_not_duplicates` and `preparation_not_duplicates` models (`id`, `low_id`, `high_id`, foreign keys with `ON DELETE CASCADE`, check `low_id < high_id`, unique pair, `TYPE_CHECKING` imports for relationships); verify the app imports and `configure_mappers()` runs
- [x] 1.2 Generate and review the Alembic migration (empty tables, no backfill; downgrade drops them); verify `test_migrations.py` passes (drift, upgrade, downgrade, collations)
- [x] 1.3 Add `lookup_log: Path` (`RECIPES_LOOKUP_LOG`, default `lookup-changes.log`), set it to `/data/lookup-changes.log` in `backend/Dockerfile`, and add it to `.env.example`; verify `Settings()` loads with and without the variable

## 2. One transaction per change

- [x] 2.1 Split `merge_rows` (no commit) out of `merge_item`, and give lookups a `rename_item` that renames and saves the alias in one commit; verify the existing lookup, alias and merge tests still pass, and a new test that a failing step after a merge leaves the merged row in place (break it by restoring the inner commit, watch it fail, restore)

## 3. Counts and recipe lines

- [x] 3.1 Add `recipe_count` (distinct recipes) to every lookup read schema, tags included, and `cookbook_count` to authors, where an author's recipe count adds its cookbooks' recipes to its own, computed in the list query without a query per row; verify with backend tests (a recipe naming a row twice counts once; "Melissa Clark" with 2 own recipes and a 100-recipe cookbook shows 102 and 1)
- [x] 3.2 Add `GET /{kind}s/{id}/uses` (ingredients, measurements, preparations): up to three lines with their text, recipe id and name, and cookbook name and page when present; 404 for a missing row; verify with backend tests (cookbook line, line without a cookbook, more than three uses)

## 4. Rename with "Always match"

- [x] 4.1 Add `keep_old_name: bool = false` to the rename body of the aliased kinds: save the old name as an alias in the same transaction, skip it when old and new have the same `name_key`, and keep the collision and one-letter rules; verify with backend tests (alias saved and an import of the old name matches; unticked saves none; "Tablespoons" to "tablespoon" with the flag saves none and succeeds; a collision is a 409 and the rename is rolled back; renaming "T" with the flag is a 422 with nothing changed, after mapping `ShortAliasError` in the lookups router)

## 5. Not-the-same pairs

- [x] 5.1 Add `POST` and `DELETE /{kind}s/{id}/not-duplicates/{other_id}` for the three kinds, storing the pair in order (a POST of a stored pair succeeds and changes nothing), and `not_duplicates: [{id, name}]` on their read schemas; verify with backend tests (either click order stores one pair; a repeated POST succeeds; 404 missing row; 422 same row; delete 204 and missing pair 404; rename keeps the pair; merge and delete remove it by cascade)

## 6. Suggestions

- [x] 6.1 Write `services/duplicates.py` with the three hints (word order with every word singular; letter distance 0/1/2 by the shorter key's length 3/6; name ending, not for preparations), grouping (union-find for the first two, name-ending pairs alone, not-the-same pairs dropped, a group holding a not-the-same pair split into its pairs) and ranking (hint, total recipe count, name); verify with pytest covering every scenario in the `lookup-duplicates` spec's hint, grouping and ranking requirements
- [x] 6.2 Add `GET /{kind}s/duplicates?cookbook_id=` for the three kinds, registered before `/{id}` so the path isn't read as an id, with the cookbook filter (a name used by that cookbook's recipes only); verify with backend tests (filter scenario, unknown cookbook, authors and tags have no such route)
- [x] 6.3 Time the endpoint on 2,000 synthetic ingredients and write the number in the PR body; verify the number is there (the switch to deletion keys waits for real data, per design decision 1)

## 7. Merging a group

- [x] 7.1 Add `POST /{kind}s/duplicates/merge` (`keep_id`, `keep_name?`, `merge_ids`, `not_same_ids`) per design decision 4, returning the kept row and the removed ids, all in one commit; verify with backend tests for each spec scenario (merge, rename while merging, case fix without alias (also when the fixed name is the less used one, so `keep_id` is merged into it), typed stored name merges every ticked row, unticked stored as not the same, a one-letter old name renamed with no alias and no error, one test per row of design decision 4's kept-row table (outside row by exact name and by key, ticked group row by key including a case fix beside an outside same-key row, ticked group row's own alias, unticked group row 422, no match), the old-name alias skipped for a ticked sibling merged first and for an unticked sibling that still holds the key, a failure leaves the whole group unchanged; `keep_id` also in `not_same_ids` or `merge_ids` is a 422 with nothing changed)

## 8. Change log

- [x] 8.1 Append one tab-separated line (UTC time, username, kind, action, names, recipe count) after each merge, rename, group merge and not-the-same add or remove commits, from both pages' routes, with a write error logged by `logger.exception` and not raised; verify with backend tests (a merge's line; an unwritable path still saves the merge and logs the error)
- [x] 8.2 Update `AGENTS.md`'s project state for the backend changes (not-the-same pairs, suggestions, group merge, rename flag, counts, change log setting); verify no stale description remains (`grep`)

## 9. API contract

- [x] 9.1 Run `npm run gen:api`, commit `schema.d.ts`, and verify `make check`'s contract step passes
- [x] 9.2 Run `make fuzz` and verify it passes with the new routes (exclude nothing unless one breaks the session, per the fuzz suite's comments)

## 10. Lookups page

- [x] 10.1 Add the search box (names and aliases, contains, ignoring case and accents) and recipe and cookbook counts on each row; verify with Vitest (the spec's search and count scenarios)
- [x] 10.2 Replace the "Merge into" `<select>` with the Combobox; verify with a Vitest that types "green on" and merges into the picked row
- [x] 10.3 Offer "Always match" on rename, unticked, hidden when the old name has fewer than two letters or the same key as the new one; verify with Vitest (ticked sends `keep_old_name`, unticked doesn't, "T" and a case-only fix show no box)
- [x] 10.4 List each row's not-the-same rows with a remove button; verify with a Vitest that removes one

## 11. Duplicates page

- [x] 11.1 Add `/lookups/duplicates`, linked from the Lookups page: tabs for the three kinds, a cookbook filter, the count and a Recompute button; give its query the `meta` flag that `queryClient.ts`'s global invalidation skips, and note that exception in `AGENTS.md`'s caching section; verify with Vitest (no Authors tab; a mutation doesn't refetch the groups; Recompute does)
- [x] 11.2 Show each group's names with counts and ticked boxes, the keep box pre-filled with the most used name (set in one place) and always holding a ticked name, and "show recipes" fetching `/uses`; verify with Vitest (the spec's names, keep box and recipe line scenarios, including unticking the kept name, and Merge disabled with typed text but no ticked name)
- [x] 11.3 Merge a group and mark a group not the same, dropping that group and every group naming a removed row from the cached list; verify with Vitest (count goes from 14 to 13; the other group naming a merged row leaves; a failed merge reports and keeps the group)
- [x] 11.4 Select several groups and merge them after one summary (names, kept name, recipe counts), one request per group, skipping a selected group that names a row an earlier request removed, reporting which merged, were skipped or failed; verify with Vitest (nothing sent before confirming; two groups sharing "potato" send one request and report one skipped; one failure leaves the rest merged and the failed group listed)
- [x] 11.5 Update `frontend/README.md` if it covers the Lookups page or caching; verify no stale description remains (`grep`)

## 12. End to end

- [x] 12.1 Add an e2e journey: create a book's worth of near-duplicate ingredients through the API, merge a suggested group, mark another not the same, remove that pair on the Lookups page and see it suggested again after Recompute; verify `make e2e` passes
- [x] 12.2 Run `make check-full` and verify it passes

## Workflow follow-up

- Add the `review:deep` label to the build PR: it has a migration and changes the transaction boundaries of `merge_item`.
- Archive the change after the build PR merges, and verify the archived specs.

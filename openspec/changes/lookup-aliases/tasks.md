# Tasks

## 1. Schema

- [ ] 1.1 Add the four alias models (name, unique key, row foreign key with `ON DELETE CASCADE`, relationships on both sides with `TYPE_CHECKING` imports) and verify the app imports and `configure_mappers()` runs
- [ ] 1.2 Generate and review the Alembic migration; verify `test_migrations.py` passes (drift, upgrade and downgrade)

## 2. Matching and conflicts

- [ ] 2.1 Make `match` check aliases after names, and add alias cases to `frontend/src/test/name-matching.json`; verify the pytest over the shared cases passes and fails when the alias step is removed, then restore
- [ ] 2.2 Refuse creating or renaming a row to a name whose key is an alias key, and adding an alias whose key is a row name's key (409); refuse aliases whose key has fewer than two letters, including padded ones like "t " and "-t" (422 on `POST /recipes`); verify with backend tests for each kind
- [ ] 2.3 Note beside `name_key` that a rule change needs a migration recomputing alias keys; verify the comment is there

## 3. API

- [ ] 3.1 Add `aliases` to the four lookup read schemas and `DELETE /{kind}s/{id}/aliases/{alias_id}`; verify with backend tests (list shows aliases, remove 204, other row's alias 404, recipes unchanged after removal)
- [ ] 3.2 Make `merge_item` move aliases and record the merged name, skipping keys already covered and keys another row's name holds; verify with backend tests (alias added, aliases moved, hyphen-only variant not added, merge succeeds without the alias when a third row "Scallions" exists, merging "t" adds no alias, tag merge unchanged)
- [ ] 3.3 Accept `aliases` on `POST /recipes` lines and `author_alias` on the recipe, committed with the recipe; verify with backend tests (alias saved, conflict rolls back recipe and alias, nested line routes reject the field)
- [ ] 3.4 Run `npm run gen:api`, commit `schema.d.ts`, and verify `make check`'s contract step passes
- [ ] 3.5 Check the Schemathesis fuzz suite still passes with the new routes and fields (`make fuzz`)

## 4. Frontend

- [ ] 4.1 Make `matchName` and the Combobox find rows through aliases and label them "name (alias)"; verify with Vitest over the shared cases and a Combobox test
- [ ] 4.2 List aliases with a remove button on the Lookups page; verify with a Vitest that removes one
- [ ] 4.3 Keep imported names on review-screen rows, show the unticked "Always match" box when a pick replaces a pending name (ingredient, measurement, preparation, author), and send ticked ones on save; verify with Vitest (ticked sends, unticked doesn't, None or "Don't add" shows no box, a one-letter imported name shows no box)

## 5. Seeding and docs

- [ ] 5.1 Add starter measurement aliases to `scripts/seed_lookups.py`, rerunnable and collision-safe; verify with a test that runs it twice, that "tbsp" matches "tablespoon" and "tsp" matches "teaspoon", and that neither "T" nor "t" is seeded
- [ ] 5.2 Update `AGENTS.md` (merge records aliases, alias matching) and `frontend/README.md` if it covers lookups; verify no stale description remains (`grep`)

## 6. End to end

- [ ] 6.1 Add e2e journeys: tick the box on one import and see the next import match through the alias; merge two rows, see the alias, remove it, and see the next import show the name as new; verify `make e2e` passes
- [ ] 6.2 Run `make check-full` and verify it passes

## Workflow follow-up

- Archive the change after the PR merges, after `import-matching-in-code` is archived (this change adds to the specs that one creates).

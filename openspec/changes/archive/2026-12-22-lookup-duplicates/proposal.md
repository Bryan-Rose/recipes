# Proposal

## Why

The EPUB bulk import (#231) loads 31 books, about 3,500 recipes, with no review screen, so each book adds a few hundred
new ingredient, measurement and preparation names, many of them near duplicates of names already stored. The Lookups
page can't clean that up: it has no search or usage counts, "Merge into" is a plain list of every other row, and
nothing points out which names look like duplicates. Each book's names need to be cleaned up before the next one loads,
so that the aliases saved by merges (`lookup-aliases`) make later books match better.

## What Changes

- A new **Duplicates page** suggests groups of likely duplicate names for one kind at a time (ingredients,
  measurements, preparations), in one ranked list, built from three hints: the same words in another order, a name a
  letter or two off (fewer for short names), and a name that ends with another stored name (not for preparations,
  where merging would drop words, #235). Suggestions are computed when the page opens and on a "Recompute" button,
  not after every merge; a merge drops the groups it settles at once. The hints are for this
  page only; matching on import and in the pickers doesn't change.
- The page can be limited to the names that are new from one cookbook, and counts the suggestions left.
- Each group lists its names with how many recipes use each, a box per name, a "keep" box pre-filled with the most used
  name, and the recipe lines that use each name on demand. Merge folds the ticked names into the kept one, saving
  aliases as merges already do. Typing a new name in the keep box also renames the kept row and remembers its old name.
- **Not the same** stores the group's pairs so they aren't suggested again. The Lookups page lists those pairs on each
  row, where any pair can be removed.
- Merging several groups at once shows one summary to confirm. A single group merges without a confirm. There's no
  undo.
- Every merge, rename and "not the same" from either page is appended as one line to a plain text log on the server,
  so a mistake can be found and fixed by hand.
- The **Lookups page** gains a search box, usage counts on each row, a searchable "Merge into" and, when renaming, an
  "Always match the old name" box that keeps the old name as an alias.

## Capabilities

### New Capabilities

- `lookup-duplicates`: suggesting likely duplicate lookup names, merging or dismissing them, the stored "not the same"
  pairs, and the log of lookup changes.

### Modified Capabilities

- `lookups`: adds search and usage counts on the Lookups page, a searchable merge target, and renaming a row while
  keeping its old name as an alias.

## Impact

- Backend: a "not the same" table per kind and a migration (empty tables, no backfill); a suggestions endpoint per kind,
  optionally limited to a cookbook; usage counts on lookup reads; the rename route takes an optional "keep the old name"
  flag; merge and rename write the change log (a new path setting beside `RECIPES_IMAGES_DIR`, under `/data` in Docker);
  tests including migration tests.
- Frontend: the new Duplicates page and its route, the Lookups page (search, counts, Combobox for "Merge into", rename
  box, "not the same" list), regenerated `schema.d.ts`, Vitest.
- E2E: a journey that loads a book's worth of near duplicates, merges a suggested group, dismisses another, and removes
  that dismissal on the Lookups page.
- Tracked in #241. Depends on `lookup-aliases` (#233, done). Blocks #231.

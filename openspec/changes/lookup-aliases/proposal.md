# Proposal

## Why

Once imports stop sending stored names to Claude (`import-matching-in-code`), a synonym or variant spelling ("scallion"
when the collection has "green onion") comes in as a new name every time. A merge fixes the duplicate but forgets the
name, so the same synonym returns on the next import, and in the #231 bulk import it would return in each of 31 books.
The app needs to remember the user's decision that two names mean the same thing, before any bulk import runs.

## What Changes

- Ingredients, measurements, preparations and authors can each have **aliases**: other names that match the row. Tags
  have none, since imports no longer set tags.
- Matching (imports and pickers) finds a row by its name or by any of its aliases, under the same rules (case, spaces,
  hyphen versus space, accents, plural last word).
- Merging a row into another records the merged row's name as an alias of the row it was merged into, and moves the
  merged row's own aliases there too.
- On the review screen, replacing a pending imported name with an existing row shows an "Always match …" box,
  unticked by default. Ticking it saves the imported name as an alias of the chosen row, in the same save as the recipe.
  The same box appears beside a pending author.
- The Lookups page shows each row's aliases and lets the user remove any alias at any time. Pickers show a match found
  through an alias as "green onion (scallion)".
- An alias and a row of the same kind can't share a name: adding such an alias, or creating or renaming a row to an
  existing alias, is refused.
- `seed_lookups` adds starter measurement aliases ("tbsp", "tsp", "oz", "lb", "g", "ml" and similar).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `lookups` (created by `import-matching-in-code`): adds aliases, alias-aware matching, aliases from merges, removing
  aliases and the name-conflict rule.
- `recipe-import` (created by `import-matching-in-code`): adds the review screen's "Always match …" box.

## Impact

- Backend: four new alias tables and a migration (empty tables, no backfill); `services/lookups.py` (merge, conflict
  checks); the matcher from `import-matching-in-code`; lookup read schemas gain `aliases`; a route to remove an alias;
  `POST /recipes` accepts the imported names to remember; `scripts/seed_lookups.py`; tests including migration tests.
- Frontend: Lookups page (list and remove aliases), Combobox (alias matches and their label), review screen (the box),
  regenerated `schema.d.ts`, Vitest; shared matching cases gain alias cases.
- E2E: a journey that ticks the box on one import and sees the next import match through the alias, and one that merges
  and then removes the alias.
- Tracked in #233. Depends on `import-matching-in-code` (#232). Blocks #231.

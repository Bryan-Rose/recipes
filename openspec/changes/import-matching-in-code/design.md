# Design

## Context

See proposal.md - Why. Today `services/imports.py` builds each request from `SYSTEM` (the fixed `system=` parameter)
and a user message that starts with `_lookups(db)`, every stored measurement, ingredient, preparation, author and tag
name, followed by the recipe. Claude's reply is constrained to the `RecipeDraft` JSON schema (`schemas/imports.py`), which
holds names only. The router wraps it as `RecipeImport` (draft + usage + `import_id` + image). The browser then matches
names to rows in `fromImport` (`components/drafts.ts`) with `matchName` (case, then the singular of the last word), and
any name left over becomes `pending` and is created when the recipe is saved (`routes/CreateRecipeForm.tsx`).

`matchName` is also what the lookup pickers use as the user types (`components/Combobox.tsx`, #223), so a browser copy of
the rules stays whatever happens to imports.

## Goals / Non-Goals

**Goals:**
- One server-side matcher that the review screen and the #231 bulk loader both use.
- Browser and server apply exactly the same rules, checked by shared test cases.
- Evidence, from a before-and-after run, that drafts did not get worse.

**Non-Goals:**
- Aliases, synonyms or learned matches (the `lookup-aliases` change).
- Prompt caching or the Batches API (left to #231).
- Refusing near-duplicate rows on create or rename. The pickers find the existing row as the user types, and a merge
  fixes any that slip through.

## Decisions

### 1. Nothing from the database goes into the prompt

`_lookups` and `_names` are removed, and `parse_text` / `parse_photos` (and the URL path) no longer take `db`. The user
message is just the recipe (text, photos, or the page's Recipe JSON or text). The `SYSTEM` text changes:
- The "Reuse a name from the existing lists below" paragraph and both tag and author list instructions go.
- New rules: units as full singular words, naming the case-only pair outright ("T" or "Tbsp" is tablespoon, "t" or
  "tsp" is teaspoon, decided by the original's letter case), because matching ignores case and can't tell them apart
  later; counted pieces use the piece as the measurement, whole items use "whole";
  names short, lowercase, singular, as the recipe names them (kept from today).
- `tags` is removed from the bullet list and from `RecipeDraft`.

*Alternative:* keep the small closed lists (measurements, tags) in the prompt. Rejected: tags are now human-only, and a
fixed unit rule does the measurement list's job without tying the prompt to the database.

### 2. A matcher module on the server

A new `app/services/matching.py` holds:
- `name_key(name) -> str`: lower-case, trim, Unicode NFKD with combining marks removed, `-` replaced by a space, then the
  last word made singular by the same endings as `singular()` in `drafts.ts`.
- `match(db, model, name) -> row | None`: an exact case-insensitive match first (the `NOCASE` unique index), else the
  oldest row whose `name_key` equals the name's.

The second step loads that kind's names once per call. With a few thousand rows that is cheap. The bulk loader can pass
a preloaded list if it shows up in timings; that's #231's call. No stored key column, because aliases (change 2) bring
their own table and nothing else needs one yet.

*Alternative:* match in SQL with a stored normalized column. Rejected for now: it needs a migration and a backfill for a
dataset small enough to scan.

### 3. The import response carries matched ids

`RecipeDraft` stays Claude's output schema, names only. The response becomes its own schema:
- each ingredient line: the draft fields plus `ingredient_id`, `measurement_id`, `preparation_id` (null when the name is
  new or, for preparation, absent);
- `author_id` beside `author`;
- usage, `import_id` and image as today; no `tags`.

`RecipeImport` stops subclassing `RecipeDraft` so the two can't drift into each other. `fromImport` copies ids across and
keeps a name as `pending` only where its id is null, so the review screen behaves as now.

*Alternative:* keep matching in the browser and give the bulk loader a Python copy (option A in exploration). Rejected:
bulk and review would only agree as long as two copies stayed in step, and bulk has no person checking it.

### 4. One set of test cases for both matchers

`frontend/src/test/name-matching.json` lists `[name, stored, matches]` cases (the spec's scenarios plus edge cases:
"glass"/"glasses", "berries", accents, hyphens, word order). Vitest imports it (enable `resolveJsonModule` if the
bundler-mode default doesn't) and runs each case through `matchName`. pytest reads the same file by path from the repo
root and runs each case through `match`. It lives under `frontend/` because the frontend Docker build type-checks `src/`
and can't see files outside it. The backend image doesn't run tests, so a path out of `backend/` is fine there.

### 5. The before-and-after check

A throwaway script in `scratch/` (which holds a copy of the server's database; `.gitignore` lists it, so it is never committed) runs samples through the parse functions and
writes each draft as JSON. Samples: about 15 of the server's stored originals in `scratch/imports/` (photos and the one
page; the page's text goes through `services/fetch.page_text` as a live import would) and about 5 EPUB recipes from
`scratch/Dinner_in_One_-_Melissa_Clark.epub` sent as text. Up to 20 in all.

- **Baseline:** run on `main` before any prompt change, against a working copy of `scratch/app.db` upgraded to head, so
  Claude sees the server's real lists.
- **After:** run the same samples on the branch, against the same copy, then apply the new matcher.
- **Report:** per sample, ingredient, measurement and preparation names and whether each matched an existing row, before
  versus after; for samples with a saved recipe, how each compares to what the user saved. Counts of new preparation
  names, to judge whether preparations need their own rule. A summary goes in the PR.

Each run costs money and needs the maintainer's approval before it starts.

## Risks / Trade-offs

- [Synonyms and spelling variants come in as new names until aliases ship] → Change 2 follows before #231. Until then,
  pick the existing row on the review screen or merge afterwards.
- [Preparations multiply ("finely chopped", "chopped finely")] → The comparison counts them. A rule, such as qualifiers
  into the line note, is a follow-up if the numbers call for it.
- [Claude names things less consistently without the list to copy] → The naming rules are now explicit. The comparison
  shows whether that is enough.
- [The two matchers drift] → Shared test cases fail CI on any difference they cover.
- [A matched row is deleted between parse and save] → Saving fails with the usual error and the user picks again. Rare
  with a few users.

## Migration Plan

No database change. The import response shape changes, and the frontend ships in the same PR, so there is no window where
an old browser meets a new server beyond a page reload. Rollback is a revert.

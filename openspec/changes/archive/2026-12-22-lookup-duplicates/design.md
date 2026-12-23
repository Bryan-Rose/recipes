# Design

## Context

See proposal.md - Why. Today `services/lookups.py` has `merge_item`, which re-points references, moves aliases and
saves the merged name as an alias (from `lookup-aliases`), all in one transaction, plus the alias collision checks.
`services/matching.py` has `name_key`. Lookup lists load whole (`GET /{kind}s/`), and the frontend refetches every query
after any mutation (`queryClient.ts`). The Lookups page renames with `PATCH /{kind}s/{id}` and merges through a plain
`<select>`. Cookbooks already return a `recipe_count`.

## Goals / Non-Goals

**Goals:**
- Clean up one book's new names (a few hundred) in one sitting, with the list getting shorter as the user works.
- Keep every merge going through `merge_item`, so aliases and collision rules behave the same on both pages.

**Non-Goals:**
- Adding an alias by hand. Renaming with "Always match" and merging cover the bulk import.
- Undo. The bulk summary and the change log are the safeguard.
- Suggestions for synonyms ("scallion" and "green onion"), or for names with no near twin.
- A "why it was suggested" label, and keyboard shortcuts.
- Authors on the Duplicates page.

## Decisions

### 1. Suggestions are computed per request, comparing every pair

`GET /{kind}s/duplicates?cookbook_id=` (ingredients, measurements and preparations only) returns ranked groups. A new
`services/duplicates.py` loads the kind's names, ids, recipe counts and not-the-same pairs, then compares every pair of
names in plain Python:
- **word order**: the sorted words of `name_key` with punctuation removed and each word put through `name_key`'s
  singular rule are equal (`name_key` alone makes only the last word singular, so "onions, yellow" and "yellow onions"
  would differ);
- **a letter or two**: Levenshtein distance on `name_key`, 0 when the shorter key has three letters or fewer, 1 for
  four to six, else 2, skipping pairs whose lengths differ by more than that (0 still pairs rows with the same key,
  such as "scallion" and "scallions"; it keeps "g", "kg" and "ml" apart);
- **name ending**: one key ends with the other's whole words. Ingredients and measurements only: for preparations it
  would suggest merging long wording into short ("halved lengthwise and thinly sliced" into "thinly sliced"), which
  drops words from recipes until #235 is settled.

Nothing is stored. No new dependency.

Suggestions are computed only when the page asks (decision 9), not after every change, so the cost of comparing every
pair is paid when the page opens and on "Recompute", never while merging.

*Alternative:* deletion keys (every name with one letter dropped, grouped by key), which measured 0.02 s against 13 s
for all pairs on 2,000 synthetic names. Deferred by the user's choice: start with all pairs, and switch only if opening
or recomputing is too slow on real data. It changes no spec or API.

### 2. Grouping

Word-order and letter-apart pairs are joined into groups (union-find); name-ending pairs stay one pair per group. A pair
stored as not the same is dropped before joining. If joining still puts two not-the-same names in one group (through a
third name), that group is shown as its separate pairs instead. Groups are ranked by hint (word order, letter apart,
name ending), then by total recipe count, then by name for a stable order.

The cookbook filter keeps a group when any of its names is used only by that cookbook's recipes: used by at least one
recipe, and by no recipe with another or no cookbook.

### 3. Not-the-same pairs: one table per kind

`ingredient_not_duplicates`, `measurement_not_duplicates`, `preparation_not_duplicates`, each with `id`, `low_id` and
`high_id` (foreign keys to the kind, `ON DELETE CASCADE`), a check `low_id < high_id` and a unique pair. Storing the
pair in order makes it unique however it was clicked. Cascade removes the pair when either row is merged or deleted;
renames don't touch it. This mirrors the alias tables from `lookup-aliases`, which chose one table per kind for real
foreign keys.

- `POST /{kind}s/{id}/not-duplicates/{other_id}` and `DELETE` on the same path; 404 for a missing row, 422 for the same
  row twice. POST of a pair already stored succeeds and changes nothing (the service checks before inserting), so a
  group's "Not the same" that failed partway can simply be clicked again.
- The kind's read schema gains `not_duplicates: [{id, name}]`, so the Lookups page lists them without extra requests.

### 4. One request per group

`POST /{kind}s/duplicates/merge` takes `{keep_id, keep_name?, merge_ids, not_same_ids}` and runs in one transaction.
The group's ticked rows are `keep_id` and `merge_ids`; whichever row ends up kept, every other ticked row is merged.
1. Pick the kept row before writing anything. Find the row `keep_name` means as an import would (`match()`),
   except that among rows sharing its key, an outside row comes first. Tier by tier: a row
   whose name it is exactly (names are unique ignoring case, so at most one), else rows with its key, else the row
   with it as an alias. Within the key tier, an outside row wins over a ticked group row, which wins over an unticked
   one. Then act on the row found:

   | Row found for `keep_name` | Kept row | Rename | Old name as alias |
   |---|---|---|---|
   | `keep_name` not given | `keep_id` | no | - |
   | a row outside the group | that row | no | - |
   | a ticked group row, by name or key (a case, accent or plural fix) | that row | to `keep_name` if the text differs | no |
   | a ticked group row, by alias | that row | to `keep_name`, deleting that alias first | yes |
   | an unticked group row | - | - | 422, nothing changed |
   | none | `keep_id` | to `keep_name` | yes |

   So a typed name another row already holds or shares a key with takes the merge (the spec's "already stored" rule),
   and a group row is never renamed onto another row's name. `keep_id` also in `merge_ids` or `not_same_ids` is a 422
   as well, checked first.
2. Each ticked row other than the kept one (`keep_id` included, when it isn't kept) is merged into the kept row with
   `merge_item`.
3. The kept row is renamed, and its old name saved as an alias where the table says so. The alias is skipped, with no
   error, when its key has fewer than two letters or is still held by any other row's name or alias, as
   `_move_aliases` skips such keys. That covers a same-key sibling the user left unticked ("scallions" beside
   "scallion"), which still holds the key after step 2; a ticked sibling is merged away in step 2 first.
4. Each of `not_same_ids` is stored as not the same as the kept row.

The build tests each row of the table, and the skip in step 3 (task 7.1).

It returns the kept row and the ids of the rows it removed, which the page uses to drop stale groups (decision 9).

The merge itself moves into `merge_rows`, which doesn't commit: `merge_item` (the single-row merge) commits after it, and
`merge_group` commits once at the end. `rename_item` does the same for a single rename. So any collision rolls the
whole group back as a 409. The frontend sends as `keep_id` the keep box's name when it's one of the group's (always ticked,
see below), else the most used ticked name, with the typed text as `keep_name` whenever it isn't exactly a group name; the other ticked
names as `merge_ids`; and the unticked ones as `not_same_ids`. "Not the same" for a whole group is the pair route,
called for each pair. On the page, choosing a group name in the keep box ticks it, and unticking the name the keep box
holds moves the keep box to the most used ticked name left. Merge is disabled whenever no group name is ticked, even
with typed text in the keep box, since the request needs a ticked `keep_id`.

Bulk merge sends one request per selected group, one after another, after the single confirm. Before each request,
the page skips a selected group that names a row an earlier request in the batch removed (from the removed ids it
returned), as the single-group drop in decision 9 does: the two name-ending groups "yukon gold potato" / "potato" and
"russet potato" / "potato" share "potato", and merging it away in the first leaves the second naming a deleted row.
The page then reports which groups merged, which were skipped and which failed; failed groups are still listed.

*Alternative:* one bulk endpoint for all selected groups in one transaction. Rejected: one bad group would block every
other, and the user would have to find it.

### 5. Renaming with "Always match"

The rename body (`PATCH /{kind}s/{id}`) gains `keep_old_name: bool = false`, not stored. When true, the old name is
saved as an alias after the rename, in the same transaction, under the existing collision and one-letter checks; the
lookups router maps `ShortAliasError` to a 422 as the recipes router does (today it catches only
`AliasConflictError`, so it would be a 500). When
the old and new names have the same `name_key` (a case or plural fix), no alias is saved and the flag is ignored:
`add_alias` would otherwise refuse it as a collision with the row's own name. The frontend hides the box then.

### 6. Usage counts and recipe lines

- Lookup read schemas gain `recipe_count` (and `cookbook_count` for authors), computed with a grouped subquery in the
  list query. It counts distinct recipes, so a recipe naming "salt" twice counts once. An author's count is its own
  recipes (`recipes.author_id`) plus its cookbooks' recipes (the user's choice: what the recipe pages show as the
  author).
- `GET /{kind}s/{id}/uses` returns up to three recipe lines that use the row: the line's text, the recipe's id and name,
  and its cookbook name and page if it has them. The Duplicates page fetches it when a group is expanded.

### 7. Search on the Lookups page

Client-side, over the list that's already loaded: lowercase and strip accents on both sides, then "contains", over the
name and the aliases. No API change.

### 8. The change log

A new setting `lookup_log: Path = Path("lookup-changes.log")` (`RECIPES_LOOKUP_LOG`), set to `/data/lookup-changes.log`
in `backend/Dockerfile` beside the images and imports. After a merge, rename, group merge or not-the-same change
commits, the service appends one tab-separated line: UTC time, username, kind, action, the names (`old -> new` for
renames and merges) and the recipe count. A write error is logged with `logger.exception` and not raised. The routes
that change lookups gain the current user dependency to name the user.

*Alternative:* a database table. Rejected by the user: a text file is enough to fix a mistake by hand.

### 9. Frontend

- A new route, `/lookups/duplicates`, linked from the Lookups page: tabs for the three kinds, a cookbook filter, the
  count, and the groups.
- The groups query is the one exception to "every mutation refetches everything": it carries a `meta` flag that
  `queryClient.ts`'s global invalidation skips, so a merge doesn't wait for a recompute. It runs when the page opens,
  when the kind or cookbook changes, and on a "Recompute" button (`refetch()`); a reload runs it too. After a merge or
  dismissal, the mutation's `onSuccess` removes from the cached groups that group and every group naming a row the
  merge removed (the server returns the removed ids), and the count follows the cached list. Groups left in the list
  can show stale recipe counts until a recompute. AGENTS.md's caching note gains a line about this exception.
- The keep box's starting value is the most used name, set in one place, so it can be changed to start empty if it
  confuses.
- "Merge into" on the Lookups page uses the existing Combobox.

## Risks / Trade-offs

- [Comparing every pair takes seconds at a few thousand names] → It runs only on open and "Recompute", never while
  merging. Measure on the first book's real names; switch to deletion keys (decision 1) if opening is too slow. The
  API and specs stay the same.
- [Between recomputes, the list can miss a pair a merge creates] → The user recomputes when they want; a pair a merge
  removes is dropped at once, so no group names a deleted row.
- [Name-ending pairs are noisy: most varieties really are different things] → They're ranked last, and "Not the same"
  removes each one for good.
- [The pre-filled keep name might be merged without a second look] → Watch it in use. Starting it empty is a one-line
  change (decision 9).
- [A wrong merge can't be undone] → The log records old and new names and recipe counts, so the duplicate can be
  recreated and recipes re-pointed by hand. Bulk merges show a summary first.
- [The log file grows forever] → One short line per change, a few thousand lines for all 31 books. Nothing to do.

## Migration Plan

One migration adds the three empty not-the-same tables; downgrade drops them. No backfill. Deploying is the usual
rebuild; `lookup_log` defaults so no `.env` change is needed.

# Design

## Context

See proposal.md - Why. After `import-matching-in-code`, `app/services/matching.py` matches a name by an exact
case-insensitive lookup, then by `name_key` (case, spaces, hyphen, accents, plural last word) against every row of the
kind. The pickers run the same rules in `matchName` (`components/drafts.ts`). `merge_item` (`services/lookups.py`)
re-points references and deletes the merged row in one transaction. Lookup rows have unique `NOCASE` names. Rows still in
use can't be deleted: a 409 from the foreign key.

## Goals / Non-Goals

**Goals:**
- Aliases that the server matcher, the pickers and the #231 loader all honour.
- An alias is only ever added by a deliberate act: a merge, or a ticked box.
- A wrong alias is visible and removable.

**Non-Goals:**
- Adding an alias by hand on the Lookups page. Merges and the box cover the cases found so far, and it can be added later.
- Aliases for tags.
- Remembering which recipe lines were matched through which alias.

## Decisions

### 1. One alias table per kind, with a stored key

`ingredient_aliases`, `measurement_aliases`, `preparation_aliases`, `author_aliases`, each with `id`, `name` (as the user
or import wrote it), `key` (`name_key(name)`, unique), and the row's id (foreign key, `ON DELETE CASCADE`). The unique
`key` makes alias-versus-alias collisions a database error, which the app already turns into a 409. A `_ALIASES` map in
`services/lookups.py`, beside `_REFERENCES`, keeps the code generic over the four kinds.

*Alternative:* one table with a `kind` column. Rejected: it can't carry a real foreign key to four different tables, so
cascade and integrity would be up to app code.

### 2. Alias-versus-name collisions are checked in app code

Rows have no stored key, so the check runs on write:
- creating or renaming a row refuses a name whose key equals an alias key of that kind;
- adding an alias refuses a key equal to any row name's key of that kind.

Both answer 409 like other conflicts. An alias whose key has fewer than two letters is refused outright, checked on
the key rather than the raw text so that `"t "` or `"-t"` can't slip through: a 422 on `POST /recipes`. Merge and the seed skip one-letter names. Matching ignores case, so "t" would
also catch "T", and the two mean different units. Two rows whose names share a key may still exist (see `import-matching-in-code`,
Non-Goals). An alias can't be added for either, so matching stays unambiguous.

### 3. Matching order

Exact case-insensitive name, then row-name key (oldest row), then alias key. The collision rule means a key can't belong
to both a row name and an alias, so the order only decides speed, not results.

### 4. API

- The four lookup read schemas gain `aliases: [{id, name}]`. `GET` lists carry them, so the pickers have them without
  extra requests.
- `DELETE /{kind}s/{id}/aliases/{alias_id}` removes one, answering 204, and 404 for an alias of another row. There is no
  create route.
- `POST /recipes`: ingredient lines become a subclass of `RecipeIngredientCreate` used only there, with an optional
  `aliases: {ingredient?, measurement?, preparation?}` (imported names to remember for the chosen ids), and the recipe
  gains an optional `author_alias`, used only when `author_id` is set. The recipe and its aliases commit together; any
  conflict rolls back both. The nested line routes, used by the edit form, keep the plain schema.

*Alternative:* a separate "add alias" request after saving. Rejected: the recipe could save with the alias failing, or
the other way round.

### 5. Merge records the alias

In `merge_item`'s transaction, before deleting the merged row: move its aliases to the kept row, then add its name as an
alias of the kept row. Skip any alias whose key equals the kept row's own name key or one of its aliases, since the rules
already cover it. Skip one-letter names (decision 2). Also skip, without failing the merge, any alias whose key equals another row's name key: two
near-duplicate rows may both exist (decision 2), and that other row still matches the name, so the merge goes ahead and
the user can merge that row too. Tags merge as today, with no aliases.

### 6. Frontend

- **Lookups page:** each row lists its aliases with a remove button.
- **Combobox:** `matchName` also checks aliases (the shared cases file gains rows with aliases). A match through an
  alias is labelled "green onion (scallion)".
- **Review screen:** an ingredient row keeps the imported names separately from `pending`, because picking a row clears
  `pending` today. When a field's imported name differs from the picked row and the pick replaced a pending name, the
  "Always match" box shows, unless the imported name's key has fewer than two letters (decision 2). A ticked box fills
  `aliases` on save. The same applies beside a pending author.

### 7. Starter aliases

`seed_lookups` gains a map from each starter measurement to common abbreviations ("tablespoon": "tbsp", "tbs";
"teaspoon": "tsp"; "ounce": "oz"; "pound": "lb"; "gram": "g"; "milliliter": "ml", and so on), only for starter
measurements that exist. It leaves out "T" and "t": matching ignores case, so they'd share one key, and either choice
would mis-match the other unit. Rerunnable: it skips an alias whose key already exists or collides with a row name.

## Risks / Trade-offs

- [A wrong alias silently mis-matches every later import, bulk included] → The box is unticked by default. Aliases show
  on the Lookups page and in the picker label, and removing one is always allowed.
- [Changing the matching rules later changes what `key` means] → A rule change must come with a migration that
  recomputes `key` and resolves any new collisions. Note this beside `name_key`.
- ["T" (tablespoon) and "t" (teaspoon) share a key, because matching ignores case] → No one-letter alias can exist
  (decision 2), and the import prompt names the pair outright (`import-matching-in-code`). A measurement row named "T" or
  "t" could still be created, but only if Claude ignored that rule. The before-and-after check looks for it.
- [Two writes race past the alias-versus-name check (a row created on the Lookups page while a recipe with a ticked
  alias saves)] → Accepted: the window is milliseconds with a few users, and the result is a near-duplicate a merge
  fixes. The alias-versus-alias case can't race, since the unique `key` index enforces it.

## Migration Plan

One Alembic migration creating the four tables. They start empty, so there's no backfill and no data test beyond
`test_migrations.py`'s drift and upgrade/downgrade checks. Existing databases need nothing else, and `seed_lookups` adds
starter aliases when it is run. Rollback: downgrade drops the tables and the aliases they held.

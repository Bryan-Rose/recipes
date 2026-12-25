# Proposal

## Why

About 3,900 cookbook recipes are to be imported with nobody reviewing them, and nothing compares a saved recipe with
what it was read from. The one book tried so far had badly wrong amounts (1¾ pounds stored as 2, "¼ cup plus 3
tablespoons" as 4¾ cups), found only by a throwaway script. The check has to exist before the books are imported,
because what Claude first returned isn't kept and can't be recovered afterwards.

"Correct" here means the recipe matches its source, even where the source itself has a mistake.

## What Changes

- Every import, from the site or a book, keeps the draft Claude returned.
- A check in code, without Claude, compares a recipe as it is now with its source text: amounts, units, missing or extra
  ingredient lines, and missing or reworded steps. It knows the changes the import makes on purpose, and it says when it
  couldn't check something instead of passing it.
- Each flag says whether the difference was already in Claude's draft or came later, when the draft is kept.
- The original page shows the source beside the recipe, with the flags. Photo imports get the same view without flags.
- A new page lists the flagged recipes, for the whole collection or one cookbook. Marking a recipe "Checked" takes it off
  the list until its amounts, units, lines or steps change.
- A book import ends by listing the recipes it flagged. Flagged recipes are still saved.

Out of scope, to be decided after a real book has been measured: a check by Claude, checks for amounts that match the
source but make no sense, reading a recipe again in place, an edit history, and checks run by a merge. Titles, servings,
times, equipment and notes aren't compared.

## Capabilities

### New Capabilities

- `recipe-audit`: checking a recipe against its source, showing the two side by side, listing the flagged recipes and
  marking one as checked.

### Modified Capabilities

- `recipe-import`: every import keeps the draft Claude returned.
- `cookbook-import`: a run ends with the recipes it flagged.

## Impact

- Backend: a new `services/audit.py` with its router and schemas, `services/imports.py`, `scripts/import_book.py`, and one
  migration (a nullable column on `recipe_imports` and one on `recipes`).
- API: a recipe's audit, the flagged list, and setting or removing the "Checked" mark. An import read from a web page also
  returns the text that was read.
- Frontend: the original page, a new flagged recipes page and its navigation link.
- No new dependency. The check costs nothing to run. Trying it on real recipes costs about $3 once.

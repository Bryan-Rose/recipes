# Proposal

## Why

The collection should hold the recipes of 31 EPUB cookbooks, about 3,900 of them. The site's import takes one recipe at
a time and has a person review each, which doesn't scale to a book of 100–280 recipes (#231).

## What Changes

- A command-line script, `scripts.import_book`, that imports one EPUB cookbook. It splits the book into one piece per
  recipe without calling Claude and prints a report to check. Only with `--run` does it read each piece with Claude and
  save it as a recipe.
- Each recipe gets its cookbook, page number and photo from the book, and names matched as any import's are. A name that
  matches nothing becomes a new row at once, to be cleaned up on the Duplicates page.
- Running a book again skips the recipes already saved, so a stopped or partly failed run can be picked up.
- Every piece read is recorded like other imports, with a new source "cookbook": its cost, the text sent to Claude and
  the piece's HTML, and which book and piece it was. The Import costs and original pages show it.
- The import prompt says more plainly which amounts are exact, for every import.
- Indexes on the recipe's steps, requirements and ingredient lines. Without them the recipe list takes 12 s at 3,900
  recipes, against 1.4 s with one.

Out of scope: PDFs, tagging, undoing a book, cocktail books (The Home Bartender waits for its own prompt work), and
importing from the site.

## Capabilities

### New Capabilities

- `cookbook-import`: importing a whole EPUB cookbook from the command line: splitting, checking, reading, saving and
  re-running.

### Modified Capabilities

- `recipe-import`: the original view covers an import read from a cookbook.

## Impact

- Needs #241 (the Duplicates page, done) and #235 (short preparations, in #248) merged before a book is imported for real.
- Backend: `scripts/import_book.py`, a new `services/epub.py`, `services/imports.py`, the `recipe_imports` model, one
  migration (three nullable columns and the indexes), and Pillow as a new dependency.
- API: import records gain the source `cookbook` and the book's file name.
- Frontend: the source's label and its original view.
- Cost: about $0.03 a recipe, so about $3 for a 100-recipe book and $115 for all 30 at today's prices.

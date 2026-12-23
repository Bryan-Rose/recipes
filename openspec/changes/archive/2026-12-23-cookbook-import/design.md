# Design

## Context

See proposal.md - Why. Pasted text already goes through `imports.parse_text`, `imports.record` (cost and original),
`matching.match` and `recipes.create_recipe`, which also claims the import record. The browser does two jobs a script
must do itself: creating the unmatched names, and making the JPEG and thumbnail (`components/photos.ts`).

The split below was tried on all 31 books before writing this. For the 30 non-cocktail books:

| Layout chosen | Books | Pieces that look like recipes |
|---|---|---|
| table of contents | 22 | 2,674 |
| one file per recipe | 6 | 1,035 |
| `recipe_title` elements | 2 | 163 |

"Dinner in One" gives exactly its 100 recipes. About five of the 3,872 are long front or back matter, which the length
limit removes. The average piece is 2,070 characters.

## Goals / Non-Goals

**Goals:**
- One book per run, checked by eye before it costs anything and safe to run again.
- Reuse the import and recipe services unchanged where possible.

**Non-Goals:**
- A site page for this, a job queue, or parallel requests.
- Splitting every EPUB in the world: three layouts cover these books.

## Decisions

### 1. A script with a dry run by default

`uv run python -m scripts.import_book BOOK.epub --user NAME` prints the report. `--run` imports. `--title`, `--author`,
`--split toc|file|title`, `--photos before|after`, `--skip 7,9`, `--include 12` and `--limit N` (a cheap trial of the
first N) adjust it. `--user` is who the recipes are attributed to; an unknown user is an error.

It runs on the maintainer's computer against the database the settings name (the user's choice). The maintainer has no
production server yet (the README and AGENTS.md describe how one is deployed), so `data/` becomes the server's first
data: it is copied only to a server that has no `data/app.db`. It must never be copied over existing data, since that
would replace the server's recipes, users, images and originals. Once a server has data, back up its `data/` and run the
same script there with `docker compose exec`, the book copied into the container. The README will give both ways, with
that check first.

### 2. Splitting (`services/epub.py`, standard library only)

`zipfile` and `ElementTree` read the package file, reading order and table of contents (EPUB 3 nav or NCX, whichever has
more entries); `html.parser` turns each file into text lines, noting where ids, pictures, page markers and
`recipe_title` elements fall. A layout is a list of cut points; a piece runs from one to the next. Title cuts also end at
the end of their file, or a chapter's last recipe would run into the next chapter (this happened in both title books).

- **Which pieces are recipes:** at least four lines that start as ingredient lines do, with an amount ("½ cup", "2 garlic
  cloves", "Pinch of") or as a salt line without one ("Kosher salt"), and at most 12,000 characters. A yield line isn't
  usable: books write it many ways, some not at all.
- **Which layout:** the table of contents, unless another finds more than 1.5 times as many recipes. The eight books that
  need another find at least eight times as many, and where the table of contents works the others are within about 5%
  or far below.

*Alternative:* `ebooklib` or BeautifulSoup. The standard library did the whole survey in about 60 lines.

*Alternative:* ask Claude to split a chapter. It costs more and gives up one original and one cost per recipe.

### 3. A sub-recipe follows the book's own structure

One piece is one recipe, and Claude puts a sub-recipe's lines in an ingredient group, as imports do today. Where a book
lists a sub-recipe as an entry or title of its own ("Mustard Sauce" in Barefoot in Paris), it is its own piece and so
its own recipe. Code can't tell such a sauce from a real recipe, and the user can `--skip` it.

### 4. Page, photo and title come from the book, not from Claude

- **Page:** the last page marker up to the end of the piece's first line, since a marker can sit inside the title. In
  16 books whose index a script could check it against, it agreed for nearly every recipe. Ids like
  "p12" count paragraphs in some books, so they're read only when a book has no surer marker. Two books have none.
  The issue planned `[page N]` markers for Claude to read; code is exact and costs nothing.
- **Photo:** the first plan, a photo just before the recipe, was wrong for the Milk Street books and right for others.
  Contact sheets of all 30 books gave the rules in the spec: opening photo, caption, then `--photos before|after`.
  Six books need `before`: Eat What You Want, Take It Easy, Grilling All the Things, Giada's Kitchen, Barefoot in Paris
  and The Barefoot Contessa Cookbook. A photo is a picture of at least 300 pixels on its short side. Pillow converts it to
  the sizes in `photos.ts` (1600 and 400 pixels, JPEG quality 85), then `services/images.py` saves it.
  *Alternative:* work out the side from facing pages. The page markers around photos are too uneven for that.
- **Title:** four of Giada De Laurentiis's books print titles as pictures. The table of contents' entry is put first in
  the text when the first lines don't have it.

### 5. Saving one recipe

For each piece in order: `parse_text`, `record` with the new source, then match or create each name and create the recipe
with `create_recipe`, in one commit. Names are added with a flush, not `lookups.create_item`, which commits: a
recipe that can't be saved must not leave its names behind. The import record is committed first, as today, so its cost
is kept either way.

Drafts need the checks the review screen gives a person: a blank measurement, a zero amount or a missing name fails
`RecipeCreate`, and the piece is reported as failed. A draft without ingredients or steps is a failure too.

`match()` scans the kind's names on each call: 0.04 s at 3,000 ingredients, so about 1–2 s per recipe beside a Claude
call of several seconds. The issue asked for a preloaded cache; it isn't needed.

### 6. Knowing what is done

`recipe_imports` gains nullable `book_file`, `book_sha256` and `book_piece`. A piece is skipped when a recipe exists
whose import has that hash and piece. There is no unique constraint: failed and retried reads each keep their row. The
piece number is its position in the split, so the record of a book holds for one layout; when saved recipes exist and
`--split` differs from before, piece numbers would mean other recipes. So `book_piece` stores the layout with the
number ("toc-12"), and the script refuses a book already imported with another layout.

The cookbook is found through the recipes already saved from that hash, else by its unique key (name and author), else
created in the same commit as the first recipe saved. So a run that saves nothing leaves no cookbook behind, and the next
run starts clean. If recipes are saved and a given `--title` or `--author` differs from their cookbook's, the script stops
before reading anything and says to edit the cookbook in the app instead.

### 7. Originals

The source `cookbook` keeps two files, part 0 the text (`.txt`) and part 1 the HTML (`.html`), so the suffix and media
type depend on the source and part, not the source alone. The HTML is served as `text/plain`, like a fetched page's. The
piece's HTML is the source markup between its cuts, which needn't be well formed since it is only ever read.

### 8. Failures

The SDK retries a failed request twice. An API error after that stops the run, since the next piece would most likely
fail the same way (no credit, bad key, an outage). A refusal, a cut-off reply, an invalid draft or a name already used
in that cookbook fails only its piece.

### 9. Cost

Five e-book recipes cost $0.030 each with the short-preparation prompt (4,350 tokens in, 2,100 out). Prompt caching would
save at most $0.007 of that; the Batch API would halve it, about $57 over all the books, at the price of a second code
path that submits, waits and collects. Start without either, and decide on batches from the first book's bill.

### 10. A clearer prompt for amounts

In the first real run Claude stored 1¾ pounds as 2, saying 7/4 isn't allowed, and filled the notes with remarks on amounts
it hadn't changed. A person fixes that on the review screen; here nobody would. The prompt now gives 7/4 as an example,
stores "a pinch of" as one pinch, and limits remarks to amounts that had to change.

Claude also got sums wrong: "¼ cup plus 3 tablespoons" of oil became 4¾ cups, and 3 of the book's 5 such lines were badly
off. It is now told never to add amounts but to enter two lines, which the shopping list sums exactly. A range of servings
uses the larger, with the range in the notes. All of this applies to every import.

### 11. Indexes

A list of 3,872 synthetic recipes took 12 s, nearly all of it counting steps with no index on `steps.recipe_id`; with
one, 1.4 s. The migration indexes `recipe_id` on steps, requirements and ingredient lines. No other page was slow enough
to act on: ingredients 0.2 s and suggestions for 3,000 random names 8 s, which only runs on request.

## Risks / Trade-offs

- [No one reviews the drafts] → Try `--limit 5` first and compare those with the book, then spot-check each book. The
  original view shows what Claude read beside the recipe.
- [Photos shifted by one in some book] → The report names each recipe's photo; check a few before running.
- [Hundreds of new names per book] → One book at a time, cleaned up on the Duplicates page before the next.
- [A wrong book can't be undone in one step] → Back up `data/app.db` before a run; the README says so.
- [The site rendering 3,900 cards may be slow in the browser] → Not measured. Check after the first few books, before
  importing the rest.

## Migration Plan

One migration: three nullable columns on `recipe_imports` and three indexes. No backfill; downgrade drops them.

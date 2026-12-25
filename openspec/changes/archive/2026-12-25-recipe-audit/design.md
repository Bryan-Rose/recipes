# Design

## Context

See proposal.md - Why. What exists already:

- `recipe_imports` links each imported recipe to the files it was read from (`services/imports.py`). For text and cookbook
  imports part 0 is exactly what Claude read. For a web page it is the whole HTML, from which `fetch.page_text` takes the
  recipe's schema.org JSON or the visible text.
- Recipe lines are changed through many paths: the nested line routes, merges and renames of lookups, and the Duplicates
  page. Merging keeps the old name as an alias.
- The import changes some lines on purpose (`SYSTEM` in `services/imports.py`): two lines for added amounts, the larger of
  a range, the nearest storable fraction, and freshness or parts of an ingredient moved to the note.

## Goals / Non-Goals

**Goals:**
- One comparison, used by the original page, the list and the book import.
- Few enough false alarms that the list gets read, without ever hiding that something wasn't checked.

**Non-Goals:**
- Understanding a recipe. Whatever fixed rules can't settle is "couldn't check".
- Comparing titles, servings, times, equipment or notes.
- Finding text lost when a book was split: the stored text lacks it too. The trial compares some recipes with the book
  itself for that reason.

## Decisions

### 1. Findings are worked out on request, not stored

`services/audit.py` reads the source, compares and returns the flags. A better rule then applies to old imports at once, and
nothing goes stale when a recipe, a name or an alias changes.

*Alternative:* store the findings and refresh them on each change. That needs a hook in every path listed above.

### 2. The draft is a column

`recipe_imports.draft` is a nullable JSON column holding `RecipeDraft` as Claude returned it, written by `record()`. It is
loaded only when asked for (`deferred`), since the Import costs page reads every row. A few KB each comes to roughly 15 MB
for all the books.

*Alternative:* a file beside the originals. The draft is small structured data that the check reads together with the row,
and the database backup covers it.

### 3. One comparison, run twice

`compare(source, content)` takes the source and a plain form of a recipe: lines with amount, unit, names and note, then
steps and notes. A saved recipe and a kept draft both turn into that form. A flag of the saved recipe that the draft has
too, with the same value, was "in Claude's draft"; any other came later. Changes made on the review screen count as later.

### 4. Reading the source

- **Cookbook and pasted text:** the stored text, line by line.
- **Web page with schema.org JSON:** its `recipeIngredient` and `recipeInstructions` entries, sections flattened. These are
  already separated, so nothing has to be guessed.
- **Web page as visible text:** `page_text` again on the stored HTML, treated as text, except that the end of the method is
  unknown (decision 6).

`page_text` cuts what it returns at `MAX_TEXT`. JSON that was cut no longer parses, and cut text may have lost anything, so a
source of exactly that length counts as cut and makes the recipe not checkable. One that happens to end there is too. `page_text` stays as it is, since it must return what Claude read.

`epub.py` already knows how an ingredient line starts; that pattern is shared, not copied.

### 5. Matching ingredient lines

**Ingredient blocks.** Each source line is first given one role, so that no line has two and none is skipped silently:

- A line is a method line when a recipe step matches it, when it starts with a step number ("3. Serve warm"), or when it
  ends in ".", "!" or "?" and no recipe ingredient line matches it. A dropped "Freshly ground black pepper." with a full stop
  is therefore flagged as a missing step. A line that starts with a time and goes on ("15 minutes before serving, stir the
  sauce") is one too, although it starts with a number. A time is a number or range with seconds, minutes or hours.
- A block starts at a line that starts as an ingredient line does and runs to the next method line. Every line in it is a
  block line, with or without an amount, unless it is a heading (a group's name, or ends with a colon, or is in capitals) or
  about yield or time. So in "1 teaspoon kosher salt", "Freshly ground black pepper", "2 teaspoons cumin seeds", all three
  are. A source with sub-recipes has several blocks.
- An ingredient without an amount can come first, so the block also takes the lines directly above it, up to a title
  (the text's first line, or the recipe's or draft's name), a heading, a yield or time line, or a sentence of six words or
  more. That is where the story ends.
- Everything after the first block that isn't in a block, a heading, or about yield or time is the method (decision 6). A
  line in title case without a full stop ("Swap It Out") counts as a heading there: books put one above each tip.

**Matching.** A source line is parsed into its amounts with units and the remaining words: fraction signs, "1 1/2",
decimals, number words, ranges, "plus" and an equivalent in brackets. Then:

1. Each recipe line goes to the source line sharing the most words with its ingredient's name, aliases, draft name,
   preparation and note. An equal amount and unit, then the nearest position, break ties. All source lines are candidates,
   so "Freshly ground pepper" is found although it has no amount.
2. Leftover recipe lines and source lines with the same amount and unit are paired by position. If the draft's line for that
   source line matched by its words, only the name changed since, and nothing is flagged. If not, it is "couldn't check".
3. What is still left is missing or extra. A block line that starts as an ingredient line does is "missing". One that
   doesn't, such as a dropped "Freshly ground black pepper", is "couldn't check", since code can't tell it from a stray line.

A line that divides its own amount ("3 garlic cloves: 1 grated, 2 sliced") may be one line with the whole amount or one line
for each share, when the shares add up to it.

**Swapped amounts.** Two lines that each have a right amount can still have each other's, between the parts of one source line
("1 grated, 2 sliced") or between lines with similar names ("2 eggs", "3 egg yolks"). Of each such pair, the words that only
one of the two amounts has in the source decide: when the recipe's lines fit better the other way round, both are flagged.

**Units.** Standard units (cup, tablespoon, teaspoon, ounce, pound, gram and the like) and their abbreviations are a fixed
table in `audit.py`, with "T" and "t" told apart. Other units ("clove", "sprig") are compared by `name_key`, so only a
plural, case or hyphen may differ. Aliases are never used for units: after "ounce" is merged into "cup", or "clove" into
"sprig", the old name is an alias of the new one, which would hide exactly the damage to be found. A harmless merge of two
such units is flagged too, and "Checked" settles it. A count without a unit accepts "whole" or a piece named in the line.

*Alternative:* have Claude return the source line with each ingredient. It would make matching trivial, but costs more
output on every import, doesn't work for recipes already imported, and trusts the reader to report on itself.

### 6. Matching steps

Both sides are split into sentences and normalized: case, spacing, punctuation, leading step numbers and fraction signs.
Equal sentences match. The rest are paired by similarity (`difflib`): a close pair is "reworded", a source sentence without
one is missing, and a recipe sentence without one isn't in the source. Comparing sentences rather than steps means a step
split in two isn't a difference.

The method is what decision 5 leaves after the first ingredient block, so a story above the ingredients is ignored while a
dropped first step is flagged. It ends with the text, and what the recipe's notes or
ingredient lines hold counts as covered. A web page's schema.org JSON names its steps, so there the method is exactly those.
In a visible-text page, comments and adverts follow the method, so there it ends at the last match, with one "couldn't
check" flag about the end.

A source where no ingredient line is found makes the recipe not checkable rather than flagging every line.

### 7. "Checked" covers what the user saw, not a flag to clear

`recipes.checked` is a nullable JSON column with what was there when the recipe was marked: a SHA-256 of its content (the
lines' amounts, unit names and notes and the steps, in order) and its flags. The mark holds while the content is the same
and every flag the recipe has now is one of those. So:

- Every way of changing a recipe is covered without touching it, merges and renames included.
- A new flag always ends the mark, whatever caused it: a removed alias, a deleted note that explained a rounded amount, or a
  better rule. A flag that goes away doesn't.
- Ingredient and preparation names aren't part of the content, and a flag is told apart by its kind, source line and the
  recipe's amount, unit or wording, never by a name. A merge that keeps the name recognizable therefore doesn't end the mark.
  Neither does another group heading, which isn't compared.

The page sends one fingerprint of both the content and the flags it was shown. The server works out the same from the
recipe as it is now and answers 409 when the two differ, so a flag that appeared since the page was loaded refuses the
mark even if the content is the same. It also answers 409 when the recipe has no flags. It stores what it compared, so
an edit that lands between the check and the write needs no lock: the stored mark doesn't fit the edited recipe and so
doesn't hold.

*Alternative:* a boolean cleared by each write. One forgotten path would leave a wrong recipe marked as checked.

### 8. API and pages

- `GET /recipes/{id}/audit`: status (`clean`, `flagged` or `not_checkable`), reason, flags, fingerprint and whether it is
  marked.
- `PUT /recipes/{id}/checked` with the fingerprint, and `DELETE` to take it back.
- `GET /audit/?cookbook_id=`: the flagged recipes and the counts. Marked recipes are compared too, to find
  new flags.
- `GET /imports/{id}` also returns `text` for a web page.

The original page gets two columns, stacked on a narrow screen, with the flags as a list above them. The list is a page of
its own, "Check recipes" at `/audit`, linked in the navigation. Its query is `manual`, like the Duplicates page's, since it
may take seconds; coming back to it shows the last list while it compares again, and marking a recipe, which is done on
the original page where its flags are, edits the cached list.

The router is added with `dependencies=signed_in`, like the others.

### 9. In a book import

`run()` checks each recipe right after saving it and prints the flags in the summary, also when the API stops the run.
Saving first keeps one path for all recipes, and a false alarm then doesn't leave a gap in the book.

## Risks / Trade-offs

- [Too many false alarms, and the list is ignored] → The trial counts them per kind of flag before more books are imported.
  Strict step wording is the likeliest cause, and it is one rule to loosen.
- [A mistake the rules accept] → Tests hold known mistakes, including those of the first book, and each must be flagged.
  The trial also compares ten recipes with the book by eye and counts what the check missed.
- [A wrong ingredient that shares a word with the right one, such as "chicken stock" for "chicken"] → Not flagged, since
  names aren't compared. The side-by-side view shows it.
- [A wrong ingredient picked while editing] → Not flagged when the draft had the right one, because it looks like a rename. A
  "Checked" mark stays as well, for the same reason: after a merge or rename the two can't be told apart without an edit
  history, which is out of scope.
- [Checking 3,900 recipes takes long] → Measured in the tasks, with one cookbook under 3 seconds and all under 30 as the
  target. Measured: 0.5 and 20 seconds. If it gets slower, cache the results.
- [`page_text` changes later] → Old pages are then read with the new rules, which may not be the text Claude saw. The stored
  HTML makes that visible, and it affects only web pages.

## Migration Plan

One migration adds two nullable columns, with no backfill. Existing imports have no draft and existing recipes no mark.
Downgrading drops both, and the kept drafts with them. Deploy it before importing the books, or their drafts are lost.

# Tasks

## 1. Schema

- [x] 1.1 Add nullable `book_file`, `book_sha256` and `book_piece` to the import record and indexes on `recipe_id` of steps, requirements and recipe ingredients, with a reviewed migration; verify `test_migrations.py` passes, with a test that an import row from before the upgrade survives it
- [x] 1.2 Time `GET /recipes/` with 4,000 synthetic recipes before and after; verify it is under 3 s after, with both numbers in the PR body

## 2. Splitting

- [x] 2.1 Write `services/epub.py`: read the title, author, cover, reading order and table of contents (nav and NCX, anchors included), and turn files into lines with their ids, pictures, page markers and titles; verify with pytest on small EPUBs built in the test (nav, NCX, an encoded file name, a missing file)
- [x] 2.2 Add the three layouts, the recipe test, the length limit and the choice of layout; verify with a pytest for each split scenario of the `cookbook-import` spec, including a title piece that ends with its file
- [x] 2.3 Add each piece's page and photo choice; verify with pytest (page in and before the title, no markers, opening photo, caption, photo before or after, icons ignored)

## 3. Import record and original

- [x] 3.1 Add the source `cookbook` with its two files, and serve the text and the HTML as plain text; expose `book_file`; verify with backend tests (both parts, their media types, other sources unchanged)
- [x] 3.2 Run `npm run gen:api`, label the source "Cookbook" and show the text, the book's file name and the HTML link on the original page; verify with Vitest

## 4. The script

- [x] 4.1 Add Pillow and convert a book picture to the full image and thumbnail at `photos.ts`'s sizes; verify with pytest (PNG with transparency, GIF, a large JPEG scaled down, a small one not scaled up, a broken file)
- [x] 4.2 Write `scripts/import_book.py`'s report and options; verify with pytest that it sends no request and saves nothing, for the spec's report and correction scenarios
- [x] 4.3 Add `--run`: each recipe with its new names in one commit, the first with the cookbook, its author and cover when they don't exist; verify with pytest through a fake API (matched and new names, a name shared by two recipes, a failed save that leaves no new names behind, the recipe's cookbook, page, image and import)
- [x] 4.4 Skip saved pieces, refuse another layout, title or author, reuse the cookbook, and report failures and the summary; verify with pytest for each re-run, failure and summary scenario
- [x] 4.5 Document the steps in `README.md` (back up, check, `--limit`, run, clean up, then copy `data/` only to a server without data, or run on the server), and update `AGENTS.md`'s project state and commands; verify the documented commands run

## 5. End to end

- [x] 5.1 Add an e2e journey: import a two-recipe EPUB in the backend container through the mock API during `make e2e`, then see a recipe with its cookbook, page and photo, and open its original; verify `make e2e` passes
- [x] 5.2 Run `make check-full`; verify it passes

## 6. First book (after #235 is merged)

- [x] 6.1 Check all 30 books with the report alone (free); verify the recipe count of each is in the PR body, with any book that needs options
- [x] 6.2 Import "Dinner in One" for real into a scratch database (about $3) and compare ten recipes with the book, photos and pages included; verify the cost, failures, new names and any mistakes found are in the PR body

## Workflow follow-up

- Add the `review:deep` label to the build PR: it has a migration.
- Decide on the Batch API from the first book's bill (design decision 9).
- Archive the change after the PR merges.

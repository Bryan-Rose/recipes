# Proposal

## Why

Since the import prompt stopped listing stored names (#232), Claude writes long, one-off preparations such as "halved
lengthwise and thinly sliced into half moons" or "leaves, chopped". Each becomes a new preparation row that no later
recipe matches (#235), and the bulk import (#231) would add them by the hundred with no review screen to catch them.

## What Changes

- A draft's preparation is one short main step ("thinly sliced"). When the line says more (a second step, a choice, a
  size or shape, what it's mixed with), its fuller wording goes in the line note, so nothing is lost.
- A part of an ingredient ("leaves", "stems") goes in the note instead of the preparation. Zest and juice stay
  preparations ("zested", "juiced").
- The preparation uses the recipe's own words: Claude doesn't add "finely" or "thinly" where the recipe doesn't say it.

Only the import prompt changes. Recipes and preparations already stored stay as they are.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `recipe-import`: drafts get a rule for short preparations, and a part of an ingredient moves from the preparation to
  the note.

## Impact

- `SYSTEM` in `backend/app/services/imports.py`, and a test that pins the new rules.
- No API, database or frontend change. The cost of an import doesn't measurably change ($0.556 against $0.563 for 20 samples).

# Proposal

## Why

Each import sends Claude every stored ingredient, measurement, preparation, author and tag name and asks it to reuse the
ones that mean the same thing. That has produced near-miss matches (#215: "all-purpose flour" mapped to another flour),
grows the prompt with the collection, and can't stay consistent across a bulk run, where drafts are parsed before any of
them are loaded. The EPUB bulk import (#231, about 3,500–4,000 recipes with no review screen) needs matching that is
deterministic, testable without Claude, and shared by every import path.

## What Changes

- The import prompt no longer contains any stored names. Claude names things as the recipe does, following fixed rules
  in the prompt: short, lowercase and singular; units as full singular words ("tablespoon", not "tbsp"); a count of
  pieces of an ingredient uses the piece as the measurement ("2 cloves garlic" is garlic + clove), and whole items use
  "whole".
- **BREAKING (API):** imports no longer set tags. `tags` is removed from the draft Claude fills in and from the import
  response. An imported recipe starts with no tags; the user adds them on the review screen.
- The server matches every imported ingredient, measurement, preparation and author name to existing rows, ignoring case,
  surrounding spaces, hyphens versus spaces, accents, and a plural last word. Nothing looser.
- **BREAKING (API):** the import response carries the matched row id for each name, or none when the name is new, so the
  review screen applies the server's matches instead of matching in the browser.
- The lookup pickers find names by the same rules (hyphen versus space and accents are new there), kept in step with the
  server by one shared set of test cases.
- A before-and-after check runs up to 20 samples through the old and new prompts and compares the drafts.

## Capabilities

### New Capabilities

- `recipe-import`: what an import sends to Claude, the naming rules drafts follow, and how a draft becomes a recipe on the
  review screen (matched and pending names, no tags).
- `lookups`: the shared name lookups (ingredients, measurements, preparations, authors) and the rules by which a name is
  found among them, on import and in the pickers. Aliases (the `lookup-aliases` change) build on it.

### Modified Capabilities

None.

## Impact

- Backend: `services/imports.py` (prompt, parse functions no longer read the lookup tables), `schemas/imports.py` (draft
  without tags; response with matched ids), `routers/imports.py`, a new matcher module, tests in `backend/tests/`.
- Frontend: `components/drafts.ts` (`fromImport` applies server ids; `matchName` gains hyphen and accent rules),
  `routes/ImportRecipe.tsx`, regenerated `src/api/schema.d.ts`, Vitest.
- E2E: `e2e/mock-anthropic/server.py` stops returning tags; `e2e/tests/import.spec.ts` updated.
- Docs: `AGENTS.md` describes import matching and tag picking; update it.
- No database migration.
- Tracked in #232. Blocks #231, together with `lookup-aliases` (#233).

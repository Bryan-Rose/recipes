# Design

## Context

See proposal.md - Why. Matching is code (`services/matching.py`) and joins names only by case, accents, hyphens and a
plural last word, so a long preparation never matches a short one. The prompt is one constant, `SYSTEM`, shared by text,
photo and link imports, and today it asks for the part of an ingredient in the preparation.

## Goals / Non-Goals

**Goals:**
- Far fewer one-off preparation names, with the recipe's wording kept.

**Non-Goals:**
- A fixed list of allowed preparations: it would put stored names back in the prompt, which #232 removed.
- Rewriting preparations already stored. The Duplicates page handles those.
- Changing the matching rules.

## Decisions

### 1. A prompt rule, chosen by measurement

The 20 samples from #232 (15 past imports, 5 recipes from an e-book), matched against the same stored preparations:

| Prompt | Lines with a preparation | Distinct | New |
|---|---|---|---|
| today, run for #232 | 109 | 57 | 22 |
| today, run again | 109 | 58 | 23 |
| draft of this rule | 102 | 31 | 9 |
| final wording (decision 3) | 101 | 27 | 6 |

Running today's prompt twice moved the count by one, so the drop is not noise. The nine the draft left over: "crumbled", "cut into
wedges", "drained and rinsed", "finely grated", "finely minced", "ground", "peeled and cut", "smashed" and "torn". Most
are ordinary terms that later recipes will reuse.

*Alternative:* rely on aliases and merges. Rejected: a merge can fold "leaves, chopped" into "chopped", but that drops
"leaves" from every recipe that used it, and someone has to do it for each new phrase.

*Alternative:* move only the part words. It would remove about nine of the 22 and leave the long phrases.

### 2. The line's wording goes in the note

The note already holds what the other fields can't, and the recipe page shows it on the line. Repeating a few words
("thinly sliced", with the note "halved lengthwise and thinly sliced into half moons") is accepted: a complete phrase
reads better than a remainder.

### 3. Don't let Claude sharpen the wording

The draft rule's examples nearly all began with "finely" or "thinly", and three lines gained a word the recipe doesn't
use: "peeled and chopped" carrots became "finely chopped", cauliflower "chopped into small pieces" became "finely
chopped", and salami "cut into thin strips" became "thinly sliced". The final wording says to use the line's own words,
and includes a plain example ("peeled and chopped" is "chopped"). Measured again, no line gained such a
word.

### 4. What the tests can check

The API is mocked in every test, so they can only pin that the rules are in the prompt. The behaviour is checked by the
measured run, whose numbers go in the PR. There is no e2e journey: the mock never reads the system prompt.

## Risks / Trade-offs

- [The main step is a judgment call: "pitted, halved" could be either] → The note keeps the rest, and the review screen
  can change it.
- [The bulk import has no review screen] → Only six new names came from the 20 recipes. The Duplicates page can limit
  its list to one cookbook's new names.
- [The preparation alone says less than before] → The note is shown beside it on the recipe page. The shopping list
  never showed preparations.

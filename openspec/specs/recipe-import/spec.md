# recipe-import Specification

## Purpose

Turns pasted text, photos of cookbook pages or a web page into a recipe draft the user reviews before saving, with names
matched to the collection by fixed rules rather than by Claude.

## Requirements

### Requirement: The import request carries no stored names
An import request to Claude SHALL NOT contain any name stored in the ingredients, measurements, preparations, authors or
tags tables. Its instructions SHALL be the same whatever the collection holds.

#### Scenario: Stored names stay out of the request
- **GIVEN** the collection has an ingredient "green onion", a measurement "cup", a preparation "minced", an author "Ana Roux" and a tag "weeknight"
- **WHEN** the user imports pasted text
- **THEN** none of those names appears in the request sent to Claude, unless the pasted text itself contains it

#### Scenario: The instructions do not depend on the collection
- **WHEN** the same text is imported against an empty collection and against a full one
- **THEN** the two requests sent to Claude are identical

### Requirement: Imports never set tags
An import SHALL NOT set, suggest or create tags. The draft and the import response SHALL carry no tags, and the review
screen SHALL start with no tags selected. The user MAY add tags on the review screen before saving.

#### Scenario: An imported recipe starts untagged
- **GIVEN** the collection has a tag "soups"
- **WHEN** the user imports a soup recipe
- **THEN** the review screen shows no tags selected

#### Scenario: The user tags it before saving
- **WHEN** the user picks the tag "soups" on the review screen and saves
- **THEN** the saved recipe has the tag "soups"

### Requirement: Drafts write units as full singular words
A draft SHALL name each measurement as a full, lowercase, singular word, not an abbreviation.

#### Scenario: An abbreviated unit
- **WHEN** a recipe line reads "2 Tbsp olive oil"
- **THEN** the draft's measurement is "tablespoon"

#### Scenario: Single-letter units by their case
- **WHEN** one recipe line reads "1 T sugar" and another "1 t salt"
- **THEN** the first draft line's measurement is "tablespoon" and the second's is "teaspoon"

### Requirement: Drafts measure counted pieces by the piece
When a line counts pieces of an ingredient, the draft SHALL use the piece as the measurement and the ingredient as the
name. When a line counts whole items, the draft SHALL use the measurement "whole".

#### Scenario: Garlic cloves
- **WHEN** a recipe line reads "3 cloves garlic, minced"
- **THEN** the draft line has amount 3, measurement "clove", ingredient "garlic" and preparation "minced"

#### Scenario: Whole items
- **WHEN** a recipe line reads "2 large eggs"
- **THEN** the draft line has amount 2, measurement "whole" and ingredient "egg"

### Requirement: Drafts keep a container's size in the measurement
When a line gives the size of a can, jar, package or other container, the draft's measurement SHALL be the size and the
container, and the size SHALL NOT be only in the note. For a range of sizes, the measurement SHALL have the larger, with
the range in the note. One package or bag of fresh produce given with its weight SHALL instead use the weight as the
amount, with the package in the note.

#### Scenario: A sized can
- **WHEN** a recipe line reads "1 (14 1/2 oz) can diced tomatoes"
- **THEN** the draft line has amount 1 and measurement "14.5-ounce can"

#### Scenario: Several cans
- **WHEN** a recipe line reads "2 (15-ounce) cans chickpeas"
- **THEN** the draft line has amount 2 and measurement "15-ounce can"

#### Scenario: A range of sizes
- **WHEN** a recipe line reads "1 (12- to 14-ounce) package silken tofu"
- **THEN** the draft line's measurement is "14-ounce package" and its note includes "12- to 14-ounce"

#### Scenario: A package of fresh produce
- **WHEN** a recipe line reads "1 package romaine hearts (6 to 8 ounces), chopped"
- **THEN** the draft line has amount 8 and measurement "ounce", and its note includes "1 package, 6 to 8 ounces"

### Requirement: Drafts name the ingredient you buy
A draft's ingredient SHALL name what is bought. Freshness, state and packing SHALL go in the line note. A part of an
ingredient (its leaves or stems) SHALL name the ingredient, with the part in the note and not in the preparation; zest
and juice SHALL be the preparations "zested" and "juiced". A generic word the name already implies SHALL be left out.
When a line offers a choice, the draft SHALL name the first option and put the rest in the note.

#### Scenario: Freshness in the note
- **WHEN** a recipe line reads "8 oz fresh mozzarella"
- **THEN** the draft line's ingredient is "mozzarella" and its note includes "fresh"

#### Scenario: A part of an ingredient
- **WHEN** a recipe line reads "zest of 1 lemon"
- **THEN** the draft line's ingredient is "lemon" and its preparation is "zested"

#### Scenario: Leaves
- **WHEN** a recipe line reads "1/2 cup fresh basil leaves, chopped"
- **THEN** the draft line's ingredient is "basil", its preparation is "chopped" and its note includes "leaves"

#### Scenario: An implied generic word
- **WHEN** a recipe line reads "1/2 cup grated parmesan cheese"
- **THEN** the draft line's ingredient is "parmesan"

#### Scenario: A choice
- **WHEN** a recipe line reads "4 cups chicken or vegetable stock"
- **THEN** the draft line's ingredient is "chicken stock" and its note is "or vegetable stock"

### Requirement: The server matches imported names
For each imported ingredient, measurement, preparation and author name, the import response SHALL give the id of the
existing row it matches under the name-matching rules (see `lookups`), or no id when none matches.

#### Scenario: A plural name matches
- **GIVEN** the collection has an ingredient "onion"
- **WHEN** a draft line names the ingredient "onions"
- **THEN** the import response gives that line the id of "onion"

#### Scenario: A new name
- **GIVEN** the collection has no ingredient matching "gochujang"
- **WHEN** a draft line names "gochujang"
- **THEN** the import response gives that line no ingredient id and keeps the name "gochujang"

### Requirement: The review screen shows new names as pending
The review screen SHALL select the matched row for each name the server matched, and SHALL show each unmatched name as
new, to be created when the recipe is saved. Each distinct new name SHALL be created once, however many lines use it.

#### Scenario: A new name used on two lines
- **GIVEN** two draft lines name the new ingredient "gochujang"
- **WHEN** the user saves the recipe without changing them
- **THEN** one ingredient "gochujang" is created and both lines use it

#### Scenario: The user picks an existing row instead
- **GIVEN** a draft line shows the new ingredient "scallion"
- **WHEN** the user picks the existing "green onion" for that line and saves
- **THEN** no ingredient "scallion" is created and the line uses "green onion"

### Requirement: An unmatched author is created only without a cookbook
An imported author name that matches no author SHALL be shown as new on the review screen and created on save only when
the recipe is saved without a cookbook.

#### Scenario: Saved with a cookbook
- **GIVEN** the draft's author "Ana Roux" matches no author
- **WHEN** the user picks a cookbook and saves
- **THEN** no author is created

### Requirement: The review screen can remember a pick as an alias
When the user replaces a pending imported ingredient, measurement, preparation or author name with an existing row, the
review screen SHALL offer an "Always match" box for that name, unticked by default. When it is ticked, saving the recipe
SHALL add the imported name as an alias of the chosen row in the same save; if either fails, neither is saved.

#### Scenario: Ticked
- **GIVEN** a draft line shows the new ingredient "scallion"
- **WHEN** the user picks "green onion", ticks "Always match 'scallion' to this" and saves
- **THEN** the recipe is saved and "green onion" has the alias "scallion"

#### Scenario: Left unticked
- **GIVEN** a draft line shows the new ingredient "scallion"
- **WHEN** the user picks "green onion" and saves without ticking the box
- **THEN** the recipe is saved and no alias is added

#### Scenario: No box for other choices
- **GIVEN** a draft line shows the new preparation "chopped finely"
- **WHEN** the user picks None or "Don't add", or keeps the new name
- **THEN** no "Always match" box is shown for that field

#### Scenario: An author
- **GIVEN** the draft's author "Melissa A. Clark" matches no author
- **WHEN** the user picks the author "Melissa Clark", ticks the box and saves without a cookbook
- **THEN** "Melissa Clark" has the alias "Melissa A. Clark"

### Requirement: Drafts keep preparations short
A draft's preparation SHALL be the one main step done to the ingredient, in a few words taken from the recipe line, and
SHALL NOT say more than the line does. When the line says more about the preparation (a second step, a choice, a size,
a shape or what it's mixed with), the line's fuller wording SHALL go in the note.

#### Scenario: Two steps and a shape
- **WHEN** a recipe line reads "2 leeks, halved lengthwise and thinly sliced into half moons"
- **THEN** the draft line's preparation is "thinly sliced" and its note includes "halved lengthwise and thinly sliced into half moons"

#### Scenario: A choice of preparations
- **WHEN** a recipe line reads "2 garlic cloves, finely grated or minced"
- **THEN** the draft line's preparation is "finely grated" and its note includes "or minced"

#### Scenario: Mixed with something
- **WHEN** a recipe line reads "1 egg, beaten with 1 tablespoon water"
- **THEN** the draft line's preparation is "beaten" and its note includes "with 1 tablespoon water"

#### Scenario: Nothing is added
- **WHEN** a recipe line reads "2 carrots, peeled and chopped"
- **THEN** the draft line's preparation is "chopped", not "finely chopped", and its note includes "peeled"

#### Scenario: Already short
- **WHEN** a recipe line reads "1 onion, finely chopped"
- **THEN** the draft line's preparation is "finely chopped" and it has no note

### Requirement: A cookbook import shows its cost and original
An import read from a cookbook SHALL appear on the Import costs page with the source "Cookbook", and its original view
SHALL show the text sent to Claude, the book's file name, and the piece's HTML opened as text, never rendered.

#### Scenario: Checking an imported recipe
- **GIVEN** a recipe imported from "Dinner_in_One.epub"
- **WHEN** the user opens the recipe and follows the link to its original
- **THEN** the page shows the text Claude read and "Dinner_in_One.epub", and links to the piece's HTML

### Requirement: Amounts the app can store are kept exactly
A draft SHALL keep an amount that is a whole number of halves, thirds, quarters or eighths exactly, also above one. Its
notes SHALL mention an amount only when it had to be changed.

#### Scenario: One and three quarters
- **GIVEN** the line "1¾ pounds Yukon Gold potatoes, peeled and thinly sliced"
- **WHEN** it is imported
- **THEN** the draft has 7/4 pound, and its notes say nothing about the amount

### Requirement: Amounts are never added up
A line that adds two amounts SHALL become two ingredient lines of the same ingredient, one per amount, each noting the
line's own wording.

#### Scenario: Cups plus tablespoons
- **GIVEN** the line "¼ cup plus 3 tablespoons extra-virgin olive oil, divided"
- **WHEN** it is imported
- **THEN** the draft has 1/4 cup and 3 tablespoons of extra-virgin olive oil, both noted "1/4 cup plus 3 tablespoons, divided"

### Requirement: Every import keeps Claude's draft
An import that returns a draft SHALL keep that draft as Claude returned it, whether it came from pasted text, photos, a web
page or a cookbook. Editing or deleting the recipe SHALL NOT change or remove it.

#### Scenario: Corrected on the review screen
- **GIVEN** Claude's draft says 2 pounds of potatoes
- **WHEN** the user changes it to 7/4 pounds on the review screen and saves
- **THEN** the recipe has 7/4 pounds, and the kept draft still says 2

#### Scenario: A deleted recipe
- **GIVEN** a recipe saved from an import
- **WHEN** the recipe is deleted
- **THEN** the import still has its draft

#### Scenario: No draft
- **WHEN** Claude declines to read a recipe or its reply is cut off
- **THEN** the import is recorded as before, with no draft

#### Scenario: Imports from before this change
- **GIVEN** a database with imports made before drafts were kept
- **WHEN** it is upgraded
- **THEN** those imports still show their cost and original, and have no draft

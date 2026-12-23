# lookups Specification

## Purpose

The shared name lookups (ingredients, measurements, preparations and authors) and the rules by which a typed or imported
name finds an existing row among them, the same on import and in the pickers.

## Requirements

### Requirement: Names match by fixed rules
A name SHALL match an existing row of its kind when the two are equal after ignoring letter case, leading and trailing
spaces, the difference between a hyphen and a space, accents, and a plural last word: "-ies" becomes "-y" in names over
four characters, "-es" is dropped after ch, sh, x, z, ss or o, otherwise a final "-s" is dropped in names over three
characters and not ending in "ss". The lengths count the whole name, spaces included, not only its last word.

#### Scenario: Case and spaces
- **GIVEN** an ingredient "Kosher Salt"
- **WHEN** the name " kosher salt " is matched
- **THEN** it matches "Kosher Salt"

#### Scenario: Hyphen versus space
- **GIVEN** an ingredient "all-purpose flour"
- **WHEN** the name "all purpose flour" is matched
- **THEN** it matches "all-purpose flour"

#### Scenario: Accents
- **GIVEN** an ingredient "jalapeño"
- **WHEN** the name "jalapeno" is matched
- **THEN** it matches "jalapeño"

#### Scenario: Plural last word
- **GIVEN** ingredients "tomato" and "berry"
- **WHEN** the names "tomatoes" and "berries" are matched
- **THEN** they match "tomato" and "berry"

#### Scenario: A word ending in ss
- **GIVEN** a measurement "glass"
- **WHEN** the names "glass" and "glasses" are matched
- **THEN** both match "glass"

### Requirement: Names match by nothing looser
A name SHALL NOT match a row that differs in any other way: word order, punctuation other than a hyphen, extra words or
a different word.

#### Scenario: Word order and punctuation
- **GIVEN** an ingredient "kosher salt"
- **WHEN** the name "salt, kosher" is matched
- **THEN** it matches nothing

#### Scenario: A kind or variety
- **GIVEN** ingredients "onion" and "flour"
- **WHEN** the names "yellow onion" and "bread flour" are matched
- **THEN** neither matches

### Requirement: An exact match wins
When more than one row of a kind matches a name, the row whose name equals it ignoring only letter case (accented
letters included) SHALL be chosen, the oldest if there are several; otherwise the oldest matching row.

#### Scenario: Two spellings stored
- **GIVEN** ingredients "all-purpose flour" (older) and "all purpose flour"
- **WHEN** the name "All Purpose Flour" is matched
- **THEN** it matches "all purpose flour"

#### Scenario: Two rows that differ only by an accented letter's case
- **GIVEN** ingredients "crème" (older) and "CRÈME"
- **WHEN** the name "CRÈME" is matched on import or in a picker
- **THEN** it matches "crème"

### Requirement: Pickers find names by the same rules
A lookup picker SHALL find an existing row for the typed name by the same rules as imports, and SHALL offer to add a
new row only when nothing matches.

#### Scenario: Typing another spelling
- **GIVEN** an ingredient "all-purpose flour"
- **WHEN** the user types "all purpose flour" in an ingredient picker
- **THEN** the picker offers "all-purpose flour" and does not offer to add a new ingredient

### Requirement: Rows can have aliases
An ingredient, measurement, preparation or author SHALL be able to have aliases: other names that find that row.
Tags SHALL have no aliases.

#### Scenario: An alias is listed with its row
- **GIVEN** the ingredient "green onion" has the alias "scallion"
- **WHEN** the user opens the Lookups page
- **THEN** "green onion" is listed with the alias "scallion"

### Requirement: Names match aliases by the same rules
A name SHALL match a row when it matches the row's name or any of the row's aliases under the name-matching rules.

#### Scenario: Matching through an alias
- **GIVEN** the ingredient "green onion" has the alias "scallion"
- **WHEN** an import names the ingredient "Scallions"
- **THEN** it matches "green onion"

#### Scenario: A recipe line points at the row, not the alias
- **GIVEN** the ingredient "green onion" has the alias "scallion"
- **WHEN** a recipe importing "2 scallions" is saved
- **THEN** its line uses the ingredient "green onion" and no ingredient "scallion" exists

### Requirement: Merging records an alias
Merging a row into another SHALL make the merged row's name an alias of the row it was merged into, and SHALL move the
merged row's aliases to that row. The merge SHALL succeed without adding the name as an alias when the kept row or
another row already matches it, or when it has fewer than two letters.

#### Scenario: Merge a duplicate
- **GIVEN** ingredients "green onion" and "scallion", and "scallion" has the alias "spring onion"
- **WHEN** the user merges "scallion" into "green onion"
- **THEN** "green onion" has the aliases "scallion" and "spring onion"

#### Scenario: Another row already holds the name
- **GIVEN** ingredients "green onion", "scallion" and "Scallions"
- **WHEN** the user merges "scallion" into "green onion"
- **THEN** the merge succeeds, "green onion" gets no alias "scallion", and "Scallions" still exists and still matches the name "scallion"

### Requirement: Aliases can always be removed
The user SHALL be able to remove any alias. Removing an alias SHALL NOT change any recipe.

#### Scenario: Remove an alias in use by past imports
- **GIVEN** a recipe was imported with "scallion" matched to "green onion" through an alias
- **WHEN** the user removes the alias "scallion"
- **THEN** the recipe still uses "green onion", and a later import naming "scallion" shows it as a new name

### Requirement: Deleting a row removes its aliases
Deleting a row SHALL remove its aliases. A row still used by a recipe SHALL NOT be deletable, as before.

#### Scenario: Delete an unused row
- **GIVEN** the unused ingredient "chervil" has the alias "french parsley"
- **WHEN** the user deletes "chervil"
- **THEN** the alias "french parsley" no longer exists

### Requirement: Names and aliases don't collide
Within one kind, no alias SHALL match another alias or any row's name under the name-matching rules. Adding such an
alias, or creating or renaming a row to a name that matches an existing alias, SHALL be refused.

#### Scenario: An alias that is already a row
- **GIVEN** the user ticked "Always match 'scallion'" for "green onion" on the review screen, and meanwhile someone created the ingredient "scallion"
- **WHEN** the user saves the recipe
- **THEN** the save is refused and neither the recipe nor the alias is saved

#### Scenario: A row named like an alias
- **GIVEN** "green onion" has the alias "scallion"
- **WHEN** the user tries to create the ingredient "Scallions"
- **THEN** the request is refused and nothing changes

### Requirement: No single-letter aliases
An alias SHALL have at least two letters once spaces and hyphens are set aside, as names are compared. Matching ignores case, so a one-letter alias such as "t" would also match "T",
which means a different unit. A merge SHALL succeed without adding a one-letter alias, and the review screen SHALL NOT
offer the "Always match" box for a one-letter imported name.

#### Scenario: Merging a one-letter row
- **GIVEN** measurements "teaspoon" and "t"
- **WHEN** the user merges "t" into "teaspoon"
- **THEN** the merge succeeds and "teaspoon" gets no alias "t"

#### Scenario: A one-letter imported name on the review screen
- **GIVEN** a draft line shows the new measurement "T"
- **WHEN** the user picks "tablespoon" for that line
- **THEN** no "Always match" box is shown

#### Scenario: A one-letter alias sent with a recipe
- **WHEN** a recipe is saved with the alias "T" for a measurement
- **THEN** the request is refused and neither the recipe nor the alias is saved

#### Scenario: A padded one-letter alias
- **WHEN** a recipe is saved with the alias "t " or "-t" for a measurement
- **THEN** the request is refused and neither the recipe nor the alias is saved

### Requirement: Pickers show alias matches
When a lookup picker finds a row through one of its aliases, it SHALL show the row's name followed by the alias in
parentheses.

#### Scenario: Typing an alias
- **GIVEN** "green onion" has the alias "scallion"
- **WHEN** the user types "scallion" in an ingredient picker
- **THEN** the picker offers "green onion (scallion)"

### Requirement: Starter measurement aliases
Seeding the starter lookups SHALL add common measurement abbreviations as aliases of the starter measurements,
skipping any that would collide.

#### Scenario: Seeded abbreviation
- **GIVEN** the starter lookups were seeded
- **WHEN** an import names the measurement "tbsp"
- **THEN** it matches "tablespoon"

### Requirement: The Lookups page can be searched
The Lookups page SHALL have a search box for each kind that shows only the rows whose name or one of whose aliases
contains the typed text, ignoring letter case and accents.

#### Scenario: Search finds names and aliases
- **GIVEN** ingredients "sweet potato", "potato" and "green onion", and "green onion" has the alias "scallion"
- **WHEN** the user types "pot" and then "SCAL" in the ingredient search
- **THEN** "pot" shows "sweet potato" and "potato", and "SCAL" shows "green onion"

### Requirement: Lookup rows show how much they're used
Each row on the Lookups page SHALL show how many recipes use it; an author SHALL also show how many cookbooks it is the
author of, and its recipe count SHALL include its cookbooks' recipes as well as recipes that name it directly.

#### Scenario: Usage counts
- **GIVEN** the ingredient "scallion" is used by 11 recipes, and the author "Melissa Clark" is named directly by 2 recipes and by 1 cookbook of 100 recipes
- **WHEN** the user opens the Lookups page
- **THEN** "scallion" shows 11 recipes and "Melissa Clark" shows 102 recipes and 1 cookbook

### Requirement: The merge target is found by typing
The Lookups page's "Merge into" SHALL be a picker that finds the target row by typing, by the same rules as other lookup
pickers, instead of a list of every other row.

#### Scenario: Pick a merge target
- **GIVEN** 2,000 ingredients including "green onion"
- **WHEN** the user merges "scallion" and types "green on" in "Merge into"
- **THEN** "green onion" is offered and can be chosen as the target

### Requirement: Renaming can keep the old name as an alias
Renaming a row on the Lookups page SHALL offer an "Always match" box for the old name, unticked by default. When it is
ticked, the rename SHALL save the old name as an alias of the row, under the same collision and one-letter rules as
other aliases.

#### Scenario: Rename and remember
- **GIVEN** the ingredient "crushed red pepper flakes" and no row "red pepper flake"
- **WHEN** the user renames it to "red pepper flake" with "Always match 'crushed red pepper flakes'" ticked
- **THEN** the row is named "red pepper flake", has the alias "crushed red pepper flakes", and a later import naming "crushed red pepper flakes" matches it

#### Scenario: Rename without remembering
- **GIVEN** the ingredient "crushed red pepper flakes"
- **WHEN** the user renames it to "red pepper flake" with the box unticked
- **THEN** the row has no new alias

#### Scenario: A rename that only fixes case or a plural
- **GIVEN** the measurement "Tablespoons"
- **WHEN** the user renames it to "tablespoon"
- **THEN** no "Always match" box is shown, since the old name already matches the new one, and the rename saves no alias

#### Scenario: A one-letter old name
- **GIVEN** the measurement "T"
- **WHEN** the user renames it to "tablespoon"
- **THEN** no "Always match" box is shown, and a rename request that asks to keep "T" anyway is refused as invalid with nothing changed

# Spec Delta

## ADDED Requirements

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

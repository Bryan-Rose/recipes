# lookups Specification

## Purpose

The shared name lookups (ingredients, measurements, preparations and authors) and the rules by which a typed or imported
name finds an existing row among them, the same on import and in the pickers.

## Requirements

### Requirement: Names match by fixed rules
A name SHALL match an existing row of its kind when the two are equal after ignoring letter case, leading and trailing
spaces, the difference between a hyphen and a space, accents, and a plural last word: "-ies" becomes "-y" in words over
four letters, "-es" is dropped after ch, sh, x, z, ss or o, otherwise a final "-s" is dropped in words over three letters
and not ending in "ss".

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
When more than one row of a kind matches a name, the row whose name equals it ignoring only case SHALL be chosen;
otherwise the oldest matching row.

#### Scenario: Two spellings stored
- **GIVEN** ingredients "all-purpose flour" (older) and "all purpose flour"
- **WHEN** the name "All Purpose Flour" is matched
- **THEN** it matches "all purpose flour"

### Requirement: Pickers find names by the same rules
A lookup picker SHALL find an existing row for the typed name by the same rules as imports, and SHALL offer to add a
new row only when nothing matches.

#### Scenario: Typing another spelling
- **GIVEN** an ingredient "all-purpose flour"
- **WHEN** the user types "all purpose flour" in an ingredient picker
- **THEN** the picker offers "all-purpose flour" and does not offer to add a new ingredient

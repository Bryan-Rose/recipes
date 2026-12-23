# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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

# Spec Delta

## ADDED Requirements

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

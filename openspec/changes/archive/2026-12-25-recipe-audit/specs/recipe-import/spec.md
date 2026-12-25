# Spec Delta

## ADDED Requirements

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

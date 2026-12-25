# Spec Delta

## ADDED Requirements

### Requirement: A run lists the recipes it flagged
A run SHALL check each recipe it saves against the text it was read from. A flagged recipe SHALL stay saved and the run
SHALL go on. The summary SHALL list each flagged recipe with its flags, and say how many recipes couldn't be checked.

#### Scenario: One wrong amount in a book
- **GIVEN** a book of 100 recipes in which Claude reads one amount wrong
- **WHEN** the book is imported
- **THEN** 100 recipes are saved, and the summary names that recipe with the source line and the amount saved

#### Scenario: Nothing to flag
- **WHEN** a run saves 5 recipes that all match their text
- **THEN** the summary says that none were flagged and none couldn't be checked

#### Scenario: A stopped run
- **GIVEN** a run that saved 40 recipes, 2 of them flagged, when Claude's API started refusing requests
- **WHEN** the run stops
- **THEN** its summary lists those 2

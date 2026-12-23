# Spec Delta

## ADDED Requirements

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

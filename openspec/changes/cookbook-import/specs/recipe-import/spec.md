# Spec Delta

## ADDED Requirements

### Requirement: A cookbook import shows its cost and original
An import read from a cookbook SHALL appear on the Import costs page with the source "Cookbook", and its original view
SHALL show the text sent to Claude, the book's file name, and the piece's HTML opened as text, never rendered.

#### Scenario: Checking an imported recipe
- **GIVEN** a recipe imported from "Dinner_in_One.epub"
- **WHEN** the user opens the recipe and follows the link to its original
- **THEN** the page shows the text Claude read and "Dinner_in_One.epub", and links to the piece's HTML

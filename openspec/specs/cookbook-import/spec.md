# cookbook-import Specification

## Purpose

Lets the maintainer import every recipe of an EPUB cookbook from the command line, one book at a time, with a check
before any money is spent and a safe way to pick up a run that stopped.

## Requirements

### Requirement: A book is split into recipes before anything is spent
Importing a book SHALL first split it into pieces and print a report, without calling Claude or saving anything. Pieces
SHALL be read and saved only when the user asks for that explicitly.

#### Scenario: Checking a book
- **GIVEN** an EPUB cookbook of 100 recipes
- **WHEN** the user runs the import without asking it to read the recipes
- **THEN** the report is printed, no request is sent to Claude, and nothing is saved

### Requirement: Recipes are found in each layout
The split SHALL support a book whose table of contents lists each recipe, a book with one recipe per file, and a book
whose recipes are marked by title elements inside chapter files. It SHALL choose the layout itself, and the user SHALL
be able to choose another.

#### Scenario: A table of contents with every recipe
- **GIVEN** a book whose table of contents has an entry for each recipe, some pointing inside a file
- **WHEN** it is split
- **THEN** each entry's text, up to the next entry, is one piece

#### Scenario: One recipe per file
- **GIVEN** a book whose table of contents lists only chapters and whose recipes are each in their own file
- **WHEN** it is split
- **THEN** each file is one piece

#### Scenario: Titles inside chapter files
- **GIVEN** a book whose chapter files mark each recipe's title with an element of class "recipe_title"
- **WHEN** it is split
- **THEN** each piece runs from one title to the next, and the last in a file ends with that file

### Requirement: Only pieces that look like recipes are imported
A piece SHALL count as a recipe when at least four of its lines start like an ingredient line and it is at most
12,000 characters long. Others, such as the introduction, chapter openings and the index, SHALL be left out. The user
SHALL be able to leave out a piece that was counted and include one that wasn't.

#### Scenario: Front and back matter
- **GIVEN** a book with a cover, an introduction, 100 recipes and an index
- **WHEN** it is split
- **THEN** 100 pieces are to be imported, and the cover, introduction and index are left out

#### Scenario: Correcting the split
- **GIVEN** the report counts piece 7 as a recipe and leaves out piece 12
- **WHEN** the user runs the import leaving out 7 and including 12
- **THEN** piece 12 is imported and piece 7 is not

### Requirement: The report shows what would be imported
The report SHALL show the book's title and author as they would be saved, the layout chosen with how many recipes each
layout would find, and for each piece its number, title, length, page and photo, and whether it would be imported,
is left out, or is already saved.

#### Scenario: Reading the report
- **GIVEN** a book with a recipe "Tahini Roasted Cod" on page 42 with a photo
- **WHEN** the user checks the book
- **THEN** the report has a numbered line with "Tahini Roasted Cod", page 42 and its photo's file name

### Requirement: Recipes belong to the book's cookbook
The import SHALL save its recipes under one cookbook with the book's title, author and cover, creating the cookbook if
it doesn't exist. The author SHALL be matched as an imported author is. The user SHALL be able to give another title or
author. An author named inside a recipe SHALL be ignored.

#### Scenario: A new book
- **GIVEN** no cookbook "Dinner in One", and an author "Melissa Clark"
- **WHEN** the user imports "Dinner in One" by "Melissa Clark"
- **THEN** one cookbook "Dinner in One" exists with that author and the book's cover, and every imported recipe belongs
  to it

#### Scenario: Correcting the title
- **GIVEN** a book whose file gives the title "Dinner in One: Exceptional & Easy One-Pan Meals"
- **WHEN** the user imports it with the title "Dinner in One"
- **THEN** the cookbook is named "Dinner in One"

#### Scenario: Another title on a later run
- **GIVEN** recipes of a book are saved under the cookbook "Dinner in One"
- **WHEN** the user runs the same book again with the title "One-Pan Dinners"
- **THEN** the run is refused before anything is read, and no second cookbook is created

#### Scenario: Another author on a later run
- **GIVEN** recipes of a book are saved under a cookbook by "Melissa Clark"
- **WHEN** the user runs the same book again with the author "M. Clark"
- **THEN** the run is refused before anything is read, and no second cookbook is created

#### Scenario: A first run that saved nothing
- **GIVEN** a run that stopped before saving any recipe
- **WHEN** the user runs the same book again
- **THEN** its recipes are saved under one cookbook, and no empty cookbook is left from the first run

### Requirement: Page numbers come from the book
Each recipe SHALL get the page its title is on, from the book's own page markers, and no page when the book has none.

#### Scenario: A book with page markers
- **GIVEN** a recipe whose title is marked as page 66
- **WHEN** it is imported
- **THEN** the recipe's page is 66

#### Scenario: A book without page markers
- **GIVEN** a book that marks no pages
- **WHEN** its recipes are imported
- **THEN** they have the cookbook and no page

### Requirement: Photos come from the book
Each recipe SHALL get the photo that shows it as its image, at the sizes an upload gets: the one that opens it, else one
captioned with its title just before it, else one between it and a neighbouring recipe, else one inside it. Books differ
on whether a photo between two recipes shows the one before or the one after, so the user SHALL be able to say which;
without that, it shows the one before.

#### Scenario: A photo in its own file after the recipe
- **GIVEN** a book with one recipe per file, where each recipe's photo is a file of its own just after it
- **WHEN** a recipe is imported
- **THEN** its image is that photo

#### Scenario: A book with photos before their recipes
- **GIVEN** a book where each recipe's photo comes just before it
- **WHEN** the user imports it saying so
- **THEN** each recipe's image is the photo before it

#### Scenario: A caption
- **GIVEN** a photo at the end of "Couscous Salad" captioned "Antipasto Salad", the title of the next recipe
- **WHEN** the book is imported
- **THEN** it is the image of "Antipasto Salad", and not of "Couscous Salad"

#### Scenario: No photo
- **GIVEN** a recipe with no photo in it or next to it
- **WHEN** it is imported
- **THEN** the recipe has no image

### Requirement: Only readable photos are used
Small pictures, such as icons and rules, SHALL be ignored. A picture that can't be read SHALL NOT stop the recipe from
being saved.

#### Scenario: A damaged picture
- **GIVEN** a recipe whose photo is damaged in the book's file
- **WHEN** it is imported
- **THEN** the recipe is saved without an image, and the run says which picture was left out

### Requirement: Claude reads the recipe's title
The text sent for a piece SHALL include its title, also when the book prints titles as pictures and only its table of
contents has them as text.

#### Scenario: A title printed as a picture
- **GIVEN** a recipe listed in the table of contents as "Pasta e Ceci" whose title is a picture in the book
- **WHEN** it is imported
- **THEN** the text sent to Claude starts with "Pasta e Ceci"

### Requirement: Names without a match become new rows
Each ingredient, measurement and preparation name SHALL be matched as an imported name is, and a name that matches
nothing SHALL be added when its recipe is saved, so later recipes match it. A recipe and the names it adds SHALL be
saved together or not at all.

#### Scenario: A name used by two recipes
- **GIVEN** no ingredient "gochujang", and two recipes of the book that use it
- **WHEN** the book is imported
- **THEN** there is one ingredient "gochujang", used by both

#### Scenario: Cleaning up a book
- **GIVEN** the import of "Dinner in One" added "green scallions" beside an older "scallion"
- **WHEN** the user limits the Duplicates page to "Dinner in One"
- **THEN** "green scallions" is suggested with "scallion"

### Requirement: One piece is one recipe
Each piece SHALL become one recipe, with a sub-recipe or variant printed in it as ingredient groups.

#### Scenario: A sauce on the same page
- **GIVEN** a piece with meatballs and, under its own heading, a marinara
- **WHEN** it is imported
- **THEN** one recipe is saved, with the ingredient groups "Meatballs" and "Marinara"

### Requirement: A book can be run again
Running a book again SHALL skip each piece that has a saved recipe and read the others. A piece whose recipe was deleted
SHALL be read again.

#### Scenario: Picking up a stopped run
- **GIVEN** a run that stopped after 40 of 100 recipes
- **WHEN** the user runs the same book again
- **THEN** only the other 60 are sent to Claude, and no recipe is there twice

#### Scenario: A piece that failed
- **GIVEN** a run in which one piece couldn't be read and 99 were saved
- **WHEN** the user runs the same book again
- **THEN** only that piece is sent to Claude

### Requirement: One bad recipe doesn't stop the book
A piece that Claude can't read, that has no ingredients or steps, or that can't be saved SHALL be reported with its
reason, and the run SHALL go on. When Claude's API itself fails, the run SHALL stop, keeping what was saved.

#### Scenario: Two recipes of the same name
- **GIVEN** a book with two recipes named "Vinaigrette"
- **WHEN** it is imported
- **THEN** the first is saved, the second is reported as not saved because the name is taken, and the rest are imported

#### Scenario: The API key runs out of credit
- **GIVEN** 40 recipes are saved when Claude's API starts refusing requests
- **WHEN** the next piece is read
- **THEN** the run stops, says why, and the 40 recipes remain

### Requirement: A run ends with a summary
A run SHALL end with how many recipes were saved, skipped and failed, the failed pieces with their reasons, what it
cost, and how many new ingredients, measurements and preparations it added.

#### Scenario: After a book
- **WHEN** a run saves 98 of 100 recipes
- **THEN** the summary says 98 saved and 2 failed, names the 2, and gives the cost and the number of new names of each
  kind

### Requirement: The recipe list stays usable with the whole collection
The recipe list SHALL load within 3 seconds with 4,000 recipes on the maintainer's computer.

#### Scenario: After all the books
- **GIVEN** 4,000 recipes of 12 ingredients and 6 steps each
- **WHEN** the recipe list is requested
- **THEN** it is returned within 3 seconds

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

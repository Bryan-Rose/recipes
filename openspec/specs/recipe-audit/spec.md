# recipe-audit Specification

## Purpose

Shows where a recipe differs from the source it was imported from, so that mistakes made while importing or editing are
found, and a recipe that couldn't be checked is never taken for a correct one.

## Requirements

### Requirement: A recipe is checked against its source
Checking a recipe SHALL compare its current content with the source text its import read. It SHALL NOT call Claude or
change the recipe.

#### Scenario: A recipe that matches
- **GIVEN** a recipe imported from text whose lines and steps are as the text has them
- **WHEN** it is checked
- **THEN** it has no flags and is reported as clean

#### Scenario: Changed after the import
- **GIVEN** an imported recipe that was clean
- **WHEN** someone changes a line from 2 cups to 3 cups and the recipe is checked again
- **THEN** that line is flagged

#### Scenario: Import is switched off
- **GIVEN** no Claude API key is set
- **WHEN** an imported recipe is checked
- **THEN** the check works as usual

#### Scenario: Imported before drafts were kept
- **GIVEN** a recipe whose import has its original but no kept draft
- **WHEN** it is checked
- **THEN** it is compared with its source like any other

### Requirement: Different amounts and units are flagged
When a recipe line's amount or unit differs from its source line, the check SHALL flag the line and show the source line
and the recipe's amount and unit. The same amount or unit written another way SHALL NOT be a difference.

#### Scenario: A wrong amount
- **GIVEN** the source line "1¾ pounds Yukon Gold potatoes" and a recipe line of 2 pounds of potatoes
- **WHEN** the recipe is checked
- **THEN** the line is flagged, showing "1¾ pounds Yukon Gold potatoes" and 2 pounds

#### Scenario: A wrong unit
- **GIVEN** the source line "1 t salt" and a recipe line of 1 tablespoon of salt
- **WHEN** the recipe is checked
- **THEN** the line is flagged

#### Scenario: Another way of writing it
- **GIVEN** the source line "1½ Tbsp olive oil" and a recipe line of 3/2 tablespoon of olive oil
- **WHEN** the recipe is checked
- **THEN** the line is not flagged

#### Scenario: An equivalent in the same line
- **GIVEN** the source line "1 cup (240 ml) milk" and a recipe line of 1 cup of milk
- **WHEN** the recipe is checked
- **THEN** the line is not flagged

#### Scenario: A container's size
- **GIVEN** the source line "1 (14.5-ounce) can tomatoes"
- **WHEN** the recipe is checked
- **THEN** a recipe line of 1 "14.5-ounce can" is not flagged, and one of 1 "28-ounce can" is

#### Scenario: A container's size without a count
- **GIVEN** the source line "14½-ounce can tomatoes" and a recipe line of 1 "14.5-ounce can"
- **WHEN** the recipe is checked
- **THEN** the line is not flagged

#### Scenario: A merge that changed a unit
- **GIVEN** the source line "8 ounces mozzarella" and a recipe whose "ounce" was merged into "cup"
- **WHEN** the recipe is checked
- **THEN** the line is flagged, although "ounce" is now an alias of "cup"

#### Scenario: A merge of units that count pieces
- **GIVEN** the source line "2 cloves garlic" and a recipe whose "clove" was merged into "sprig"
- **WHEN** the recipe is checked
- **THEN** the line is flagged, although "clove" is now an alias of "sprig"

### Requirement: Missing and extra ingredient lines are flagged
The check SHALL flag each ingredient line of the source that no recipe line stands for, and each recipe line that stands
for no line of the source.

#### Scenario: A dropped line
- **GIVEN** a source with 9 ingredient lines, one of them "2 teaspoons cumin seeds", and a recipe without cumin
- **WHEN** the recipe is checked
- **THEN** "2 teaspoons cumin seeds" is flagged as missing

#### Scenario: A dropped line without an amount
- **GIVEN** a source whose ingredients end in "1 teaspoon kosher salt" and "Freshly ground black pepper", and a recipe
  without pepper
- **WHEN** the recipe is checked
- **THEN** "Freshly ground black pepper" is flagged as "couldn't check", and the recipe is not clean

#### Scenario: A dropped line after one without an amount
- **GIVEN** a source with the ingredient lines "1 teaspoon kosher salt", "Freshly ground black pepper" and "2 teaspoons
  cumin seeds", and a recipe without cumin
- **WHEN** the recipe is checked
- **THEN** "2 teaspoons cumin seeds" is flagged as a missing ingredient line, not as a missing step

#### Scenario: An added line
- **GIVEN** a recipe with a line "1 cup sugar" and a source that doesn't mention sugar
- **WHEN** the recipe is checked
- **THEN** the sugar line is flagged as not in the source

#### Scenario: Headings and a different order
- **GIVEN** a source with the heading "For the sauce:" and a recipe with the same lines in another order
- **WHEN** the recipe is checked
- **THEN** neither the heading nor the order is flagged

### Requirement: Missing and reworded steps are flagged
The check SHALL flag each part of the source's method that the recipe lacks, and each recipe step whose wording isn't the
source's. Differences in case, spacing, punctuation, step numbers, how a fraction is written and where one step ends and
the next begins SHALL NOT be flagged.

#### Scenario: A dropped sentence
- **GIVEN** the source says "Drain. Reserve 1 cup of the water." and the recipe's step only "Drain."
- **WHEN** the recipe is checked
- **THEN** "Reserve 1 cup of the water." is flagged as missing

#### Scenario: A dropped first step
- **GIVEN** a source whose method starts with "Heat the oven to 400 degrees." and a recipe without that step
- **WHEN** the recipe is checked
- **THEN** "Heat the oven to 400 degrees." is flagged

#### Scenario: A changed number
- **GIVEN** the source says "Bake for 45 minutes" and the recipe "Bake for 25 minutes"
- **WHEN** the recipe is checked
- **THEN** the step is flagged, showing both wordings

#### Scenario: Only the form differs
- **GIVEN** the source says "3.  Add ½ cup water ." and the recipe "Add 1/2 cup water"
- **WHEN** the recipe is checked
- **THEN** the step is not flagged

#### Scenario: Story and tips
- **GIVEN** a source with a story above the ingredients and, after the method, a storage tip that is in the recipe's notes
- **WHEN** the recipe is checked
- **THEN** neither is flagged as a missing step

### Requirement: What can't be checked is said
When the check can't tell whether a line or step matches the source, it SHALL flag it as "couldn't check", and the recipe
SHALL NOT be reported as clean.

#### Scenario: A line it can't read
- **GIVEN** a source ingredient line "a generous glug of oil" and a recipe line of 1 "to taste" of oil
- **WHEN** the recipe is checked
- **THEN** the line is flagged as "couldn't check"

#### Scenario: A page without a clear end
- **GIVEN** a web page read as visible text, with reader comments below the method
- **WHEN** its recipe is checked
- **THEN** the comments aren't flagged as missing steps, and one flag says that the end of the method couldn't be checked

### Requirement: A recipe without source text is not checkable
A recipe with no source text to compare SHALL be reported as "not checkable" with the reason, never as clean. That covers
photos, a recipe typed by hand, an import from before originals were kept, a missing file, a source that was cut off for its
length, and one in which no ingredient lines are found.

#### Scenario: Photos
- **WHEN** a recipe imported from photos is checked
- **THEN** it is not checkable, because its source is photos

#### Scenario: A missing file
- **GIVEN** an imported recipe whose original file is gone from the server
- **WHEN** it is checked
- **THEN** it is not checkable, because the file is missing

#### Scenario: A page that was cut off
- **GIVEN** a recipe imported from a web page so long that only its first part was read
- **WHEN** it is checked
- **THEN** it is not checkable, because its source was cut off

### Requirement: Name differences are not flagged
A line SHALL NOT be flagged because its ingredient or preparation has another name than the source gives, when the name in
use, one of its aliases or the name in the kept draft is recognizably the source's. When none is, the line SHALL be
flagged as "couldn't check".

#### Scenario: Merged names
- **GIVEN** the source line "2 scallions" and a recipe whose "scallion" was merged into "green onion"
- **WHEN** the recipe is checked
- **THEN** the line is not flagged

#### Scenario: Renamed without an alias
- **GIVEN** the source line "2 scallions", a kept draft naming "scallion", and a recipe line now naming "green onion",
  which has no alias
- **WHEN** the recipe is checked
- **THEN** the line is not flagged

#### Scenario: A name Claude got wrong
- **GIVEN** the source line "1 cup buttermilk", and a kept draft and recipe line that both say 1 cup of cream
- **WHEN** the recipe is checked
- **THEN** the line is flagged as "couldn't check"

### Requirement: Added amounts may be two lines
For a source line that adds two amounts, the check SHALL accept one recipe line per amount, and SHALL flag the source line
when an amount is missing or wrong.

#### Scenario: Both amounts are there
- **GIVEN** the source line "¼ cup plus 3 tablespoons olive oil" and recipe lines of 1/4 cup and 3 tablespoons of olive oil
- **WHEN** the recipe is checked
- **THEN** neither line is flagged

#### Scenario: Added up wrongly
- **GIVEN** the same source line and one recipe line of 19/4 cups of olive oil
- **WHEN** the recipe is checked
- **THEN** the line is flagged

### Requirement: A range is stored as its larger amount
For a source line that gives a range, the check SHALL accept the larger amount when the line's note gives the range, and
SHALL flag the line otherwise.

#### Scenario: Larger, with the note
- **GIVEN** the source line "1 to 2 cups stock" and a recipe line of 2 cups with the note "1-2 cups"
- **WHEN** the recipe is checked
- **THEN** the line is not flagged

#### Scenario: Without the note
- **GIVEN** the same source line and a recipe line of 2 cups without a note
- **WHEN** the recipe is checked
- **THEN** the line is flagged

### Requirement: Swapped amounts of similar lines are flagged
When two recipe lines have each other's amounts and the source's wording tells them apart, the check SHALL flag them, also
when both amounts are in one source line.

#### Scenario: One source line divides its amount
- **GIVEN** the source line "3 garlic cloves: 1 grated, 2 sliced" and recipe lines of 2 cloves grated and 1 clove sliced
- **WHEN** the recipe is compared
- **THEN** the source line is flagged

#### Scenario: Nothing tells the lines apart
- **GIVEN** the source line "3/4 cup plus 2 tablespoons milk" and recipe lines of 2 tablespoons and 3/4 cup milk
- **WHEN** the recipe is compared
- **THEN** nothing is flagged

### Requirement: A rounded amount needs its original in the notes
When the source's amount can't be stored exactly, the check SHALL accept the nearest amount that can be only if the
recipe's notes give the original.

#### Scenario: One fifth
- **GIVEN** the source line "1/5 cup cream" and a recipe line of 1/4 cup
- **WHEN** the recipe is checked
- **THEN** the line is flagged unless the recipe's notes mention "1/5 cup"

### Requirement: A flag says when the difference arose
When the import's draft is kept, each flag SHALL say whether the difference was already in the draft or came later.
Without a kept draft, it SHALL say that this isn't known.

#### Scenario: Claude's mistake
- **GIVEN** the source says 1¾ pounds, and the draft and the recipe both say 2
- **WHEN** the recipe is checked
- **THEN** the flag says the difference was in Claude's draft

#### Scenario: A later change
- **GIVEN** the source and the draft say 2 cups, and the recipe says 3
- **WHEN** the recipe is checked
- **THEN** the flag says it was changed after Claude's draft

### Requirement: The source and the recipe are shown side by side
The original page of an import with a saved recipe SHALL show the source beside the recipe's ingredients and steps, with
the check's result and each flag. For a web page it SHALL show the text that was read. On a narrow screen the two SHALL be
stacked.

#### Scenario: A flagged recipe
- **GIVEN** a cookbook recipe with one wrong amount
- **WHEN** the user opens its original
- **THEN** the page shows the book's text, the recipe, and a flag with the source line and the recipe's amount

#### Scenario: A photo import
- **WHEN** the user opens the original of a recipe imported from photos
- **THEN** the photos are beside the recipe, and the page says that it can't be checked automatically

#### Scenario: No saved recipe
- **WHEN** the user opens the original of an import that was never saved, or whose recipe was deleted
- **THEN** the page shows the source alone

### Requirement: Flagged recipes are listed
A page SHALL list each recipe that has flags and isn't marked "Checked", with how many flags it has and a link to its
original, for the whole collection or one cookbook. It SHALL also say how many recipes are clean, marked "Checked" and not
checkable.

#### Scenario: One cookbook
- **GIVEN** flagged recipes in "Dinner in One" and in another cookbook
- **WHEN** the user limits the list to "Dinner in One"
- **THEN** only that cookbook's flagged recipes and counts are shown

#### Scenario: Nothing flagged
- **GIVEN** a cookbook of 80 clean recipes and 2 that aren't checkable
- **WHEN** the user limits the list to it
- **THEN** the page says that nothing is flagged, 80 are clean and 2 couldn't be checked

### Requirement: A flagged recipe can be marked as checked
The user SHALL be able to mark a flagged recipe "Checked", which takes it off the flagged list for everyone and keeps its
flags on its original page, and to take the mark back. Marking SHALL be refused when the recipe has no flags, or when
it or its flags changed since the user's page was loaded.

#### Scenario: A deliberate difference
- **GIVEN** a recipe flagged because the user halved the salt
- **WHEN** the user marks it "Checked"
- **THEN** it is no longer in the flagged list, and its original page shows the flag and the mark

#### Scenario: Taking it back
- **WHEN** the user takes the mark back
- **THEN** the recipe is in the flagged list again

#### Scenario: Nothing to mark
- **WHEN** a clean or not checkable recipe is to be marked "Checked"
- **THEN** the mark is refused

#### Scenario: Changed in the meantime
- **GIVEN** the user has a flagged recipe's original open
- **WHEN** someone else changes one of its amounts and the user then marks it "Checked"
- **THEN** the mark is refused and the page shows the recipe as it is now

#### Scenario: Another flag in the meantime
- **GIVEN** the user has the original of a flagged recipe without a kept draft open
- **WHEN** someone removes an alias, which adds a flag, and the user then marks the recipe "Checked"
- **THEN** the mark is refused and the page shows the new flag

### Requirement: A changed recipe loses its mark
A "Checked" mark SHALL lapse when the recipe's amounts, units, line notes or steps change, or a line is added, removed
or put in another place in the order, whether by an edit, a merge or a rename. It SHALL also lapse when the recipe gets
a flag it didn't have when it was marked, whatever the cause. Another ingredient or preparation name or group heading
that adds no flag SHALL NOT end it.

#### Scenario: An edited amount
- **GIVEN** a recipe marked "Checked"
- **WHEN** someone changes an amount so that it differs from the source
- **THEN** the recipe is in the flagged list again

#### Scenario: Merged ingredients
- **GIVEN** a recipe marked "Checked" that uses "scallion"
- **WHEN** "scallion" is merged into "green onion"
- **THEN** the recipe is still marked "Checked"

#### Scenario: An alias is removed
- **GIVEN** a recipe marked "Checked" for a halved amount of salt, whose line for the source's "2 scallions" names "green
  onion", and which has no kept draft
- **WHEN** the alias "scallion" is removed from "green onion"
- **THEN** that line is flagged as "couldn't check", and the recipe is in the flagged list again

#### Scenario: A note is deleted
- **GIVEN** a recipe marked "Checked" for a halved amount of salt, whose notes say that the source's 1/5 cup
  of cream was rounded to 1/4
- **WHEN** someone deletes that note
- **THEN** the cream line is flagged, and the recipe is in the flagged list again

#### Scenario: A merge that changes a unit
- **GIVEN** a flagged recipe marked "Checked" that uses "ounce"
- **WHEN** "ounce" is merged into "cup"
- **THEN** the recipe is in the flagged list again

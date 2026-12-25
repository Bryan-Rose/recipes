# lookup-duplicates Specification

## Purpose

Helps the user find and clean up near-duplicate ingredient, measurement and preparation names, such as the hundreds a
bulk import adds, by suggesting likely duplicates, merging or dismissing them, and logging every change.

## Requirements

### Requirement: Duplicates are suggested for one kind at a time
The Duplicates page SHALL suggest groups of likely duplicate names for ingredients, measurements or preparations, one
kind at a time. Authors SHALL NOT be offered. The suggestions SHALL be hints for this page only and SHALL NOT change how
names match on import or in the pickers.

#### Scenario: Choosing a kind
- **GIVEN** ingredients "yellow onion" and "onion, yellow", and measurements "tablespoon" and "tablespon"
- **WHEN** the user opens the Duplicates page on the Measurements tab
- **THEN** only measurement groups are shown, and there is no Authors tab

#### Scenario: Matching is unchanged
- **GIVEN** ingredients "yellow onion" and "onion, yellow" are suggested as duplicates
- **WHEN** an import names the ingredient "onion, yellow"
- **THEN** it matches "onion, yellow" and not "yellow onion"

### Requirement: Same words in another order are suggested
Names SHALL be suggested as duplicates when they have the same words in any order, once compared as the matching rules
compare names, with punctuation set aside and every word made singular (the matching rules make only the last word
singular, which a change of order moves).

#### Scenario: Word order and a comma
- **GIVEN** ingredients "yellow onion" and "onion, yellow"
- **WHEN** the user opens the Duplicates page on the Ingredients tab
- **THEN** "yellow onion" and "onion, yellow" are suggested together

#### Scenario: A plural that moved
- **GIVEN** ingredients "yellow onions" and "onions, yellow"
- **WHEN** the user opens the Duplicates page on the Ingredients tab
- **THEN** "yellow onions" and "onions, yellow" are suggested together

### Requirement: Names a letter or two apart are suggested
Names SHALL be suggested as duplicates when, compared as the matching rules compare names, one can be turned into the
other by changing, adding or removing letters: none when the shorter name has three letters or fewer, at most one when
it has four to six, otherwise at most two.

#### Scenario: A typo in a long name
- **GIVEN** ingredients "jalapeno pepper" and "jalepeno peper"
- **WHEN** the user opens the Duplicates page on the Ingredients tab
- **THEN** they are suggested together

#### Scenario: Short names need to be closer
- **GIVEN** ingredients "pear" and "peas", and ingredients "chili" and "chilli"
- **WHEN** the user opens the Duplicates page on the Ingredients tab
- **THEN** "chili" and "chilli" are suggested together, and "pear" and "peas" (compared as "pea") are not

#### Scenario: Short units aren't suggested
- **GIVEN** measurements "g", "kg", "mg", "l" and "ml"
- **WHEN** the user opens the Duplicates page on the Measurements tab
- **THEN** none of them are suggested together

### Requirement: Names with different numbers aren't suggested
Two names SHALL NOT be suggested as duplicates of each other when the numbers in them differ, or only one has a number.

#### Scenario: Cans of different sizes
- **GIVEN** measurements "can", "14.5-ounce can" and "15.5-ounce can"
- **WHEN** the user opens the Duplicates page on the Measurements tab
- **THEN** none of them are suggested together

### Requirement: A name ending in another name is suggested with it
An ingredient or measurement name SHALL be suggested with a shorter stored name of the same kind when it ends with that
name's whole words, as the matching rules compare names. Each such pair SHALL be its own group, never joined with other
groups. Preparations SHALL NOT get this hint: merging "halved lengthwise and thinly sliced" into "thinly sliced" would
drop words from every recipe that uses it (#235).

#### Scenario: Preparations don't get the name-ending hint
- **GIVEN** preparations "thinly sliced" and "halved lengthwise and thinly sliced"
- **WHEN** the user opens the Duplicates page on the Preparations tab
- **THEN** they are not suggested together

#### Scenario: A variety and its plain name
- **GIVEN** ingredients "potato", "yukon gold potato" and "russet potato"
- **WHEN** the user opens the Duplicates page on the Ingredients tab
- **THEN** "yukon gold potato" with "potato" and "russet potato" with "potato" are two separate groups, and "yukon gold potato" and "russet potato" are not suggested together

#### Scenario: A multi-word ending
- **GIVEN** ingredients "oil", "olive oil" and "extra-virgin olive oil"
- **WHEN** the user opens the Duplicates page on the Ingredients tab
- **THEN** "extra-virgin olive oil" is suggested with "olive oil" and, separately, with "oil"

### Requirement: Close matches join into larger groups
Names suggested by word order or by a letter or two SHALL be joined into one group when they share a name, so a group
can hold more than two names.

#### Scenario: Three spellings
- **GIVEN** ingredients "chili flake", "chilli flake" and "flake, chili"
- **WHEN** the user opens the Duplicates page on the Ingredients tab
- **THEN** the three names are suggested as one group

### Requirement: Suggestions are ranked
Groups SHALL be listed with word-order groups first, then groups a letter or two apart, then name-ending pairs. Within
each, groups whose names are used by more recipes in total SHALL come first.

#### Scenario: Ranking by kind of hint and use
- **GIVEN** a name-ending pair used by 30 recipes, a word-order group used by 2, and two letter-apart groups used by 9 and 4
- **WHEN** the user opens the Duplicates page
- **THEN** the order is the word-order group, the letter-apart group used by 9, the one used by 4, then the name-ending pair

### Requirement: Suggestions can be limited to a cookbook's new names
The user SHALL be able to limit the suggestions to one cookbook. A group SHALL then be shown when at least one of its
names is used only by that cookbook's recipes.

#### Scenario: A new name beside an older one
- **GIVEN** "scallions" is used only by recipes from "Dinner in One", "scallion" is used by recipes from other cookbooks, and "chili" and "chilli" are used only by other cookbooks
- **WHEN** the user limits the Duplicates page to "Dinner in One"
- **THEN** the "scallions" group is shown and the "chili" group is not

### Requirement: The page counts what's left
The Duplicates page SHALL show how many groups are listed for the chosen kind and cookbook, and SHALL update the count
as groups leave the list after each merge or dismissal.

#### Scenario: Count after a merge
- **GIVEN** the page shows 14 suggestions
- **WHEN** the user merges one group, and that merge removes no other group
- **THEN** the page shows 13 suggestions

### Requirement: Each group shows its names and their use
Each group SHALL list its names, each with how many recipes use it and a box, ticked by default, that includes it in
the merge.

#### Scenario: Names with counts
- **GIVEN** "scallion" is used by 11 recipes and "scallions" by 3
- **WHEN** their group is shown
- **THEN** it lists "scallion (11)" and "scallions (3)", both ticked

### Requirement: Recipe lines are shown on demand
Each group SHALL be able to show, for each of its names, up to three recipe lines that use it, each with its recipe
and, where it has one, its cookbook and page.

#### Scenario: Show recipes
- **GIVEN** the line "2 scallions, thinly sliced" in the recipe "Crispy Rice" from "Dinner in One", page 42
- **WHEN** the user asks to see the recipes for the group containing "scallions"
- **THEN** the line is shown with "Crispy Rice", "Dinner in One" and page 42

### Requirement: The kept name starts as the most used one
Each group's keep box SHALL start with the name used by the most recipes, and SHALL accept any name in the group or
new text. A group name it holds SHALL always be ticked: choosing a group name ticks it, and unticking the group name
it holds SHALL move it to the most used ticked name left. Merge SHALL be unavailable while no group name is ticked.

#### Scenario: Unticking the kept name
- **GIVEN** a group of "scallion (11)", "scallions (3)" and "scallion greens (1)", with the keep box holding "scallion"
- **WHEN** the user unticks "scallion" and merges
- **THEN** the keep box moved to "scallions", "scallion greens" is merged into "scallions", and "scallion" is left as it is and stored as not the same as "scallions"

#### Scenario: Pre-filled keep box
- **GIVEN** a group of "scallion (11)" and "scallions (3)"
- **WHEN** the group is shown
- **THEN** the keep box holds "scallion"

### Requirement: Merging a group folds the ticked names into the kept one
Merging a group SHALL merge every ticked name other than the kept one into the kept row, as a merge on the Lookups page
does, saving each merged name as an alias. A single group SHALL merge without asking to confirm.

#### Scenario: Merge a group
- **GIVEN** a group of "chili flake", "chilli flake" and "flake, chili", all ticked, keeping "chilli flake"
- **WHEN** the user merges the group
- **THEN** only "chilli flake" remains, its recipes include those of the other two, and it has the aliases "chili flake" and "flake, chili"

### Requirement: A new kept name renames the row
When the keep box holds text that matches no stored row, merging SHALL rename the row of the most used ticked name to
that text, save that row's old name as an alias, and merge the other ticked names into it.

#### Scenario: Rename while merging
- **GIVEN** a group of "crushed red pepper flakes (3)" and "red pepper flakes, crushed (1)", and no row "red pepper flake"
- **WHEN** the user types "red pepper flake" in the keep box and merges
- **THEN** only "red pepper flake" remains, with the aliases "crushed red pepper flakes" and "red pepper flakes, crushed"

#### Scenario: Rename a group with a plural sibling
- **GIVEN** a group of "scallion (11)" and "scallions (3)", and no row "green onion"
- **WHEN** the user types "green onion" in the keep box and merges
- **THEN** only "green onion" remains, matching "scallion" and "scallions" through its alias "scallion"

#### Scenario: Rename with an unticked plural sibling
- **GIVEN** a group of "scallion (11)" and "scallions (3)", with "scallions" unticked, and no row "green onion"
- **WHEN** the user types "green onion" in the keep box and merges
- **THEN** "scallion" is renamed "green onion" with no alias (the key "scallion" is still held by "scallions"), and "scallions" is left as it is and stored as not the same as "green onion"

### Requirement: A kept name that only fixes case or a plural renames without an alias
When the keep box holds text that differs from a group name only in ways the matching rules ignore (letter case,
accents, a plural), merging SHALL rename that row to the text, save no alias for its old name, and merge the other
ticked names into it.

#### Scenario: Fixing a name's case while merging
- **GIVEN** a group of "Yellow Onion (5)" and "onion, yellow (2)"
- **WHEN** the user types "yellow onion" in the keep box and merges
- **THEN** only "yellow onion" remains, with the alias "onion, yellow" and no alias "Yellow Onion"

#### Scenario: Fixing the case of a less used name while merging
- **GIVEN** a group of "onion, yellow (5)" and "Yellow Onion (2)", both ticked
- **WHEN** the user types "yellow onion" in the keep box and merges
- **THEN** only "yellow onion" remains, with the alias "onion, yellow"

### Requirement: A kept name already stored takes the merge
When the keep box holds text that means a stored row outside the group, every ticked name SHALL be merged into that
row. The text means the row an import of it would match, except that among rows sharing its key, a row outside the group
comes first: an exact name (ignoring case), then a shared key, then an alias. So text that is a group name in other
letter case means that group row (a case fix), even when an outside row shares its key.

#### Scenario: Typed name already stored
- **GIVEN** a group of "scallion" and "scallions", and a stored ingredient "green onion"
- **WHEN** the user types "Green Onion" in the keep box and merges
- **THEN** "scallion" and "scallions" are both merged into "green onion"

#### Scenario: Typed name of a row outside the group
- **GIVEN** a group of "scallion" and "spring onion", and a stored ingredient "Scallions" outside the group (stored as not the same as "scallion" earlier)
- **WHEN** the user types "scallions" in the keep box and merges
- **THEN** "scallion" and "spring onion" are merged into "Scallions", and no rename is attempted

#### Scenario: Typed name sharing a key with a row outside the group
- **GIVEN** a stored ingredient "green onions" outside the group, and a group of "green onion (11)" and "spring onion (1)"
- **WHEN** the user types "green-onion" in the keep box and merges
- **THEN** "green onion" and "spring onion" are merged into "green onions", and no row is renamed

#### Scenario: A case fix beside an outside row with the same key
- **GIVEN** a stored ingredient "scallions" outside the group, and a group of "scallion (11)" and "spring onion (1)"
- **WHEN** the user types "Scallion" in the keep box and merges
- **THEN** "scallion" is renamed "Scallion" and "spring onion" is merged into it, and "scallions" is suggested with "Scallion" on the next recompute

#### Scenario: Typed name that is the kept row's own alias
- **GIVEN** "scallion" has the alias "green onion", and a group of "scallion (11)" and "scallions (3)"
- **WHEN** the user types "green onion" in the keep box and merges
- **THEN** only "green onion" remains, with the alias "scallion" and no alias "green onion"

#### Scenario: Typed name of an unticked group name
- **GIVEN** a group of "scallion", "scallions" and "spring onion", with "scallions" unticked
- **WHEN** the user types "Scallions" in the keep box and merges
- **THEN** the merge is refused as invalid and nothing changes

### Requirement: A group merges all or nothing
If any part of a group's merge fails (a rename, a merge or a not-the-same pair), nothing in the group SHALL change.

#### Scenario: A failed group changes nothing
- **GIVEN** a group of "chili flake", "chilli flake" and "flake, chili", keeping "chilli flake", and merging "flake, chili" fails
- **WHEN** the user merges the group
- **THEN** all three names remain as they were and the page reports the failure

### Requirement: Unticked names are marked not the same
Merging a group with a name unticked SHALL leave that name as it is and SHALL store it as not the same as the kept row.

#### Scenario: One name doesn't belong
- **GIVEN** a group of "chili flake", "chilli flake" and "chili flakes, smoked", keeping "chilli flake"
- **WHEN** the user unticks "chili flakes, smoked" and merges
- **THEN** "chili flakes, smoked" still exists and is not suggested with "chilli flake" again

### Requirement: Not the same dismisses a group for good
"Not the same" on a group SHALL store every pair of its names as not the same. Two names stored as not the same SHALL
never be suggested together again, until the user removes that pair. Marking a pair that is already stored SHALL
succeed and change nothing.

#### Scenario: Dismiss again after a partial failure
- **GIVEN** a group of "chili flake", "chilli flake" and "flake, chili", where only the pair "chili flake" / "chilli flake" was stored before a failure
- **WHEN** the user marks the group "Not the same" again
- **THEN** every pair of the three names is stored, and the group is no longer suggested

#### Scenario: Dismiss a pair
- **GIVEN** "yukon gold potato" is suggested with "potato"
- **WHEN** the user marks the group "Not the same" and reloads the page
- **THEN** "yukon gold potato" and "potato" are not suggested together

### Requirement: Not-the-same pairs follow their rows
A not-the-same pair SHALL belong to its two rows, not their names: renaming either row SHALL keep the pair, and merging
or deleting either row SHALL remove it.

#### Scenario: Rename keeps the pair
- **GIVEN** "yukon gold potato" and "potato" are stored as not the same
- **WHEN** the user renames "yukon gold potato" to "yukon gold"
- **THEN** "yukon gold" and "potato" are still not the same

#### Scenario: Merge removes the pair
- **GIVEN** "yukon gold potato" and "potato" are stored as not the same
- **WHEN** the user merges "yukon gold potato" into "gold potato"
- **THEN** no not-the-same pair for "yukon gold potato" remains

### Requirement: Not-the-same pairs can be removed
The Lookups page SHALL list, on each row, the rows it is stored as not the same as, and the user SHALL be able to remove
any pair. A removed pair SHALL be suggested again when a hint finds it.

#### Scenario: Undo a wrong dismissal
- **GIVEN** "scallion" and "scallions" were marked not the same by mistake
- **WHEN** the user removes that pair on the Lookups page
- **THEN** "scallion" and "scallions" are suggested together again

### Requirement: Merging several groups is confirmed once
The user SHALL be able to select several groups and merge them together. Before merging, the page SHALL show one summary
of every merge, with the names, the kept name and how many recipes each affects, and SHALL merge only once the user
confirms. Merges SHALL NOT be undoable.

#### Scenario: Bulk merge summary
- **GIVEN** the groups "scallions into scallion (3 recipes)" and "chili flake into chilli flake (2 recipes)" are selected
- **WHEN** the user chooses "Merge 2 selected"
- **THEN** one confirmation lists both merges with their recipe counts, and nothing changes until the user confirms

#### Scenario: Selected groups that share a name
- **GIVEN** the groups "yukon gold potato" with "potato" and "russet potato" with "potato" are selected, and the first keeps "yukon gold potato"
- **WHEN** the user confirms "Merge 2 selected"
- **THEN** "potato" is merged into "yukon gold potato", the second group is skipped and reported as skipped, not as failed, and no request names the deleted "potato"

### Requirement: The list shrinks as the user works, and is recomputed on demand
Suggestions SHALL be computed when the page opens, when the kind or cookbook changes, and when the user chooses
"Recompute", and not after each change. After a merge or a dismissal, the page SHALL remove that group and every other
listed group that names a row the merge removed, without recomputing.

#### Scenario: A merge removes another group that named a merged row
- **GIVEN** groups "chili flake" with "chilli flake", and "red chili flake" with "chili flake"
- **WHEN** the user merges "chili flake" into "chilli flake"
- **THEN** both groups leave the list, and the suggestions are not recomputed

#### Scenario: Recompute
- **GIVEN** the Duplicates page is open on the Ingredients tab, and since it opened the ingredient "chilis" was added beside "chili"
- **WHEN** the user chooses "Recompute"
- **THEN** "chilis" and "chili" are suggested together

### Requirement: Lookup changes are logged
Every lookup merge, rename, not-the-same and removed not-the-same pair, from either page, SHALL append one line to a
plain text log on the server with the time, the user, the kind, the action, the names and the recipes affected. The log
SHALL NOT be shown in the app. Failing to write it SHALL NOT undo the change.

#### Scenario: A merge is logged
- **GIVEN** the user "alice" merges the ingredient "scallion" (11 recipes) into "green onion"
- **WHEN** the merge is saved
- **THEN** the log gains one line with the time, "alice", "ingredient", "merge", "scallion", "green onion" and 11 recipes

#### Scenario: The log can't be written
- **GIVEN** the log file can't be written
- **WHEN** the user merges two names
- **THEN** the merge is saved and the failure is reported in the server's output
